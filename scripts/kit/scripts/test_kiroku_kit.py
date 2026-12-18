#!/usr/bin/env python3
"""器の kiroku.py の試験（2026-12-18 会員の頼み）。依存なし: `python3 scripts/test_kiroku_kit.py -v`

🚨 仕様（会員の頼みの対照 4 つ）から書く:
   1. 答えの紙の無い主君の手番の箱 S と、対象に「箱 S）」を書いた 答え の行（日付＝S の updated）→ kotae が変える（任せる も数える）
   2. 対象に S が無い／S を前方に含む別の slug だけ／焼き先が 在庫・手が要った／日付が S の updated より前 → 変えない
   3. --check で「主君｜A か B を選ぶ｜🔬 …」（updated が ATAMA_SINCE 以後）→ 赤
   4. 「主君｜決める: A か B を選ぶ｜🔬 …」と「主君｜見る: 紙を読む｜🔬 …」→ 緑（全角の ： も・（判断）は 決める: の古い書き方）
   ＋ 帳簿の返りが切れて結べない → exit 2 で 1 字も変えない／updated が古い箱は頭が無くても赤にしない
🚨 本物の帳簿は引かない（KIROKU_KOTAE_STUB の偽の返り）・本物の棚は触らない（mktemp の一時リポと、その作業木）。検体に人の名前を入れない。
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
KIROKU = HERE / "kiroku.py"
sys.path.insert(0, str(HERE))
import kiroku as K  # noqa: E402

S = "2026-12-18-済んだ事をまた聞く根を調べる"
DAY = "2026-12-18"
MAT = "\n## 決裁待ちの材料\n問い: 検体\n"


def status(teban, updated=DAY):
    return (f"---\ntitle: 検体\nstate: 実行中\n手番: {teban}\nowner: 孔明\nresume: \nnext: \nabsorb: なし\n"
            f"due: \ntmp_ttl: \nupdated: {updated}\n---\n# 検体\n{MAT}")


def ledger_text(rows, total=None):
    head = f"total_matched={len(rows) if total is None else total} / 返した件数={len(rows)}"
    body = [f"id={i} | score=9.0 | {d} | 開発 | 孔明 | 判定 | {t} | 判定 | {m}\n  裁定: 検体" for i, d, t, m in rows]
    return "\n".join([head, *body]) + "\n"


def git(*a, cwd=None):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout


class SlugKotae(unittest.TestCase):
    def run_kotae(self, rows, total=None):
        t = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        repo = t / "honjin"
        d = repo / "08プロジェクト" / S
        d.mkdir(parents=True)
        (d / "status.md").write_text(status("主君｜決める: 根をどこで断つか｜🔬 検体の実測"), encoding="utf-8")
        git("init", "-q", "-b", "main", str(repo))
        git("add", "08プロジェクト", cwd=repo)
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x", cwd=repo)
        wt = t / "honjin-wt-0000aaaa"
        git("worktree", "add", "-q", "--detach", str(wt), cwd=repo)
        stub = t / "stub.json"
        stub.write_text(json.dumps({S: ledger_text(rows, total)}, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "KIROKU_KOTAE_STUB": str(stub)}
        p = subprocess.run([sys.executable, str(KIROKU), "kotae", str(wt / "08プロジェクト"), "--apply"],
                           env=env, capture_output=True, text=True, timeout=60)
        return p, (wt / "08プロジェクト" / S / "status.md").read_text(encoding="utf-8")

    def test_1_answer_naming_slug_changes(self):
        p, text = self.run_kotae([("900", DAY, f"根を断つ所（箱 {S}）", "答え")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.strip().endswith("status.md"), p.stderr)
        self.assertIn("手番: 孔明｜主君の答え id=900 をこの箱に落とす", text)
        p, text = self.run_kotae([("901", DAY, f"08プロジェクト/{S} の続き", "任せる")])
        self.assertIn("id=901", text, p.stderr)

    def test_2_non_matches_do_not_change(self):
        cases = {
            "S が無い": [("910", DAY, "別の件（箱 2026-12-18-別の箱）", "答え")],
            "前方に含む別の slug": [("911", DAY, f"（箱 {S}-その2）", "答え"), ("912", DAY, f"x{S}）", "答え")],
            "焼き先が違う": [("913", DAY, f"（箱 {S}）", "（在庫）"), ("914", DAY, f"（箱 {S}）", "手が要った")],
            "日付が updated より前": [("915", "2026-12-17", f"（箱 {S}）", "答え")],
        }
        for why, rows in cases.items():
            with self.subTest(why):
                p, text = self.run_kotae(rows)
                self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)
                self.assertIn("結べない: ", p.stderr)
                self.assertIn("手番: 主君｜決める:", text)

    def test_truncated_return_is_exit_2(self):
        p, text = self.run_kotae([("920", DAY, "無関係", "答え")], total=80)
        self.assertEqual((p.returncode, p.stdout), (2, ""), p.stderr)
        self.assertIn("手番: 主君｜決める:", text)

    def test_slug_names_boundaries(self):
        n = K.kotae_slug_names
        for ok in (f"箱 {S}）", f"08プロジェクト/{S}/status.md", S, f"{S}、次", f"{S}｜x", f"「{S}」", f"{S} の"):
            self.assertTrue(n(ok, S), ok)
        for ng in (f"{S}-2", f"{S}x", f"a{S}）", f"_{S}", f"-{S}"):
            self.assertFalse(n(ng, S), ng)
        self.assertEqual(K.kotae_slug_hits([("1", DAY, f"（箱 {S}）", "答え")], S, ""), [])   # updated が読めない箱は結ばない


class AtamaGate(unittest.TestCase):
    def check(self, what, updated=DAY):
        fm = K.parse_frontmatter(status(f"主君｜{what}｜🔬 検体の実測", updated))
        return K.check_values(fm, MAT)

    def test_3_no_head_is_red(self):
        self.assertTrue(any("頭が無い" in w for w in self.check("A か B を選ぶ")))

    def test_4_heads_are_green(self):
        for what in ("決める: A か B を選ぶ", "見る: 紙を読む", "決める：A か B を選ぶ", "見る：紙を読む",
                     "やる: 画面で鍵を作る", "A か B を選ぶ（判断）"):
            with self.subTest(what):
                self.assertEqual(self.check(what), [])

    def test_old_boxes_are_not_red(self):
        self.assertEqual(self.check("A か B を選ぶ", updated="2026-12-17"), [])


if __name__ == "__main__":
    unittest.main()
