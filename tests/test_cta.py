import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from cta import apply_cta, check, load_config  # noqa: E402

CFG = {"pages": [{"key": "first", "name": "はじめての1本", "category": 7473997, "items": [1]},
                 {"key": "long", "name": "長く使う1本", "category": 7474000, "items": [1, 2]},
                 {"key": "ball", "name": "ボール", "category": 6887073, "items": [3]}],
       "weekly": [{"from": "2026-12-18", "line": "▶ 今週A"}, {"from": "2026-12-25", "line": "▶ 今週B"}]}

PADDLE = """X｜エックス

価格：¥25,520（税込）　通常 ¥31,900 → 20%OFF

【買い方】
・BASE：プロフィールのリンクから「X」
・LINE：公式LINEに「エックス」と送るだけ。同じ価格でご注文いただけます
・迷ったら中村（@7aaami3）に相談してください。一緒に選びます
在庫は公式LINEで。

#ピックルボール #ピックルボールパドル
"""


class T(unittest.TestCase):
    def test_paddle_in_page(self):
        c = apply_cta(PADDLE, "1", 1, CFG, "2026-12-20T08:00:00+09:00")
        self.assertIn("・BASE：プロフィールのリンク →「はじめての1本」から「X」", c)
        self.assertIn("・迷ったら公式LINEで中村（@7aaami3）", c)
        self.assertIn("▶ 今週A", c)
        self.assertIn("通常 ¥31,900 → 20%OFF", c)  # 価格・割引表示は変えない

    def test_idempotent_and_weekly_switch(self):
        c1 = apply_cta(PADDLE, "1", 1, CFG, "2026-12-20T08:00:00+09:00")
        self.assertEqual(c1, apply_cta(c1, "1", 1, CFG, "2026-12-20T08:00:00+09:00"))
        c2 = apply_cta(c1, "1", 1, CFG, "2026-12-26T08:00:00+09:00")
        self.assertIn("▶ 今週B", c2)
        self.assertNotIn("▶ 今週A", c2)
        self.assertEqual(c2.count("公式LINEで中村"), 1)

    def test_paddle_not_in_page(self):
        c = apply_cta(PADDLE, "9", 9, CFG)
        self.assertIn("・BASE：プロフィールのリンクから「X」。ほかのパドルは目的別のページ", c)

    def test_group_ball(self):
        g = PADDLE.replace("から「X」", "から各商品ページへ").replace("#ピックルボールパドル", "#ピックルボールボール")
        c = apply_cta(g, "grp-ball", None, CFG)
        self.assertIn("・BASE：プロフィールのリンク →「ボール」から各商品ページへ", c)

    def test_limits(self):
        with self.assertRaises(ValueError):
            check("あ" * 2201)
        with self.assertRaises(ValueError):
            check(" ".join(f"#t{i}" for i in range(31)))
        check(" ".join(f"#t{i}" for i in range(30)))

    def test_repo_captions_within_limits(self):
        root = Path(__file__).resolve().parent.parent
        load_config()  # cta.json が読めること
        for f in (root / "posts").glob("*/caption.txt"):
            check(f.read_text(encoding="utf-8"), f.parent.name)


if __name__ == "__main__":
    unittest.main()
