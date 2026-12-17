#!/usr/bin/env python3
"""手元で実行：thumbs/out の投稿を JPEG にして posts/ に置き、queue.json を作る。

  python3 -I scripts/build_queue.py --start 2026-12-18 --per-day 10

- 投稿順は thumbs/out/index.md の表の順。
- 時刻は 1 日 per-day 本を 08:00〜21:00 JST に等間隔で割り当てる。
- LUZZ の新商品（BASE 未登録）は "hold": "base" を付ける。BASE 登録後に外す。
- 既に state.json で投稿済みの id は queue に残すが、時刻は変えない。
"""
import argparse
import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THUMBS = ROOT.parent / "thumbs" / "out"
JST = timezone(timedelta(hours=9))
# BASE 未登録の LUZZ 新商品を含むまとめ投稿（LUZZ の BASE 登録が済んだら --luzz-on-base で外す）
GROUPS_WITH_NEW_LUZZ = {"grp-ball", "grp-acc", "grp-grip", "grp-cover"}


def order():
    rows = []
    for line in (THUMBS / "index.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\| *\d+ *\|.*?\[([^\]]+)\]\(ig/", line)
        if m:
            rows.append(m.group(1))
    return rows


def to_jpeg(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "88", str(src), "--out", str(dst)],
                   check=True, capture_output=True)


def slots(start: datetime, per_day: int):
    first, last = 8 * 60, 21 * 60
    step = (last - first) / max(per_day - 1, 1)
    day = start
    while True:
        for i in range(per_day):
            m = round(first + step * i)
            yield day.replace(hour=m // 60, minute=m % 60)
        day += timedelta(days=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True, help="YYYY-MM-DD（JST）")
    ap.add_argument("--per-day", type=int, default=10)
    ap.add_argument("--luzz-on-base", action="store_true")
    ap.add_argument("--luzz-private", default="plush-charm", help="BASE で非公開の LUZZ key（カンマ区切り）")
    a = ap.parse_args()
    start = datetime.strptime(a.start, "%Y-%m-%d").replace(tzinfo=JST)
    state = json.loads((ROOT / "state.json").read_text()) if (ROOT / "state.json").exists() else {"posted": {}}
    old = {q["id"]: q for q in json.loads((ROOT / "queue.json").read_text())} if (ROOT / "queue.json").exists() else {}
    base_ids = {p["id"] for p in json.loads((ROOT.parent / "thumbs" / "products.json").read_text())["products"]}
    # LUZZ 新商品：BASE に公開済みのもの（ぬいぐるみチャームなど非公開は除く）は保留を外す
    reg = ROOT.parent / "luzz_catalog" / "base_register_result.json"
    if a.luzz_on_base and reg.exists():
        public = set(a.luzz_private.split(",")) if a.luzz_private else set()
        base_ids |= {r["key"] for r in json.loads(reg.read_text()) if r.get("base_item_id") and r.get("publish", "公開") == "公開" and r["key"] not in public}

    queue, it = [], slots(start, a.per_day)
    for pid in order():
        src = THUMBS / "ig" / pid
        imgs = sorted(src.glob("*.png"), key=lambda p: int(p.stem))
        if not imgs:
            continue
        caption = (src / "caption.txt").read_text(encoding="utf-8").strip()
        files = []
        for p in imgs:
            dst = ROOT / "posts" / pid / f"{p.stem}.jpg"
            if not dst.exists() or dst.stat().st_mtime < p.stat().st_mtime:
                to_jpeg(p, dst)
            files.append(f"posts/{pid}/{p.stem}.jpg")
        shutil.copyfile(src / "caption.txt", ROOT / "posts" / pid / "caption.txt")
        hold = (pid in GROUPS_WITH_NEW_LUZZ and not a.luzz_on_base) or (
            not pid.startswith("grp-") and not pid.isdigit() and pid not in base_ids)
        if pid in state["posted"] and pid in old:
            due = old[pid]["due"]
        elif hold:
            due = None  # 保留中は枠を使わない
        else:
            due = next(it).isoformat()
        item = {"id": pid, "due": due, "images": files, "caption_chars": len(caption)}
        if hold:
            # LUZZ 新商品：BASE に載るまで出さない（BASE 登録後に products.json を更新して再実行すると外れる）
            item["hold"] = "base"
        queue.append(item)
    (ROOT / "queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=1) + "\n")
    held = sum(1 for q in queue if q.get("hold"))
    print(f"queue: {len(queue)} 本（保留 {held} 本） 最後 {max(q['due'] for q in queue if q['due'])}")


if __name__ == "__main__":
    main()
