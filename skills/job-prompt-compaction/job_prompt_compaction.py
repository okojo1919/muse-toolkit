#!/usr/bin/env python3
"""ジョブ指示文の圧縮・棚卸し: 有効な定期ジョブの指示文同士で
重複しているテキスト塊(段落・長い行)を検出し、圧縮候補を一覧化する。

考え方:
- 同じ段落が複数ジョブにコピーされている場合、その段落は「正本を1か所に置き、
  各ジョブからは参照する」形に寄せられる候補になる。
- ただしこのスクリプトは可視化までで、ジョブ本体は一切書き換えない。
  圧縮の反映はジョブ側の正規手順(cron.view -> cron.update)で行う。
- 完全一致(空白・改行の正規化後)だけを数える。言い換えレベルの近似重複は対象外。

材料: ~/workspace/goals/*/crons/**/*.md (スキル1と同じ)
使い方:
  python3 job_prompt_compaction.py [--goals-root DIR] [--out FILE] [--top N] [--min-chars N]
"""
from __future__ import annotations
import argparse, hashlib, re, sys
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

DEFAULT_GOALS_ROOT = Path.home() / "workspace" / "goals"

def parse_frontmatter(text):
    meta = {}
    if not text.startswith("---"):
        return meta, text
    end = text.find("\n---", 3)
    if end == -1:
        return meta, text
    block, body = text[3:end], text[end+4:].lstrip("\n")
    in_sched = False
    for line in block.splitlines():
        if re.match(r"^schedule:\s*$", line):
            in_sched = True; continue
        if line and not line.startswith((" ", "\t")):
            in_sched = False
        m = re.match(r"^(id|enabled):\s*(.+?)\s*$", line)
        if m and not in_sched:
            meta[m.group(1)] = m.group(2).strip("'\""); continue
        if in_sched:
            m = re.match(r"^\s+(kind|every):\s*(.+?)\s*$", line)
            if m: meta["schedule_"+m.group(1)] = m.group(2).strip("'\"")
    return meta, body

def runs_per_day(meta, filename):
    kind = meta.get("schedule_kind","")
    if not kind:
        m = re.search(r"__(interval|daily|weekly|runonce)@([^.]+)", filename)
        if m:
            kind = m.group(1)
            if kind=="interval": meta={**meta,"schedule_every":m.group(2)}
    if kind=="interval":
        mm = re.fullmatch(r"(\d+(?:\.\d+)?)([mh])", meta.get("schedule_every",""))
        if mm:
            v=float(mm.group(1)); hours=v/60 if mm.group(2)=="m" else v
            return 24.0/hours
        return 0.0
    if kind in ("daily","hourly","weekly"): return 1.0
    return 0.0

def normalize(s):
    return re.sub(r"\s+", " ", s).strip()

def blocks_of(body):
    """段落(空行区切り)と、段落内の長い単独行を候補ブロックとして返す。"""
    out=[]
    for para in re.split(r"\n\s*\n", body):
        p=normalize(para)
        if p: out.append(p)
        for line in para.splitlines():
            l=normalize(line.lstrip("-*>0123456789. "))
            if l and l!=p: out.append(l)
    return out

def collect(goals_root, min_chars):
    jobs=[]  # (id, runs_per_day, body)
    block_jobs=defaultdict(set)   # hash -> {job ids}
    block_text={}
    block_job_count=defaultdict(lambda: defaultdict(int))  # hash -> job -> occurrences in that job
    for path in sorted(goals_root.glob("*/crons/**/*.md")):
        text=path.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(text)
        if str(meta.get("enabled","true")).lower()=="false": continue
        rpd=runs_per_day(meta, path.name)
        if rpd<=0: continue
        jid=meta.get("id") or path.stem.split("__")[0]
        jobs.append((jid, rpd, body))
        seen=set()
        for b in blocks_of(body):
            if len(b)<min_chars: continue
            h=hashlib.sha256(b.encode()).hexdigest()[:12]
            block_text[h]=b; block_jobs[h].add(jid); block_job_count[h][jid]+=1
            seen.add(h)
    return jobs, block_jobs, block_text, block_job_count

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--goals-root", type=Path, default=DEFAULT_GOALS_ROOT)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--min-chars", type=int, default=60)
    args=ap.parse_args()
    jobs, block_jobs, block_text, block_job_count = collect(args.goals_root, args.min_chars)
    if not jobs:
        print("対象ジョブが0件でした", file=sys.stderr); return 1
    rpd_of={jid:rpd for jid,rpd,_ in jobs}
    # cross-job duplicates: appears in >=2 distinct jobs
    cross=[]
    for h, js in block_jobs.items():
        if len(js)>=2:
            chars=len(block_text[h])
            # daily load of the duplicated copies beyond keeping it in one canonical place is not
            # directly saveable per-run; report the per-run duplicated volume instead:
            daily=sum(chars*rpd_of[j] for j in js)
            cross.append((daily, chars, len(js), h, sorted(js)))
    cross.sort(reverse=True)
    # within-job repeats: same block 2+ times in one job
    within=[]
    for h, per in block_job_count.items():
        for jid, n in per.items():
            if n>=2:
                within.append((len(block_text[h])*(n-1)*rpd_of[jid], len(block_text[h]), n, jid, h))
    within.sort(reverse=True)
    jst=timezone(timedelta(hours=9))
    gen=datetime.now(jst).strftime("%Y-%m-%d %H:%M JST")
    L=["# ジョブ指示文の重複棚卸しレポート","",f"生成: {gen}","",
       "## 前提","",
       f"- 対象: 有効な定期ジョブ {len(jobs)} 件。{args.min_chars}文字以上の段落/行について、空白正規化後の完全一致だけを数える(言い換えは対象外)。",
       "- 「重複の1日負荷」は、その塊が載る全ジョブの(文字数 × 実行/日)の合計。圧縮で実際に減らせる量ではなく、正本参照化を検討する優先度の指標。",
       "- このレポートは可視化まで。ジョブ本体は変更していない。","",
       f"## ジョブ横断の重複 上位{args.top}","",
       "| # | 文字数 | 出現ジョブ数 | 重複の1日負荷 | 先頭 | ジョブ |",
       "|---|---|---|---|---|---|"]
    for i,(daily,chars,njobs,h,js) in enumerate(cross[:args.top],1):
        head=block_text[h][:60].replace("|","｜")
        L.append(f"| {i} | {chars:,} | {njobs} | {daily:,.0f} | {head}… | {', '.join(js)} |")
    L+=["",f"ジョブ横断の重複ブロック総数: {len(cross)} 件","",
        "## ジョブ内の自己重複",""]
    if within:
        L+=["| # | 削減見込み(文字/日) | 文字数 | 回数 | ジョブ | 先頭 |","|---|---|---|---|---|---|"]
        for i,(save,chars,n,jid,h) in enumerate(within[:args.top],1):
            head=block_text[h][:60].replace("|","｜")
            L.append(f"| {i} | {save:,.0f} | {chars:,} | {n} | {jid} | {head}… |")
    else:
        L.append("同一ジョブ内で同じ塊が2回以上現れるケースは検出されなかった。")
    L+=["","## 読み方・次のアクション","",
        "- 横断重複の上位は、共通ルールとして正本ファイルへ寄せ、各ジョブは参照1行にする候補。ただしジョブ単体で完結するために意図的にコピーされている事実シート類は対象外として扱う。",
        "- 圧縮案を実際に反映するときは、対象ジョブを cron.view で読み、意味が変わらないことを確認してから cron.update する。このスキル自体は書き換えない。",""]
    report="\n".join(L)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out} (jobs={len(jobs)}, cross={len(cross)}, within={len(within)})")
    else:
        print(report)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
