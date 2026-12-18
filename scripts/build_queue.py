#!/usr/bin/env python3
"""手元で実行：thumbs/out の投稿を JPEG にして posts/ に置き、queue.json を作る。

  python3 -I scripts/build_queue.py --start 2026-12-19 --times 08:00,12:15,18:30,21:00
  python3 -I scripts/build_queue.py --captions-only   # キャプションの導線だけ入れ直す（予定時刻・本数・画像は変えない）

- 投稿順は thumbs/out/index.md の表の順。
- 時刻は --times（既定 08:00,12:15,18:30,21:00 JST・1 日 4 本）の順に割り当てる。
  --per-day N を付けると従来どおり 08:00〜21:00 に N 本を等間隔で割り当てる。
- 未投稿の分は、実行した時点より後の枠から詰め直す（過ぎた枠は使わない）。
- LUZZ の新商品（BASE 未登録）は "hold": "base" を付ける。BASE 登録後に外す。
- 既に state.json で投稿済みの id は queue に残すが、時刻は変えない。
- キャプション末尾の導線（目的別ページ名・note/YouTube の1行・迷ったら公式LINE）は
  scripts/cta.py と cta.json で入れる。
"""
from __future__ import annotations
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I でも同じフォルダの cta.py を読む
from cta import apply_cta, load_config  # noqa: E402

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


def luzz_ids():
    """LUZZ 新商品の key → BASE 商品番号。"""
    reg = ROOT.parent / "luzz_catalog" / "base_register_result.json"
    if not reg.exists():
        return {}
    return {r["key"]: r["base_item_id"] for r in json.loads(reg.read_text()) if r.get("base_item_id")}


def base_id(pid, luzz):
    return int(pid) if pid.isdigit() else luzz.get(pid)


def captions_only():
    """queue.json の各投稿のキャプションに導線を入れ直す。due・本数・画像・保留は変えない。"""
    cfg, luzz = load_config(), luzz_ids()
    queue = json.loads((ROOT / "queue.json").read_text())
    state = json.loads((ROOT / "state.json").read_text()) if (ROOT / "state.json").exists() else {"posted": {}}
    changed = 0
    for q in queue:
        if q["id"] in state.get("posted", {}):
            continue  # 投稿済み（公開中・確認待ちを含む）は触らない
        f = ROOT / "posts" / q["id"] / "caption.txt"
        old = f.read_text(encoding="utf-8")
        new = apply_cta(old, q["id"], base_id(q["id"], luzz), cfg, q.get("due"))
        if new != old:
            f.write_text(new, encoding="utf-8")
            changed += 1
        q["caption_chars"] = len(new.strip())
    (ROOT / "queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=1) + "\n")
    print(f"captions: {changed} 本を更新（全 {len(queue)} 本）")


def to_jpeg(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "88", str(src), "--out", str(dst)],
                   check=True, capture_output=True)


DEFAULT_TIMES = "08:00,12:15,18:30,21:00"  # plans/posting_times.md（12/18 に決めた時刻）


def day_minutes(times: str | None, per_day: int | None):
    if per_day:
        first, last = 8 * 60, 21 * 60
        step = (last - first) / max(per_day - 1, 1)
        return [round(first + step * i) for i in range(per_day)]
    return sorted(int(t[:2]) * 60 + int(t[3:5]) for t in (times or DEFAULT_TIMES).split(","))


def slots(start: datetime, minutes: list[int], not_before: datetime | None = None):
    day = start
    while True:
        for m in minutes:
            t = day.replace(hour=m // 60, minute=m % 60)
            if not_before is None or t > not_before:
                yield t
        day += timedelta(days=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", help="YYYY-MM-DD（JST）")
    ap.add_argument("--times", help=f"投稿時刻（カンマ区切り、既定 {DEFAULT_TIMES}）")
    ap.add_argument("--per-day", type=int, help="指定すると 08:00〜21:00 に等間隔（旧方式）")
    ap.add_argument("--luzz-on-base", action="store_true")
    ap.add_argument("--luzz-private", default="plush-charm", help="BASE で非公開の LUZZ key（カンマ区切り）")
    ap.add_argument("--captions-only", action="store_true", help="キャプションの導線だけ入れ直す")
    a = ap.parse_args()
    if a.captions_only:
        return captions_only()
    if not a.start:
        ap.error("--start が必要です")
    start = datetime.strptime(a.start, "%Y-%m-%d").replace(tzinfo=JST)
    state = json.loads((ROOT / "state.json").read_text()) if (ROOT / "state.json").exists() else {"posted": {}}
    old = {q["id"]: q for q in json.loads((ROOT / "queue.json").read_text())} if (ROOT / "queue.json").exists() else {}
    base_ids = {p["id"] for p in json.loads((ROOT.parent / "thumbs" / "products.json").read_text())["products"]}
    # LUZZ 新商品：BASE に公開済みのもの（ぬいぐるみチャームなど非公開は除く）は保留を外す
    reg = ROOT.parent / "luzz_catalog" / "base_register_result.json"
    if a.luzz_on_base and reg.exists():
        public = set(a.luzz_private.split(",")) if a.luzz_private else set()
        base_ids |= {r["key"] for r in json.loads(reg.read_text()) if r.get("base_item_id") and r.get("publish", "公開") == "公開" and r["key"] not in public}

    cfg, luzz = load_config(), luzz_ids()
    queue, it = [], slots(start, day_minutes(a.times, a.per_day), datetime.now(JST))
    for pid in order():
        src = THUMBS / "ig" / pid
        imgs = sorted(src.glob("*.png"), key=lambda p: int(p.stem))
        if not imgs:
            continue
        caption = (src / "caption.txt").read_text(encoding="utf-8")
        files = []
        for p in imgs:
            dst = ROOT / "posts" / pid / f"{p.stem}.jpg"
            if not dst.exists() or dst.stat().st_mtime < p.stat().st_mtime:
                to_jpeg(p, dst)
            files.append(f"posts/{pid}/{p.stem}.jpg")
        hold = (pid in GROUPS_WITH_NEW_LUZZ and not a.luzz_on_base) or (
            not pid.startswith("grp-") and not pid.isdigit() and pid not in base_ids)
        if pid in state["posted"] and pid in old:
            due = old[pid]["due"]
        elif hold:
            due = None  # 保留中は枠を使わない
        else:
            due = next(it).isoformat()
        if pid in state["posted"] and (ROOT / "posts" / pid / "caption.txt").exists():
            caption = (ROOT / "posts" / pid / "caption.txt").read_text(encoding="utf-8")  # 投稿済みは変えない
        else:
            caption = apply_cta(caption, pid, base_id(pid, luzz), cfg, due)
            (ROOT / "posts" / pid / "caption.txt").write_text(caption, encoding="utf-8")
        caption = caption.strip()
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
