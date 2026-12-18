#!/usr/bin/env python3
"""kiroku.py の任意の鍵 `返事の場所:` の試験（CTO 箱 n=6883・会員の頼み 会話 7a19b5ea seq 212）。依存なし: `python3 scripts/test_kiroku_reply_place.py -v`

🚨 仕様から書く（丞相孔明の本文: 手番を 先方 にするとき、返事の見張りが読む `返事の場所:` を同じ 1 手で箱に書く）:
   1. 手番 先方 の箱に `返事の場所: gmail:<口座>:thread:<id>` → --check 緑（直す前は「表に無いキー」で赤＝陽性対照）
   2. `返事の場所:` の無い箱 → 今どおり緑（今在る箱を赤にしない）
   3. `kiroku.py box --返事の場所 …` は手番の次の行に書き、引数なしで書き直しても残す・無い箱には行を足さない
   4. 状態を社の表へ移した紙（状態の 7 欄が無い）に `返事の場所:` → 赤（正本は表の reply_place＝同じ事を 2 か所に持たない。表の判定の無い器では飛ばす）
🚨 本物の棚は触らない（mktemp の一時の棚）。同じ試験を中の OS（scripts/）と器（scripts/kit/scripts/）の隣の kiroku.py に当てる。
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
KIROKU = HERE / "kiroku.py"
sys.path.insert(0, str(HERE))
import kiroku as K  # noqa: E402

TEBAN = "先方｜見積りの返事（期待日 2026-12-20）｜🔬 送った"
PLACE = "gmail:info:thread:18c0abc123"


def status(extra=""):
    return (f"---\ntitle: 検体\nstate: 実行中\n手番: {TEBAN}\n{extra}owner: 孔明\nresume: \nnext: 来たら読む\nabsorb: なし\n"
            f"due: \ntmp_ttl: \nupdated: 2026-12-18\n---\n# 検体\n")


class ReplyPlace(unittest.TestCase):
    def setUp(self):
        self.t = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        self.boxes = self.t / "08プロジェクト"
        self.box = self.boxes / "2026-12-18-検体"
        self.box.mkdir(parents=True)

    def check(self, text):
        (self.box / "status.md").write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, "-I", str(KIROKU), "--check", str(self.box / "status.md")],
                              capture_output=True, text=True, env=dict(os.environ, HONJIN_ROOT=str(self.t)))

    def box_cmd(self, *a):
        return subprocess.run([sys.executable, "-I", str(KIROKU), "box", "--root", str(self.boxes), "--slug", self.box.name, *a],
                              capture_output=True, text=True, env=dict(os.environ, HONJIN_ROOT=str(self.t)))

    def test_1_place_is_green(self):
        p = self.check(status(f"返事の場所: {PLACE}\n"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_1_none_with_reason_is_green(self):
        p = self.check(status("返事の場所: 無し（電話で返事が来る）\n"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_2_absent_is_green(self):
        p = self.check(status())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_3_box_writes_after_teban_and_keeps(self):
        (self.box / "status.md").write_text(status(), encoding="utf-8")
        p = self.box_cmd("--返事の場所", PLACE)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        lines = (self.box / "status.md").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[lines.index(f"手番: {TEBAN}") + 1], f"返事の場所: {PLACE}")
        p = self.box_cmd("--next", "来たら読む（2）")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn(f"返事の場所: {PLACE}\n", (self.box / "status.md").read_text(encoding="utf-8"))

    def test_3_box_adds_no_line_when_absent(self):
        (self.box / "status.md").write_text(status(), encoding="utf-8")
        p = self.box_cmd("--next", "来たら読む（2）")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("返事の場所", (self.box / "status.md").read_text(encoding="utf-8"))

    @unittest.skipUnless(hasattr(K, "on_table"), "この器は社の表の判定を持たない")
    def test_4_on_table_paper_is_red(self):
        p = self.check(f"---\ntitle: 検体\nabsorb: なし\ntmp_ttl: \n返事の場所: {PLACE}\n---\n# 検体\n")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("社の表に書く", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
