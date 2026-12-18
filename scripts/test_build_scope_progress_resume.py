#!/usr/bin/env python3
"""全体像の「再開の合図」（read_resumes）が、どの墓標の resume を読むかの試し。依存なし:
`python3 scripts/test_build_scope_progress_resume.py -v`（macOS の既定の /usr/bin/python3＝3.9 でも同じく緑になること）

仕様から書く（終わりの定義・箱 n=6871＝会員の頼み）:
  09アーカイブ/案件/ の直下を 1 回なめ、フォルダなら <箱>/status.md、.md のファイルならそのファイルを墓標として読む。
    名前はどちらも <箱>（1 枚物は .md を落とす）。resume は 何を｜誰から｜どこで の 3 部
  陽性対照: フォルダの墓標の resume は今までどおり出る
  陰性対照: resume が空の 1 枚物・resume が空のフォルダ・status.md の無いフォルダ・.md でないファイル は出ない
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_scope_progress as B  # noqa: E402


def box(resume):
    fm = "---\ntitle: 試し\nstate: 完了\n" + (f"resume: {resume}\n" if resume is not None else "") + "---\n# 試し\n"
    return fm


class Resumes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        g = cls.tmp.name
        files = {
            os.path.join("2026-01-01-フォルダの箱", "status.md"): box("返事を読む｜田中さん｜Chatwork の部屋"),
            "2026-01-02-1枚物の箱.md": box("見積りを見る｜佐藤さん｜メール"),
            "2026-01-03-空の1枚物.md": box(None),
            os.path.join("2026-01-04-空のフォルダ", "status.md"): box(None),
            os.path.join("2026-01-05-statusの無いフォルダ", "メモ.md"): box("出てはいけない｜誰か｜どこか"),
            "2026-01-06-紙でない.txt": box("出てはいけない｜誰か｜どこか"),
        }
        for rel, text in files.items():
            p = os.path.join(g, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
        cls.old = B.GRAVES
        B.GRAVES = g
        cls.rows = B.read_resumes()

    @classmethod
    def tearDownClass(cls):
        B.GRAVES = cls.old
        cls.tmp.cleanup()

    def test_folder_grave_still_read(self):
        """陽性対照: フォルダの墓標は今までどおり出る"""
        self.assertIn({"name": "2026-01-01-フォルダの箱", "what": "返事を読む", "who": "田中さん", "where": "Chatwork の部屋"}, self.rows)

    def test_single_file_grave_read(self):
        """1 枚物の墓標の resume が出る・名前は .md 無し・3 部が取れる"""
        self.assertIn({"name": "2026-01-02-1枚物の箱", "what": "見積りを見る", "who": "佐藤さん", "where": "メール"}, self.rows)

    def test_only_two_rows(self):
        """陰性対照 4 つ（空の 1 枚物・空のフォルダ・status.md の無いフォルダ・.txt）は出ない"""
        self.assertEqual(sorted(r["name"] for r in self.rows), ["2026-01-01-フォルダの箱", "2026-01-02-1枚物の箱"])


if __name__ == "__main__":
    unittest.main()
