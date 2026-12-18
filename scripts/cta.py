"""キャプション末尾のCTA（導線）を整える。

計画書（plans/sns_funnel_plan.md §3-3）の型:
  【買い方】
  ・BASE：プロフィールのリンク →「とりあえず買いたい方」から「{商品名}」
  ・LINE：公式LINEに「{商品名}」と送るだけ。同じ価格でご注文いただけます
  ・迷ったら公式LINEで中村（@7aaami3）に相談してください…
  {今週の1行}（note・YouTube の案内。cta.json の weekly）

- 目的別ページは cta.json の pages（BASE カテゴリに実際に入っている商品番号）で決める。
  入っていない商品には目的別ページ名を付けない（着地先と食い違わないように）。
- 何度かけても同じ結果になる（冪等）。価格・割引の表示には触れない。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IG_MAX_CHARS = 2200
IG_MAX_TAGS = 30
PURPOSE_PADDLE = ("first", "long", "exp", "tournament")  # 複数に入る商品はこの順で先のページ
GROUP_PAGE = {"grp-ball": "ball"}

BASE_RE = re.compile(r"^・BASE：プロフィールのリンク(?: →「[^」]+」)?から(「(?P<name>.+?)」|各商品ページへ)")
WEEKLY_MARK = "▶ "


def load_config(path=None):
    return json.loads(Path(path or ROOT / "cta.json").read_text(encoding="utf-8"))


def weekly_line(cfg, due):
    """due（ISO 文字列 or None）の時点で有効な「今週の1行」。"""
    rows = sorted(cfg.get("weekly", []), key=lambda r: r["from"])
    if not rows:
        return None
    day = (due or "")[:10]
    hit = [r for r in rows if r["from"] <= day] if day else []
    return (hit[-1] if hit else rows[0])["line"]


def kind_of(caption, post_id):
    if post_id in GROUP_PAGE or post_id.startswith("grp-"):
        return "group"
    tags = caption.strip().splitlines()[-1]
    if "#ピックルボールパドル" in tags:
        return "paddle"
    return "other"


def page_for(cfg, base_id, kind, post_id):
    pages = {p["key"]: p for p in cfg["pages"]}
    if kind == "group":
        return pages.get(GROUP_PAGE.get(post_id))
    if base_id is None:
        return None
    keys = PURPOSE_PADDLE if kind == "paddle" else ("ball", "net")
    for k in keys:
        if k in pages and int(base_id) in pages[k]["items"]:
            return pages[k]
    return None


def apply_cta(caption, post_id, base_id, cfg, due=None):
    lines = caption.rstrip("\n").split("\n")
    kind = kind_of(caption, post_id)
    page = page_for(cfg, base_id, kind, post_id)
    # 以前に入れた「今週の1行」は外してから入れ直す
    lines = [l for l in lines if not l.startswith(WEEKLY_MARK)]
    i_base = next((i for i, l in enumerate(lines) if BASE_RE.match(l)), None)
    if i_base is None:
        raise ValueError(f"{post_id}: 【買い方】の BASE 行が見つかりません")
    m = BASE_RE.match(lines[i_base])
    target = f"「{m.group('name')}」" if m.group("name") else "各商品ページへ"
    if page:
        lines[i_base] = f"・BASE：プロフィールのリンク →「{page['name']}」から{target}"
    elif kind == "paddle":
        lines[i_base] = (f"・BASE：プロフィールのリンクから{target}。"
                         "ほかのパドルは目的別のページ（とりあえず買いたい方／長く使う／経験者／大会）で比べられます")
    else:
        lines[i_base] = f"・BASE：プロフィールのリンクから{target}"
    i_ask = next((i for i, l in enumerate(lines) if l.startswith("・迷ったら")), None)
    if i_ask is None:
        raise ValueError(f"{post_id}: 「迷ったら」の行が見つかりません")
    lines[i_ask] = re.sub(r"^・迷ったら(公式LINEで)?中村", "・迷ったら公式LINEで中村", lines[i_ask])
    w = weekly_line(cfg, due)
    if w:
        lines.insert(i_ask + 1, w)
    out = "\n".join(lines) + "\n"
    check(out, post_id)
    return out


def check(caption, post_id=""):
    if len(caption) > IG_MAX_CHARS:
        raise ValueError(f"{post_id}: キャプションが {len(caption)} 字（上限 {IG_MAX_CHARS}）")
    n = len(re.findall(r"(?<!\S)#\S+", caption))
    if n > IG_MAX_TAGS:
        raise ValueError(f"{post_id}: ハッシュタグが {n} 個（上限 {IG_MAX_TAGS}）")
