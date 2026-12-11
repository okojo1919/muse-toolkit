#!/usr/bin/env python3
"""メルカリ成約チェック: 収集済みの出品データ(CSV/JSON)から、成約価格の
中央値・最安・最高、出品中価格帯、および想定売値(成約中央値)に対する
試算利益を Markdown レポートで出す。

このスクリプトはメルカリをスクレイピングしない。公開ページは自動取得が
不安定なため、材料集めは SKILL.md の手順どおりエージェントがブラウザで
行い、結果を CSV/JSON にしてこのスクリプトへ渡す。

裏付けの種別は必ず明記する:
  - 成約実績あり: status=sold の行が1件以上ある
  - 出品価格のみ: 成約は0件だが、出品中の行がある(出品価格は成約ではない)
  - データなし: 有効な行が無い、または成約も出品中も0件
データが無いときに数字は作らない。

使い方:
  python3 mercari_sold_check.py listings.csv [--cost 10000] [--shipping 750]
  python3 mercari_sold_check.py listings.json --cost 10000 --out report.md
  cat listings.csv | python3 mercari_sold_check.py -

入力フィールド(英語キー、日本語キーも可):
  title/商品名, price/価格, status/ステータス(sold|listing),
  condition/商品状態, date/日付

試算利益(購入総額 --cost を渡したときだけ計算):
  利益 = 成約中央値 - 成約中央値 × 手数料率(--fee-rate, 既定0.10)
         - 送料(--shipping, 既定0) - 購入総額
  判定: 利益 >= 2,000円 かつ 利益 >= 購入総額の20% の両方で「基準クリア」。
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import statistics
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

PROFIT_FLOOR = 2000
PROFIT_RATE = 0.20

# 入力キーの別名(小文字化して照合する)
KEY_ALIASES = {
    "title": "title", "商品名": "title", "タイトル": "title", "name": "title",
    "price": "price", "価格": "price", "金額": "price",
    "status": "status", "ステータス": "status", "販売状況": "status",
    "condition": "condition", "商品状態": "condition", "コンディション": "condition",
    "date": "date", "日付": "date", "成約日": "date", "出品日": "date",
}

SOLD_VALUES = {"sold", "soldout", "sold out", "s", "売り切れ", "売切", "売り切り", "成約", "成約済", "成約済み"}
LISTING_VALUES = {"listing", "listed", "active", "for_sale", "forsale", "出品中", "販売中", "出品", "on sale", "onsale"}


def normalize_row(raw: dict) -> dict | None:
    """1行を {title, price, status, condition, date} に正規化する。価格が読めなければ None。"""
    row: dict = {}
    for key, value in (raw or {}).items():
        canon = KEY_ALIASES.get(str(key).strip().lower())
        if canon and value is not None:
            row[canon] = str(value).strip()
    price = parse_price(row.get("price", ""))
    if price is None:
        return None
    return {
        "title": row.get("title", ""),
        "price": price,
        "status": normalize_status(row.get("status", "")),
        "condition": row.get("condition", ""),
        "date": row.get("date", ""),
    }


def parse_price(text: str) -> int | None:
    """'¥12,800' '12800円' '12800' 等から数値を取り出す。読めなければ None。"""
    if text is None:
        return None
    cleaned = re.sub(r"[¥￥,\s円]", "", str(text))
    if not cleaned:
        return None
    try:
        return int(round(float(cleaned)))
    except ValueError:
        return None


def normalize_status(text: str) -> str:
    """status を 'sold' / 'listing' / 'unknown' に寄せる。"""
    v = (text or "").strip().lower()
    if v in SOLD_VALUES:
        return "sold"
    if v in LISTING_VALUES:
        return "listing"
    return "unknown"


def load_rows(text: str) -> list[dict]:
    """CSV か JSON かを内容から判定して読み、正規化済みの行リストを返す。"""
    stripped = text.strip()
    if not stripped:
        return []
    records: list[dict] = []
    if stripped[0] in "[{":
        data = json.loads(stripped)
        if isinstance(data, dict):
            # {"listings": [...]} 形式と、単体オブジェクト形式の両対応
            for key in ("listings", "items", "rows", "data"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
            else:
                data = [data]
        if isinstance(data, list):
            records = [r for r in data if isinstance(r, dict)]
    else:
        reader = csv.DictReader(io.StringIO(stripped))
        records = list(reader)
    rows = []
    for rec in records:
        row = normalize_row(rec)
        if row is not None:
            rows.append(row)
    return rows


def fmt_yen(n: float) -> str:
    return f"¥{int(round(n)):,}"


def price_stats(prices: list[int]) -> dict | None:
    if not prices:
        return None
    return {
        "count": len(prices),
        "median": statistics.median(prices),
        "min": min(prices),
        "max": max(prices),
    }


def render(rows: list[dict], cost: int | None, fee_rate: float, shipping: int, generated: str, source: str) -> str:
    sold = [r["price"] for r in rows if r["status"] == "sold"]
    listing = [r["price"] for r in rows if r["status"] == "listing"]
    unknown = [r for r in rows if r["status"] == "unknown"]
    sold_stats = price_stats(sold)
    listing_stats = price_stats(listing)

    if sold_stats:
        evidence = "成約実績あり"
    elif listing_stats:
        evidence = "出品価格のみ"
    else:
        evidence = "データなし"

    lines = [
        "# メルカリ成約チェック",
        "",
        f"生成: {generated}",
        f"材料: {source}",
        "",
        f"**裏付けの種別: {evidence}**",
        "",
        "## サマリ",
        "",
        f"- 有効な行: {len(rows)} 件（成約 {len(sold)} 件 / 出品中 {len(listing)} 件 / 状態不明 {len(unknown)} 件）",
    ]
    if evidence == "データなし":
        lines += [
            "- 成約・出品中いずれのデータも取得できなかった。想定売値は置けない（数字は作らない）。",
            "- 需要シグナルなど別根拠で評価する場合は、その旨を候補報告に明記する。",
        ]
    lines += ["", "## 成約価格（売り切れ済み）", ""]
    if sold_stats:
        lines += [
            f"- 件数: {sold_stats['count']} 件",
            f"- 中央値: {fmt_yen(sold_stats['median'])}",
            f"- 最安: {fmt_yen(sold_stats['min'])} / 最高: {fmt_yen(sold_stats['max'])}",
        ]
    else:
        lines.append("- 成約データなし。成約価格の数字は出さない。")

    lines += ["", "## 出品中価格（成約ではない・割引扱い）", ""]
    if listing_stats:
        lines += [
            f"- 件数: {listing_stats['count']} 件",
            f"- 価格帯: {fmt_yen(listing_stats['min'])} 〜 {fmt_yen(listing_stats['max'])}（中央値 {fmt_yen(listing_stats['median'])}）",
            "- 出品価格は売れた価格ではないため、想定売値の根拠にはしない。初動の目安として割引して見る。",
        ]
    else:
        lines.append("- 出品中データなし。")

    lines += ["", "## 試算利益（想定売値 = 成約中央値）", ""]
    if cost is None:
        lines.append("- 購入総額（--cost）が未指定のため試算しない。")
    elif not sold_stats:
        lines.append(
            "- 成約中央値が無いため試算しない（出品価格では試算しない）。"
            f"購入総額は {fmt_yen(cost)} として受け取った。"
        )
    else:
        median = sold_stats["median"]
        fee = median * fee_rate
        profit = median - fee - shipping - cost
        rate = profit / cost if cost > 0 else 0.0
        clears_floor = profit >= PROFIT_FLOOR
        clears_rate = profit >= cost * PROFIT_RATE
        verdict = "基準クリア" if (clears_floor and clears_rate) else "基準未達"
        lines += [
            f"- 想定売値（成約中央値）: {fmt_yen(median)}",
            f"- 購入総額: {fmt_yen(cost)}",
            f"- 販売手数料（{fee_rate:.0%}想定）: {fmt_yen(fee)} / 送料想定: {fmt_yen(shipping)}",
            f"- 試算利益: {fmt_yen(profit)}（購入総額比 {rate:.1%}）",
            f"- 判定基準: 利益{fmt_yen(PROFIT_FLOOR)}以上 かつ 購入総額の{PROFIT_RATE:.0%}（{fmt_yen(cost * PROFIT_RATE)}）以上",
            f"- 内訳: {fmt_yen(PROFIT_FLOOR)}条件 {'○' if clears_floor else '×'} / 20%条件 {'○' if clears_rate else '×'}",
            f"- **判定: {verdict}**（この判定は材料の裏付けであり、候補の最終評価は resale_candidate_evaluation で行う）",
        ]
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="収集済みメルカリ出品データから成約統計と試算利益を出す")
    ap.add_argument("input", nargs="?", default="-", help="入力CSV/JSONファイル(省略または - で標準入力)")
    ap.add_argument("--cost", type=int, default=None, help="購入総額(円)。指定時のみ試算利益を計算する")
    ap.add_argument("--fee-rate", type=float, default=0.10, help="販売手数料率(既定 0.10)")
    ap.add_argument("--shipping", type=int, default=0, help="送料想定(円、売り手負担分。既定 0)")
    ap.add_argument("--out", type=Path, default=None, help="出力先Markdown(省略時は標準出力)")
    args = ap.parse_args()

    if args.input == "-":
        text = sys.stdin.read()
        source = "標準入力"
    else:
        path = Path(args.input)
        if not path.is_file():
            print(f"入力ファイルが見つかりません: {path}", file=sys.stderr)
            return 1
        text = path.read_text(encoding="utf-8", errors="replace")
        source = str(path)

    try:
        rows = load_rows(text)
    except (json.JSONDecodeError, csv.Error) as exc:
        print(f"入力を読み取れませんでした: {exc}", file=sys.stderr)
        return 1

    jst = timezone(timedelta(hours=9))
    generated = datetime.now(jst).strftime("%Y-%m-%d %H:%M JST")
    report = render(rows, args.cost, args.fee_rate, args.shipping, generated, source)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
