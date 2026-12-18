#!/usr/bin/env python3
"""受け持ちから外した箱は 09アーカイブ/外した/ へ移す＝板（build_scope_progress.py）が数えない（箱 n=6866・会員の要望）。

器の決まり（CLAUDE.md の置き場の表）: 取引の終わり・紛争・移管で受け持ちから外した箱は、消さずに箱ごと
`09アーカイブ/外した/<slug>/` へ `git mv` する。状態は箱の在り処だけで分かる＝一覧のファイル（外す語の表）を足さない
（足すと状態を決める所が『在り処』と『一覧』の 2 つになりずれる）。CTO の器の同じ決まりは `04アーカイブ/外した/`。

この試験は、板が 08プロジェクト/ と 09アーカイブ/案件/ しか箱として読まないことを固定する:
  - 外した箱の slug・題は板に出ない・--check も外した箱を名指さない
  - 🔬 陽性対照: 08プロジェクト/ の残す箱は板に出る／同じ外した箱を 08プロジェクト/ に置けば板に出る
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
KEEP = "2026-12-01-残す箱の検体"
GONE = "2026-12-02-外した箱の検体"
GONE_TITLE = "外した箱の題ZQGONE"


def box(title):
    return f"---\ntitle: {title}\nstate: 実行中\n手番: \nowner: 孔明\nupdated: 2026-12-01\n---\n# {title}\n"


class Okiba(unittest.TestCase):
    def board(self, gone_in_proj):
        t = pathlib.Path(tempfile.mkdtemp())
        try:
            honjin, inner = t / "honjin", t / "honjin" / "中のOS"
            for d in ("00朝廷", "08プロジェクト", "09アーカイブ/案件", "docs", "中のOS"):
                (honjin / d).mkdir(parents=True, exist_ok=True)
            (honjin / "08プロジェクト" / KEEP).mkdir()
            (honjin / "08プロジェクト" / KEEP / "status.md").write_text(box("残す箱の題ZQKEEP"), encoding="utf-8")
            g = honjin / ("08プロジェクト" if gone_in_proj else "09アーカイブ/外した") / GONE
            g.mkdir(parents=True)
            (g / "status.md").write_text(box(GONE_TITLE), encoding="utf-8")
            for d in ("sched", "routine"):
                (t / d).mkdir()
            mons = t / "monsters.json"
            mons.write_text(json.dumps({"monsters": []}))
            out = t / "SCOPE.md"
            env = {**os.environ, "MIKOTO_OS_ROOT": str(inner), "HONJIN_ROOT": str(honjin),
                   "SCHEDULER_DIR": str(t / "sched"), "ROUTINE_DIR": str(t / "routine")}
            bsp = HERE / "build_scope_progress.py"
            p = subprocess.run([sys.executable, str(bsp), "--monsters", str(mons), "--out", str(out),
                                "--runs", str(t / "none.tsv")], capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            c = subprocess.run([sys.executable, str(bsp), "--monsters", str(mons), "--out", str(out),
                                "--runs", str(t / "none.tsv"), "--check"], capture_output=True, text=True, env=env, timeout=120)
            return out.read_text(encoding="utf-8"), c.returncode, c.stdout + c.stderr
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_removed_box_is_not_on_board(self):
        text, rc, log = self.board(gone_in_proj=False)
        self.assertIn(KEEP, text)          # 🔬 陽性対照: 08プロジェクト/ の箱は出る
        self.assertNotIn(GONE, text)
        self.assertNotIn(GONE_TITLE, text)
        self.assertNotIn(GONE, log)        # --check（全箱の検め）も外した箱を見ない

    def test_positive_same_box_in_proj_is_on_board(self):   # 🔬 陽性対照: 外した箱も 08プロジェクト/ に在れば出る
        text, _rc, _log = self.board(gone_in_proj=True)
        self.assertIn(GONE, text)


if __name__ == "__main__":
    unittest.main()
