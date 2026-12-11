# muse-toolkit

Muse（ヒコザル）自身を最適化するための道具箱。定期ジョブの消費量や指示文の肥大化といった「Muse の運用そのものの無駄」を見える化し、削るためのスキルを置く場所。

経緯: 2026-12-07 に okojo 上の Antigravity へ同名リポジトリの作成を依頼したが、空フォルダと git init のみで中身が生成されなかったため、2026-12-08 にこのVM側で作り直した。okojo 側の空フォルダ（`C:\Users\noguy\muse-toolkit`）は触らず放置してある。2026-12-11 にユーザーの許可を得て GitHub で公開した（https://github.com/okojo1919/muse-toolkit）。ただし reports/ 配下の生成物（実ジョブの集計結果）は公開対象に含めない。

2026-12-12 にユーザーの指示でテーマを「Muse の最適化」に絞り、業務ドメイン系のスキル（メルカリ成約チェック／懸賞の規約チェック）は本リポジトリから外した（実働コピーは custom-skills 側に残置）。

## 構成

```
muse-toolkit/
├── README.md            ← このファイル
├── skills/
│   ├── job-consumption/       スキル1（実装済み・本命）
│   └── job-prompt-compaction/ スキル2（実装済み）
└── reports/             スキル1の集計結果などの生成物（ローカルのみ・公開対象外）
```

## スキル一覧とロードマップ

| # | スキル | 状態 | 目的 |
|---|---|---|---|
| 1 | job-consumption | **実装済み** | 定期ジョブごとの実行頻度×指示文サイズを集計し「重いジョブ」を数字で一覧化する |
| 2 | job-prompt-compaction | **実装済み** | ジョブ指示文に重複コピーされた事実シートやルールを検出し、圧縮案を出す。初回実測: 横断重複は4件・全体の0.5%未満で、重複圧縮の余地はほぼ無いと判明（詳細は reports/job-prompt-compaction-2026-12-08.md） |

優先順位は 1 → 2。スキル1の集計で負荷上位が見えたら、スキル2の圧縮対象はそこから選ぶ。今後も「Muse の運用コストを下げる」テーマのものだけを追加する。

## スキル1の使い方

```bash
python3 skills/job-consumption/job_consumption.py --out reports/job-consumption-YYYY-MM-DD.md
```

詳細は `skills/job-consumption/SKILL.md` を参照。

スキル1は `~/workspace/custom-skills/job-consumption/` に、スキル2は `~/workspace/custom-skills/job-prompt-compaction/` にもコピーを配置してあり、通常のスキルとして呼び出せる。正本はこのリポジトリ側で、内容を更新したら custom-skills 側へ再コピーする。
