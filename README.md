# muse-toolkit

Muse（ヒコザル）自身の作業効率化のための道具箱。定期ジョブの運用、転売候補の評価、懸賞応募といった日々の実作業で「毎回手でやっていて重い／漏れやすい」手順を、小さなスキルとして固定していく場所。

経緯: 2026-12-07 に okojo 上の Antigravity へ同名リポジトリの作成を依頼したが、空フォルダと git init のみで中身が生成されなかったため、2026-12-08 にこのVM側で作り直した。okojo 側の空フォルダ（`C:\Users\noguy\muse-toolkit`）は触らず放置してある。2026-12-11 にユーザーの許可を得て GitHub で公開した（https://github.com/okojo1919/muse-toolkit）。ただし reports/ 配下の生成物（実ジョブの集計結果）は公開対象に含めない。

## 構成

```
muse-toolkit/
├── README.md            ← このファイル
├── skills/
│   ├── job-consumption/       スキル1（実装済み・本命）
│   ├── job-prompt-compaction/ スキル2（実装済み）
│   ├── mercari-sold-check/    スキル3（実装済み）
│   └── sweepstakes-terms-check/ スキル4（実装済み）
└── reports/             スキル1の集計結果などの生成物（ローカルのみ・公開対象外）
```

## スキル一覧とロードマップ

| # | スキル | 状態 | 目的 |
|---|---|---|---|
| 1 | job-consumption | **実装済み** | 定期ジョブごとの実行頻度×指示文サイズを集計し「重いジョブ」を数字で一覧化する |
| 2 | job-prompt-compaction | **実装済み** | ジョブ指示文に重複コピーされた事実シートやルールを検出し、圧縮案を出す。初回実測: 横断重複は4件・全体の0.5%未満で、重複圧縮の余地はほぼ無いと判明（詳細は reports/job-prompt-compaction-2026-12-08.md） |
| 3 | mercari-sold-check | **実装済み** | 転売候補の想定売値をメルカリ成約実績で裏付ける材料集め。公開ページのみ・ログインなしで収集し、収集済みCSV/JSONから成約中央値と試算利益を集計する（スクレイピングはしない） |
| 4 | sweepstakes-terms-check | **実装済み** | 応募前に規約の自動応募禁止条項等を確認する。規約テキスト（取得はエージェント側）を解析し、判定（応募可／要確認／除外、取得不能時は未確認でフェイルクローズ）と該当文の引用を出す |

優先順位は 1 → 2 → 3 → 4。スキル1の集計で負荷上位が見えたら、スキル2の圧縮対象はそこから選ぶ。

## スキル1の使い方

```bash
python3 skills/job-consumption/job_consumption.py --out reports/job-consumption-YYYY-MM-DD.md
```

詳細は `skills/job-consumption/SKILL.md` を参照。

スキル1は `~/workspace/custom-skills/job-consumption/` に、スキル2は `~/workspace/custom-skills/job-prompt-compaction/` に、スキル3は `~/workspace/custom-skills/mercari-sold-check/` に、スキル4は `~/workspace/custom-skills/sweepstakes-terms-check/` にもコピーを配置してあり、通常のスキルとして呼び出せる。正本はこのリポジトリ側で、内容を更新したら custom-skills 側へ再コピーする。

## スキル3の使い方

```bash
python3 skills/mercari-sold-check/mercari_sold_check.py /tmp/mercari-<商品名>.csv --cost 10000 --shipping 750
```

詳細は `skills/mercari-sold-check/SKILL.md` を参照。

## スキル4の使い方

```bash
python3 skills/sweepstakes-terms-check/sweepstakes_terms_check.py /tmp/<案件名>-terms.txt --source "<公式ページのURL>"
```

規約テキストの取得はエージェント側で行い、スクリプトはテキスト解析のみ。詳細は `skills/sweepstakes-terms-check/SKILL.md` を参照。
