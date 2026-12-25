#!/usr/bin/env python3
"""裁定表の節の「差し戻し」と「ほかの人の番」の試し。依存なし:
`python3 scripts/test_build_scope_progress_council.py -v`（macOS の既定の /usr/bin/python3＝3.9 でも同じく緑になること）

仕様から書く（箱 n=7629＝会員の申告）:
  手番が 席・CTO・他の箱・先方 の 00朝廷 の紙 → 推奨の有無にかかわらず差し戻しに入らず、「ほかの人の番」に数と紙の名が出る
  主君・孔明 の紙で推奨か選択肢が無い物、手番なし・語彙の外・frontmatter の無い紙 → 今までどおり差し戻し
"""
import argparse
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["BUILD_SCOPE_PROGRESS_LOCAL"] = os.path.join(HERE, "無い", "local.py")   # 会員の差し込み口に左右されない
import build_scope_progress as B  # noqa: E402

REC = "問い: 色\n選択肢: A 赤／B 青\n推奨: A\n"
OTHERS = ("席", "CTO", "他の箱", "先方")


class Council(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        old = (B.APPROVE, B.DESKS)
        self.addCleanup(lambda: (setattr(B, "APPROVE", old[0]), setattr(B, "DESKS", old[1])))
        B.APPROVE, B.DESKS = self._t.name, []

    def paper(self, name, teban=None, extra=""):
        head = "席: 試し\n" + (f"手番: {teban}\n" if teban else "") + extra
        self.raw(name, f"---\n{head}---\n# 試し\n")

    def raw(self, name, text):
        with open(os.path.join(B.APPROVE, name), "w", encoding="utf-8") as f:
            f.write(text)

    def back(self):
        items, koumei, sent = B.read_council([])
        return len(items), len(koumei), {p: why for _s, p, why in sent}

    def test_others_are_not_sent_back(self):
        """推奨が在っても無くても、4 語の紙は差し戻しに入らない"""
        for i, d in enumerate(OTHERS):
            self.paper(f"2026-01-0{i + 1}-在る.md", f"{d}｜直す {d}｜🔬 試し", REC)
            self.paper(f"2026-01-0{i + 1}-無い.md", f"{d}｜直す {d}｜🔬 試し")
        self.assertEqual(self.back(), (0, 0, {}))

    def test_others_listed_with_count_and_name(self):
        """生成した紙に、数・誰の番・紙の名・何を が出る。頭の数字と撃った時の 1 行にも数が出る"""
        for i, d in enumerate(OTHERS):
            self.paper(f"2026-01-0{i + 1}-{d}.md", f"{d}｜直す {d}｜🔬 試し")
        self.paper("2026-01-05-手番なし.md")
        lines, summary = B.build(argparse.Namespace(schedules=None, monsters=None, vault=None, runs=None, out=None))
        text = "\n".join(lines)
        self.assertIn("主君の答えは要らない）（4）", text)
        for i, d in enumerate(OTHERS):
            self.assertIn(f"| {d} | 2026-01-0{i + 1}-{d}.md | 直す {d} |", text)
        self.assertIn("（差し戻し: 1 件）", text)
        self.assertIn("・差し戻し 1・ほかの人の番 4）", text)
        self.assertIn("/ 差し戻し 1 / ほかの人の番 4 /", summary)

    def test_judged_papers_need_material(self):
        """主君・孔明 の紙は、推奨か選択肢が無ければ今までどおり差し戻し。そろっていれば表に出る"""
        for d in ("主君", "孔明"):
            self.paper(f"{d}-良い.md", f"{d}｜決める: 色｜🔬 試し", REC)
            self.paper(f"{d}-推奨なし.md", f"{d}｜決める: 色｜🔬 試し", "選択肢: A／B\n")
            self.paper(f"{d}-選択肢なし.md", f"{d}｜決める: 色｜🔬 試し", "推奨: A\n")
        self.assertEqual(self.back(), (1, 1, {"主君-推奨なし.md": "推奨なし", "主君-選択肢なし.md": "選択肢なし",
                                              "孔明-推奨なし.md": "推奨なし", "孔明-選択肢なし.md": "選択肢なし"}))

    def test_broken_papers_are_sent_back(self):
        """手番なし・語彙の外・frontmatter の無い紙は、今までどおり差し戻し"""
        self.paper("手番なし.md", None, REC)
        self.paper("手番も推奨もなし.md")
        self.paper("語彙の外.md", "だれか｜何か｜🔬 試し", REC)
        self.raw("頭なし.md", "# 頭の無い紙\n")
        n, k, sent = self.back()
        self.assertEqual((n, k, sorted(sent)), (0, 0, sorted(["手番なし.md", "手番も推奨もなし.md", "語彙の外.md", "頭なし.md"])))
        self.assertEqual(sent["頭なし.md"], "frontmatter が無い")


if __name__ == "__main__":
    unittest.main()
