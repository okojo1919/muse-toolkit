#!/usr/bin/env python3
"""ジョブ消費の見える化: 定期ジョブ(cron)定義ファイルから、ジョブごとの
実行頻度と指示文サイズを集計し「どのジョブが重いか」を Markdown 表で出す。

トークンの実消費量は取得できないため、近似指標として
  1日あたり指示文負荷 = 指示文の文字数 × 1日あたり実行回数
を使う。毎回の実行で指示文は丸ごとコンテキストに載るため、
この積が大きいジョブほど消費が大きいと考えられる。

材料: ~/workspace/goals/*/crons/**/*.md
  各ファイルは YAML フロントマター(id / title / enabled / schedule)に
  続いて指示文の本文を持つ。フロントマターが無いファイルは
  ファイル名の `__interval@6h` 等からスケジュールを推定する。

使い方:
  python3 job_consumption.py [--goals-root DIR] [--out FILE] [--top N]
  --out を省略すると標準出力に Markdown を出す。
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

DEFAULT_GOALS_ROOT = Path.home() / "workspace" / "goals"


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """先頭の --- ... --- ブロックを簡易パースする(対象キーのみ)。"""
    meta: dict = {}
    if not text.startswith("---"):
        return meta, text
    end = text.find("\n---", 3)
    if end == -1:
        return meta, text
    block = text[3:end]
    body = text[end + 4 :].lstrip("\n")
    in_schedule = False
    for line in block.splitlines():
        if re.match(r"^schedule:\s*$", line):
            in_schedule = True
            continue
        if line and not line.startswith((" ", "\t")):
            in_schedule = False
        m = re.match(r"^(id|title|enabled|timeout_secs):\s*(.+?)\s*$", line)
        if m and not in_schedule:
            meta[m.group(1)] = m.group(2).strip("'\"")
            continue
        if in_schedule:
            m = re.match(r"^\s+(kind|every|dow|time):\s*(.+?)\s*$", line)
            if m:
                meta["schedule_" + m.group(1)] = m.group(2).strip("'\"")
    return meta, body


def parse_every_hours(every: str) -> float | None:
    """'6h' '30m' '90m' '1d' のような間隔表記を時間に直す。"""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([mhd])", (every or "").strip())
    if not m:
        return None
    value, unit = float(m.group(1)), m.group(2)
    return {"m": value / 60.0, "h": value, "d": value * 24.0}[unit]


def runs_per_day(meta: dict, filename: str) -> tuple[float, str]:
    """(1日あたり実行回数, スケジュール表示文字列) を返す。"""
    kind = meta.get("schedule_kind", "")
    if not kind:
        m = re.search(r"__(interval|daily|weekly|runonce|minutely|hourly)@([^.]+)", filename)
        if m:
            kind = m.group(1)
            if kind == "interval":
                meta = {**meta, "schedule_every": m.group(2)}
            elif kind == "weekly":
                meta = {**meta, "schedule_dow": m.group(2).split("-")[0]}
    if kind == "interval":
        hours = parse_every_hours(meta.get("schedule_every", ""))
        if hours:
            return 24.0 / hours, f"{meta.get('schedule_every')}ごと"
        return 0.0, "interval(間隔不明)"
    if kind in ("daily", "hourly"):
        return 1.0, "毎日"
    if kind == "minutely":
        return 1.0, "分単位(詳細不明)"
    if kind == "weekly":
        dow = meta.get("schedule_dow", "")
        days = [d for d in re.split(r"[,\[\]\s]+", dow) if d]
        n = len(days) if days else 1
        return n / 7.0, f"週{n}回({','.join(days)})" if days else "週1回"
    if kind == "runonce":
        return 0.0, "単発(runonce)"
    return 0.0, f"不明({kind or 'kind未取得'})"


def collect(goals_root: Path) -> list[dict]:
    jobs = []
    for path in sorted(goals_root.glob("*/crons/**/*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(text)
        body_chars = len(body)
        body_bytes = len(body.encode("utf-8"))
        rpd, sched_label = runs_per_day(meta, path.name)
        jobs.append(
            {
                "id": meta.get("id") or path.stem.split("__")[0],
                "title": meta.get("title", ""),
                "enabled": str(meta.get("enabled", "true")).lower() != "false",
                "kind": meta.get("schedule_kind", ""),
                "schedule": sched_label,
                "runs_per_day": rpd,
                "body_chars": body_chars,
                "body_bytes": body_bytes,
                "daily_load": round(body_chars * rpd),
                "timeout_secs": meta.get("timeout_secs", ""),
                "path": str(path),
            }
        )
    return jobs


def fmt_int(n: float) -> str:
    return f"{int(round(n)):,}"


def render(jobs: list[dict], top: int, generated: str) -> str:
    recurring = [j for j in jobs if j["runs_per_day"] > 0]
    enabled_rec = [j for j in recurring if j["enabled"]]
    disabled = [j for j in jobs if not j["enabled"]]
    runonce = [j for j in jobs if j["runs_per_day"] == 0 and j["enabled"]]
    total_daily = sum(j["daily_load"] for j in enabled_rec)

    lines = [
        "# ジョブ消費レポート（指示文サイズ × 実行頻度）",
        "",
        f"生成: {generated}",
        "",
        "## 前提",
        "",
        "- トークンの実消費量は取得できないため、近似指標 **1日あたり指示文負荷 = 指示文の文字数 × 1日あたり実行回数** で順位付けする。",
        "- 指示文は実行のたびに丸ごとコンテキストへ載るため、この積が大きいジョブほど重いと考えられる。実作業量（ブラウザ操作・ツール呼び出し）は含まない。",
        "- 材料は `~/workspace/goals/*/crons/**/*.md` のジョブ定義ファイル（フロントマター＋本文）。",
        "",
        "## サマリ",
        "",
        f"- ジョブ定義ファイル総数: {len(jobs)} 件",
        f"- 有効な定期ジョブ（runonce除く）: {len(enabled_rec)} 件",
        f"- 無効化済み: {len(disabled)} 件 / 単発(runonce): {len(runonce)} 件",
        f"- 有効な定期ジョブの指示文負荷 合計: {fmt_int(total_daily)} 文字/日",
        "",
        f"## 重いジョブ上位{top}（1日あたり指示文負荷順）",
        "",
        "| # | ジョブID | スケジュール | 実行/日 | 指示文(文字) | 負荷(文字/日) | timeout |",
        "|---|---|---|---|---|---|---|",
    ]
    ranked = sorted(enabled_rec, key=lambda j: j["daily_load"], reverse=True)
    for i, j in enumerate(ranked[:top], 1):
        lines.append(
            f"| {i} | {j['id']} | {j['schedule']} | {j['runs_per_day']:.2f} "
            f"| {fmt_int(j['body_chars'])} | {fmt_int(j['daily_load'])} | {j['timeout_secs']} |"
        )
    lines += [
        "",
        f"## 指示文が長いジョブ上位{top}（1回あたり・定期ジョブのみ）",
        "",
        "| # | ジョブID | スケジュール | 指示文(文字) | 指示文(バイト) |",
        "|---|---|---|---|---|",
    ]
    by_size = sorted(enabled_rec, key=lambda j: j["body_chars"], reverse=True)
    for i, j in enumerate(by_size[:top], 1):
        lines.append(
            f"| {i} | {j['id']} | {j['schedule']} | {fmt_int(j['body_chars'])} | {fmt_int(j['body_bytes'])} |"
        )
    lines += [
        "",
        "## 読み方・次のアクション",
        "",
        "- 負荷上位のジョブは、指示文の圧縮（スキル2: job-prompt-compaction）か実行間隔の見直しの優先候補。",
        "- 指示文が長いのに実行頻度が低いジョブは、頻度を上げても負荷は小さい。逆に短くても高頻度だと効いてくる。",
        "- 無効化済み・期限切れの runonce はこの表の対象外（定義ファイルの掃除は別途判断）。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="定期ジョブの指示文負荷を集計する")
    ap.add_argument("--goals-root", type=Path, default=DEFAULT_GOALS_ROOT)
    ap.add_argument("--out", type=Path, default=None, help="出力先Markdown(省略時は標準出力)")
    ap.add_argument("--top", type=int, default=15)
    args = ap.parse_args()

    if not args.goals_root.is_dir():
        print(f"goals ルートが見つかりません: {args.goals_root}", file=sys.stderr)
        return 1
    jobs = collect(args.goals_root)
    if not jobs:
        print("ジョブ定義ファイルが0件でした", file=sys.stderr)
        return 1
    jst = timezone(timedelta(hours=9))
    generated = datetime.now(jst).strftime("%Y-%m-%d %H:%M JST")
    report = render(jobs, args.top, generated)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out} ({len(jobs)} jobs)")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
