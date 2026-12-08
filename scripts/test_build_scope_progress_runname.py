#!/usr/bin/env python3
"""全体像の Routine の節（便）の「実行」の列が、窓の便名と時刻をどう読むかの試し。依存なし:
`python3 scripts/test_build_scope_progress_runname.py -v`（macOS の既定の /usr/bin/python3＝3.9 でも同じく緑になること）

仕様から書く（終わりの定義・箱 n=6349＝会員の報告）:
  実行の列は、窓に面の英語名（context-bank-youtube）で書く便を、label の括弧の外の英語の語（YouTube）でも引く。
    比べるときは大文字小文字を揃え、窓の便名は - _ . で切った語でも比べる
    陰性対照: 2 本以上の便の label に出る語では引かない（見分けられない）。括弧の途中の英語では引かない（今までの決め）
  窓の開始時刻は Z も +0900（コロン無し）も +09:00 も同じ時差で読む＝同じ瞬間は同じ表示になり、新しい方が残る
    陰性対照: +0900 を頭の時刻だけで読むと、+9 以外の機体で 9 時間ずれる
"""
import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_scope_progress as B  # noqa: E402

FIRE_TS = "2026-01-10T00:00:00Z"
SCHEDULES = [
    {"id": "cccc0001", "label": "ナレッジバンク YouTube の取り込み（毎朝）", "cron": "0 6 * * *"},
    {"id": "cccc0002", "label": "Gmail の仕分け（朝）", "cron": "0 7 * * *"},
    {"id": "cccc0003", "label": "Gmail の返事の下書き（夕）", "cron": "0 17 * * *"},
    {"id": "cccc0004", "label": "合図の便（合図 support で起きる）", "cron": "*/5 * * * *"},
    {"id": "cccc0005", "label": "時差の便（tz-probe）", "cron": "0 8 * * *"},
]
FIRES = [{"schedule_id": s["id"], "result": "spawned"} for s in SCHEDULES]
# 開始ISO<TAB>便名<TAB>結果<TAB>実行id<TAB>中身
TSV = [
    "2026-01-10T06:00:00+09:00\tcontext-bank-youtube\t成功",
    "2026-01-10T07:00:00+09:00\tgmail-sort\t成功",
    "2026-01-10T05:00:00+09:00\tsupport-watch\t成功",
    # 同じ便の 2 行: Z の行（01:00Z）と +0900 の行（09:30+0900＝00:30Z）。新しいのは Z の行
    #   （+0900 を頭の時刻だけで読むと 09:30 になり、古い +0900 の行が最新に見える）
    "2026-01-10T01:00:00Z\ttz-probe\t失敗",
    "2026-01-10T09:30:00+0900\ttz-probe\t成功",
]


def jl(rows):
    return "".join(json.dumps(dict(r, ts=FIRE_TS), ensure_ascii=False) + "\n" for r in rows)


class RunName(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 表示の時差を機体に依らず決める（+9 以外の機体の形で撃つ）
        cls.old_tz = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()
        cls.tmp = tempfile.TemporaryDirectory()
        t = cls.tmp.name
        sd, rd = os.path.join(t, "sched"), os.path.join(t, "routine")
        os.makedirs(sd), os.makedirs(rd)
        runs = os.path.join(t, "便の実行-2026-01.tsv")
        for path, text in ((os.path.join(sd, "schedules.json"), json.dumps({"schedules": SCHEDULES}, ensure_ascii=False)),
                           (os.path.join(sd, "fires.log"), jl(FIRES)),
                           (os.path.join(rd, "routines.json"), json.dumps({"routines": []})),
                           (os.path.join(rd, "runs.log"), ""),
                           (runs, "".join(f"{line}\tr1\t\n" for line in TSV))):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        B.SCHED_DIR, B.ROUTINE_DIR = sd, rd
        rows, _src, found = B.read_routine(None, runs)
        assert found
        cls.rows = {r["便"]: r for r in rows}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        if cls.old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = cls.old_tz
        time.tzset()

    def row(self, head):
        hits = [r for k, r in self.rows.items() if k.startswith(head)]
        self.assertEqual(len(hits), 1, head)
        return hits[0]

    def test_outside_paren_word_matches_face_name(self):
        self.assertEqual(self.row("ナレッジバンク")["実行"], "01-09 21:00 成功",
                         "括弧の外の YouTube で context-bank-youtube を引く")

    def test_shared_word_and_paren_middle_do_not_match(self):
        self.assertEqual(self.row("Gmail の仕分け")["実行"], "なし", "2 本の便に出る Gmail では引かない")
        self.assertEqual(self.row("Gmail の返事")["実行"], "なし", "2 本の便に出る Gmail では引かない")
        self.assertEqual(self.row("合図の便")["実行"], "なし", "括弧の途中の support では引かない（support-watch を切った support でも）")

    def test_offset_without_colon_reads_same_as_z(self):
        self.assertEqual(B.short_ts("2026-01-10T09:30:00+0900"), B.short_ts("2026-01-10T00:30:00Z"))
        self.assertEqual(B.short_ts("2026-01-10T09:30:00+09:00"), "01-10 00:30")

    def test_newest_row_wins_across_offset_forms(self):
        self.assertEqual(self.row("時差の便")["実行"], "01-10 01:00 失敗",
                         "Z の行（01:00Z）が +0900 の行（00:30Z）より新しい")


if __name__ == "__main__":
    unittest.main()
