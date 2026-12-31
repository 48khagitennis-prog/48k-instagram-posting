#!/usr/bin/env python3
"""GitHub Actions から定期実行：期限が来た Instagram 投稿を 1 本だけ公開する。標準ライブラリのみ。

安全装置
- 実際に送信するのは環境変数 IG_LIVE=1 のときだけ（既定は dry-run）。
- 1 回の実行で最大 1 本。前回の投稿から MIN_GAP_MIN 分たっていなければ待つ。
- 公開の直前に state.json へ "publishing" を記録してコミットする。結果が分からないまま
  終わった投稿は自動で再送せず、次回の実行でアカウントの最近の投稿とキャプションを照合して
  公開済みか確かめる（二重投稿を防ぐ）。
- "hold" の付いた投稿は出さない。

必要な環境変数（GitHub の Secrets / Variables）
  IG_TOKEN    … Instagram ログイン方式の長期アクセストークン
  IG_USER_ID  … Instagram プロアカウントの ID
  IMAGE_BASE  … 画像の公開 URL の先頭（例 https://raw.githubusercontent.com/<owner>/<repo>/main）
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE, STATE = ROOT / "queue.json", ROOT / "state.json"
# システムユーザーのトークン（Facebook ログイン経由）は graph.facebook.com、Instagram ログインのトークンは graph.instagram.com
HOST = os.environ.get("IG_HOST") or "graph.facebook.com"
VER = "v24.0"
LIVE = os.environ.get("IG_LIVE") == "1"
MIN_GAP_MIN = int(os.environ.get("MIN_GAP_MIN", "50"))
JST = timezone(timedelta(hours=9))
REST_DAYS = {"2027-01-01"}  # この日（日本時間）は、遅れている分も含めて投稿しない


def now():
    t = os.environ.get("FAKE_NOW")
    return datetime.fromisoformat(t) if t else datetime.now(JST)


def api(path, params, method="POST"):
    params = dict(params, access_token=os.environ["IG_TOKEN"])
    url = f"https://{HOST}/{VER}/{path}"
    data = urllib.parse.urlencode(params).encode()
    if method == "GET":
        url, data = url + "?" + data.decode(), None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method), timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"Instagram API {e.code}: {body}") from None


def wait_ready(cid):
    for _ in range(36):
        st = api(cid, {"fields": "status_code"}, "GET").get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"container {cid} {st}")
        time.sleep(5)
    raise RuntimeError(f"container {cid} timeout")


def load(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save_state(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def caption_of(item):
    return (ROOT / "posts" / item["id"] / "caption.txt").read_text(encoding="utf-8").strip()


def head(text):
    return " ".join(text.split())[:80]


def reconcile(state):
    """結果が分からない投稿を、最近の投稿のキャプションで照合する。"""
    pending = [k for k, v in state["posted"].items() if v.get("status") == "publishing"]
    if not pending:
        return True
    if not LIVE:
        print("dry-run: 照合待ち", pending)
        return False
    recent = api(f"{os.environ['IG_USER_ID']}/media", {"fields": "id,caption,timestamp", "limit": "25"}, "GET")["data"]
    heads = {head(m.get("caption") or ""): m for m in recent}
    queue = {q["id"]: q for q in load(QUEUE, [])}
    for k in pending:
        m = heads.get(head(caption_of(queue[k])))
        if m:
            state["posted"][k].update(status="published", media_id=m["id"], published_at=m["timestamp"], reconciled=True)
            print("照合：公開済みでした", k, m["id"])
        else:
            # 公開されていない。人の確認なしに再送はしない
            state["posted"][k]["status"] = "needs_review"
            print("照合：公開が見つからない（要確認・再送しない）", k)
    save_state(state)
    return True


def main():
    queue, state = load(QUEUE, []), load(STATE, {"posted": {}})
    if not reconcile(state):
        return 0
    t = now()
    if t.astimezone(JST).date().isoformat() in REST_DAYS:
        print("お休みの日なので投稿しません")
        return 0
    done = [v for v in state["posted"].values() if v.get("published_at")]
    if done:
        last = max(datetime.fromisoformat(v["published_at"].replace("+0000", "+00:00")) for v in done)
        if t - last < timedelta(minutes=MIN_GAP_MIN):
            print("前回の投稿から間が短いので待ちます")
            return 0
    due = [q for q in queue if q["id"] not in state["posted"] and not q.get("hold")
           and datetime.fromisoformat(q["due"]) <= t]
    if not due:
        print("期限の来た投稿はありません", t.isoformat())
        return 0
    item = min(due, key=lambda q: q["due"])
    cap = caption_of(item)
    base = os.environ.get("IMAGE_BASE", "https://example.invalid").rstrip("/")
    urls = [f"{base}/{p}" for p in item["images"]]
    if not 1 <= len(urls) <= 10 or len(cap) > 2200 or cap.count("#") > 30:
        raise SystemExit(f"{item['id']}: 枚数・文字数・ハッシュタグ数が上限外")
    print(f"投稿：{item['id']}（{len(urls)} 枚、予定 {item['due']}）")
    if not LIVE:
        for u in urls:
            print("  ", u)
        print("dry-run: 送信していません")
        return 0

    uid = os.environ["IG_USER_ID"]
    quota = api(f"{uid}/content_publishing_limit", {"fields": "quota_usage,config"}, "GET")
    print("投稿上限:", quota)
    if len(urls) == 1:
        cid = api(f"{uid}/media", {"image_url": urls[0], "caption": cap})["id"]
    else:
        kids = [api(f"{uid}/media", {"image_url": u, "is_carousel_item": "true"})["id"] for u in urls]
        for k in kids:
            wait_ready(k)
        cid = api(f"{uid}/media", {"media_type": "CAROUSEL", "children": ",".join(kids), "caption": cap})["id"]
    wait_ready(cid)
    # ここから先は結果が曖昧になり得るので、先に記録してから公開する
    state["posted"][item["id"]] = {"status": "publishing", "container": cid, "at": t.isoformat()}
    save_state(state)
    if os.environ.get("COMMIT_HOOK"):
        os.system(os.environ["COMMIT_HOOK"])
    res = api(f"{uid}/media_publish", {"creation_id": cid})
    info = api(res["id"], {"fields": "id,permalink,timestamp"}, "GET")
    state["posted"][item["id"]] = {"status": "published", "media_id": info["id"], "permalink": info.get("permalink"),
                                   "published_at": info["timestamp"], "due": item["due"]}
    save_state(state)
    print("公開しました:", info.get("permalink"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
