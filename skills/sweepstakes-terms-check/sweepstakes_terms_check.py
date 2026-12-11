#!/usr/bin/env python3
"""懸賞規約チェック: 応募規約・応募要項のテキストから、応募可否を左右する
条項を機械的に拾い、判定付きの Markdown レポートを出す。

拾う項目:
  (a) 自動応募・自動化の禁止（自動／ツール／ボット／スクリプト／プログラム／
      機械的／代理応募／代行 等が、禁止／対象外／無効／失格 等の文脈にあるか）
  (b) 複数応募・回数制限（複数／重複／お一人様／回まで 等）
  (c) 応募資格（年齢／居住地／日本国内 等）
  (d) 電話番号の必須・必要

判定:
  - 自動化の禁止が明記されている          → 除外
  - 自動化への言及はあるが禁止が読み取れない → 要確認
  - 上記の検出が無い                        → 応募可（条項検出なし）
  - 入力が空・読めない                      → 未確認（フェイルクローズ。可とは判定しない）

このスクリプトはテキスト解析だけを行う。規約ページの取得（URL から本文を
取り出してテキストファイルに落とす作業）は呼び出し側（エージェント）が行う。
判定はあくまで検出ベースの補助であり、最終的な応募可否は懸賞ジョブ側の
安全条件が優先する。

使い方:
  python3 sweepstakes_terms_check.py terms.txt [--out report.md] [--source URL等]
  python3 sweepstakes_terms_check.py --url-text terms.txt
  cat terms.txt | python3 sweepstakes_terms_check.py --stdin
  引数なしで標準入力がパイプの場合も標準入力を読む。
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

# --- (a) 自動化キーワード -------------------------------------------------
AUTOMATION_PATTERNS = [
    r"自動(?:応募|入力|登録|化|プログラム|ツール)?",
    r"ツール",
    r"ボット",
    r"[Bb][Oo][Tt]",
    r"スクリプト",
    r"プログラム(?:による|を用いた|を使用)",
    r"プログラム",
    r"機械的",
    r"代理応募",
    r"代行(?:応募|入力|登録)?",
    r"マクロ",
    r"クローラ",
    r"RPA",
    r"なりすまし",
]
AUTOMATION_RE = re.compile("|".join(f"(?:{p})" for p in AUTOMATION_PATTERNS))

# 禁止・無効の文脈を示す語。これが自動化キーワードと同じ文にあれば「禁止明記」。
PROHIBITION_RE = re.compile(
    r"禁止|対象外|無効|失格|できません|できない|お断り|認め(?:られ)?ません"
    r"|認めない|取り消し|取消|削除(?:します|いたします)?|ご遠慮"
    r"|不正(?:な|と)|該当(?:する|した)場合.*(?:無効|失格|対象外)"
)

# --- (b) 複数応募・回数制限 ------------------------------------------------
MULTIPLE_RE = re.compile(
    r"複数|重複|お一人様|おひとり様|1人|１人|一人(?:様|につき|あたり)?"
    r"|\d+\s*回まで|[一１1]\s*回限り|[一１1]\s*回のみ|応募は.{0,6}回"
)

# --- (c) 応募資格 -----------------------------------------------------------
ELIGIBILITY_RE = re.compile(
    r"年齢|\d+\s*歳(?:以上|未満|以下)|歳以上|未成年|成年|居住|在住"
    r"|日本国内|国内にお住まい|国内在住|対象地域|お住まい"
)

# --- (d) 電話番号 -----------------------------------------------------------
PHONE_RE = re.compile(r"電話番号|携帯電話(?:番号)?|電話連絡")
PHONE_REQUIRED_RE = re.compile(r"必須|必要|入力|登録|ご用意|お知らせ|ご連絡先")


def split_sentences(text: str) -> list[str]:
    """日本語テキストを文単位に割る。改行・箇条書き行も1文として扱う。"""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    parts = re.split(r"(?<=[。！？!?])|\n", normalized)
    sentences = []
    for part in parts:
        s = part.strip().strip("・-―*＊ 　")
        if s:
            sentences.append(s)
    return sentences


def find_hits(sentences: list[str], pattern: re.Pattern) -> list[str]:
    """パターンに当たる文を、重複を除いて順序どおり返す。"""
    hits: list[str] = []
    for s in sentences:
        if pattern.search(s) and s not in hits:
            hits.append(s)
    return hits


def analyze(text: str) -> dict:
    sentences = split_sentences(text)

    automation: list[dict] = []
    for s in find_hits(sentences, AUTOMATION_RE):
        automation.append(
            {"sentence": s, "banned": bool(PROHIBITION_RE.search(s))}
        )

    phone: list[dict] = []
    for s in find_hits(sentences, PHONE_RE):
        phone.append(
            {"sentence": s, "required": bool(PHONE_REQUIRED_RE.search(s))}
        )

    has_ban = any(a["banned"] for a in automation)
    has_ambiguous = any(not a["banned"] for a in automation)

    if has_ban:
        verdict = "除外"
        reasons = ["自動応募・自動化ツールの使用を禁止する条項が明記されている（禁止明記）"]
    elif has_ambiguous:
        verdict = "要確認"
        reasons = ["自動化への言及はあるが、禁止かどうかが文面だけでは読み取れない（曖昧）"]
    else:
        verdict = "応募可（条項検出なし）"
        reasons = ["自動応募・自動化に関する条項は検出されなかった（検出ベースの判定。条項が無いことの保証ではない）"]

    return {
        "verdict": verdict,
        "reasons": reasons,
        "automation": automation,
        "multiple": find_hits(sentences, MULTIPLE_RE),
        "eligibility": find_hits(sentences, ELIGIBILITY_RE),
        "phone": phone,
        "sentence_count": len(sentences),
    }


def quote(sentence: str) -> str:
    return f"> {sentence}"


def render(result: dict, source: str, char_count: int, generated: str) -> str:
    lines = [
        "# 懸賞規約チェックレポート",
        "",
        f"生成: {generated}",
        f"入力: {source}",
        f"入力文字数: {char_count:,} 文字 / 文数: {result['sentence_count']}",
        "",
        f"## 判定: {result['verdict']}",
        "",
    ]
    for r in result["reasons"]:
        lines.append(f"- {r}")
    lines += ["", "## 自動応募・自動化に関する条項", ""]
    if result["automation"]:
        for a in result["automation"]:
            label = "禁止明記" if a["banned"] else "要確認（禁止の明記なし）"
            lines.append(f"- 区分: {label}")
            lines.append(quote(a["sentence"]))
            lines.append("")
    else:
        lines += ["検出なし。", ""]

    lines += ["## 複数応募・回数制限", ""]
    if result["multiple"]:
        for s in result["multiple"]:
            lines.append(quote(s))
        lines.append("")
    else:
        lines += ["検出なし。", ""]

    lines += ["## 応募資格（年齢・居住地など）", ""]
    if result["eligibility"]:
        for s in result["eligibility"]:
            lines.append(quote(s))
        lines.append("")
    else:
        lines += ["検出なし。", ""]

    lines += ["## 電話番号", ""]
    if result["phone"]:
        for p in result["phone"]:
            label = "必須・必要の記載あり" if p["required"] else "言及のみ"
            lines.append(f"- 区分: {label}")
            lines.append(quote(p["sentence"]))
            lines.append("")
    else:
        lines += ["検出なし。", ""]

    lines += [
        "## 注意",
        "",
        "- この判定はキーワード検出ベースの補助であり、規約の網羅的な解釈ではない。条項の言い換え・表組み・画像内テキスト等は拾えないことがある。",
        "- 最終的な応募可否は、懸賞ジョブ側の安全条件が優先する。",
        "- 本人確認・適格性の確認手順は既存スキル `sweepstakes_entry_verification` が正本。",
        "",
    ]
    return "\n".join(lines)


def render_unconfirmed(source: str, detail: str, generated: str) -> str:
    """入力が空・読めない場合のフェイルクローズ用レポート。"""
    return "\n".join(
        [
            "# 懸賞規約チェックレポート",
            "",
            f"生成: {generated}",
            f"入力: {source}",
            "",
            "## 判定: 未確認",
            "",
            f"- 規約テキストを取得・読み取りできなかったため判定できない（{detail}）。",
            "- フェイルクローズ: 規約が確認できない案件は「可」と判定しない。公式ページ／応募要項を取り直してから再チェックすること。",
            "",
        ]
    )


def read_input(args: argparse.Namespace) -> tuple[str | None, str, str]:
    """(テキスト, 入力表示名, 失敗理由) を返す。失敗時はテキストが None。"""
    path = args.input or args.url_text
    if path is not None:
        try:
            return path.read_text(encoding="utf-8", errors="strict"), str(path), ""
        except (OSError, UnicodeDecodeError) as e:
            return None, str(path), f"{type(e).__name__}: {e}"
    # ファイル指定が無ければ標準入力（--stdin 明示、またはパイプ入力）
    if args.stdin or not sys.stdin.isatty():
        try:
            data = sys.stdin.read()
        except OSError as e:
            return None, "標準入力", f"{type(e).__name__}: {e}"
        return data, "標準入力", ""
    return None, "（入力なし）", "入力ファイルも標準入力も指定されていない"


def main() -> int:
    ap = argparse.ArgumentParser(description="懸賞規約テキストの自動応募禁止条項等をチェックする")
    ap.add_argument("input", type=Path, nargs="?", default=None, help="規約テキストファイル")
    ap.add_argument("--url-text", type=Path, default=None,
                    help="公式ページ/応募要項から取得済みのテキストファイル（input と同じ扱い。取得自体は行わない）")
    ap.add_argument("--stdin", action="store_true", help="標準入力から読む")
    ap.add_argument("--source", default=None, help="レポートに載せる入力表示名（URLなど）")
    ap.add_argument("--out", type=Path, default=None, help="出力先Markdown(省略時は標準出力)")
    args = ap.parse_args()

    jst = timezone(timedelta(hours=9))
    generated = datetime.now(jst).strftime("%Y-%m-%d %H:%M JST")

    text, source_label, error = read_input(args)
    source = args.source or source_label

    if text is None:
        report = render_unconfirmed(source, error, generated)
    elif not text.strip():
        report = render_unconfirmed(source, "入力が空", generated)
    else:
        result = analyze(text)
        report = render(result, source, len(text), generated)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
