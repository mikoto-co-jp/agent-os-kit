#!/usr/bin/env python3
"""全体像の生成器の「会員の差し込み口」（scripts/local/build_scope_progress_local.py）の試し。依存なし:
`python3 scripts/test_build_scope_progress_local.py -v`（macOS の既定の /usr/bin/python3＝3.9 でも同じく緑になること）

仕様から書く（終わりの定義・箱 n=6875＝会員の頼み）:
  local の紙が無い → 何も差し替えない（今と同じ出力）・00朝廷 の紙の本文は読まない
  local が在る → 表 LOCAL_HOOKS（read_material・read_paper_material・is_body_ask）のうち定義された名前だけを差し替える
    読む前に kit（生成器）を差し込む＝local から kit.cell を使える・差し替える前の器の版は kit.KIT_ORIGINAL
  00朝廷 の紙: local が read_paper_material を差し替えたときだけ本文を読み、frontmatter が空の鍵だけ埋める（frontmatter に在る鍵が勝つ）
  ⛔ 落ちる（黙って器の読み方に戻らない）: 構文の誤り・読むときの例外・表の名前が関数でない・表に無い公開の関数（打ち違い）
  runs_dirs（箱 n=6886＝会員の頼み）: local が runs_dirs(default) で 1 か所を返したら、Routine の節の実行の列は
    その窓だけを読む＝本陣のルートの窓に置いた試しの 1 行が出ない（陽性対照: local が無ければ出る）
    ⛔ 返りが中の OS・本陣の外を指したら ValueError・道の一覧でなければ TypeError（黙って既定へ戻らない）
"""
import importlib.util
import os
import sys
import json
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SRC = os.path.join(HERE, "build_scope_progress.py")
_n = [0]


def fresh(local_path):
    """生成器をまっさらに読み直す（差し替えは import のときに起きる＝試しごとに別のモジュール）"""
    _n[0] += 1
    name = f"bsp_local_test_{_n[0]}"
    old = os.environ.get("BUILD_SCOPE_PROGRESS_LOCAL")
    os.environ["BUILD_SCOPE_PROGRESS_LOCAL"] = local_path
    try:
        spec = importlib.util.spec_from_file_location(name, SRC)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        if old is None:
            os.environ.pop("BUILD_SCOPE_PROGRESS_LOCAL", None)
        else:
            os.environ["BUILD_SCOPE_PROGRESS_LOCAL"] = old


LOCAL_OK = '''
kit = globals().get("kit")


def _bold(line):
    return line.replace("**", "")


def read_material(body):
    out = kit.KIT_ORIGINAL["read_material"]("\\n".join(_bold(x) for x in (body or "").splitlines()))
    return out


def read_paper_material(body):
    return read_material(body)


def is_body_ask(opts):
    o = kit.cell(opts)
    return not o or o.startswith("（体を動かす") or o[0] in "—―－-"
'''

BOX_BODY = "# 試し\n\n## 決裁待ちの材料\n- **問い**: 赤か青か\n- **選択肢**: A 赤／B 青\n- **推奨**: A\n- **決めないと**: 刷れない\n"


def paper(fm_extra, body):
    return "---\n席: 試しの席\n手番: 主君｜決める: 色｜🔬 試し\n" + fm_extra + "---\n" + body


class Local(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = os.path.join(self.d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def council(self, B, papers):
        ap = os.path.join(self.d, "00朝廷")
        os.makedirs(ap, exist_ok=True)
        for name, text in papers.items():
            self.write(os.path.join("00朝廷", name), text)
        B.APPROVE = ap
        B.DESKS = []
        return B.read_council([])

    # --- 無い ---
    def test_no_local_changes_nothing(self):
        """陽性対照: local の紙が無ければ何も差し替えない＝3 つとも器の版のまま"""
        B = fresh(os.path.join(self.d, "無い.py"))
        self.assertEqual(B.LOCAL_USED, [])
        for n in B.LOCAL_HOOKS:
            self.assertIs(getattr(B, n), B.KIT_ORIGINAL[n])
        self.assertEqual(B.read_paper_material(BOX_BODY), {})
        self.assertTrue(B.is_body_ask(""))
        self.assertFalse(B.is_body_ask("—（選ぶ物は無い）"))

    def test_no_local_paper_body_not_read(self):
        """local が無いとき 00朝廷 の紙は frontmatter だけ＝本文に材料が在っても「推奨なし」で差し戻し（今どおり）"""
        B = fresh(os.path.join(self.d, "無い.py"))
        items, koumei, sent_back = self.council(B, {"2026-01-01-本文だけの紙.md": paper("", BOX_BODY.replace("**", ""))})
        self.assertEqual(items, [])
        self.assertEqual([r[2] for r in sent_back], ["推奨なし"])

    # --- 在る ---
    def test_local_replaces_only_hooks(self):
        """local が在れば表の 3 つだけ差し替える・kit.cell と kit.KIT_ORIGINAL を使える"""
        B = fresh(self.write("local/ok.py", LOCAL_OK))
        self.assertEqual(B.LOCAL_USED, ["read_material", "read_paper_material", "is_body_ask"])
        self.assertEqual(B.read_material(BOX_BODY)["推奨"], "A")
        self.assertTrue(B.is_body_ask("—（選ぶ物は無い）"))
        self.assertIsNot(B.KIT_ORIGINAL["read_material"], B.read_material)

    def test_local_partial(self):
        """定義した名前だけ差し替える（is_body_ask だけ定義＝read_material は器の版のまま）"""
        B = fresh(self.write("local/part.py", 'def is_body_ask(opts):\n    return True\n'))
        self.assertEqual(B.LOCAL_USED, ["is_body_ask"])
        self.assertIs(B.read_material, B.KIT_ORIGINAL["read_material"])
        self.assertTrue(B.is_body_ask("A／B"))

    def test_local_paper_body_fills_empty_keys(self):
        """local が read_paper_material を差し替えたら本文で空の鍵を埋める・frontmatter に在る鍵が勝つ"""
        B = fresh(self.write("local/ok.py", LOCAL_OK))
        items, koumei, sent_back = self.council(B, {
            "2026-01-01-本文だけの紙.md": paper("", BOX_BODY),
            "2026-01-02-前に推奨の在る紙.md": paper("推奨: B\n", BOX_BODY),
        })
        self.assertEqual(sent_back, [])
        got = {r["rec"]: r for r in items}
        self.assertEqual(sorted(got), ["A", "B"])
        self.assertEqual(got["A"]["opts"], "A 赤／B 青")
        self.assertEqual(got["B"]["q"], "赤か青か")   # 推奨は frontmatter の B が勝ち、空の 問い は本文から

    # --- 落ちる ---
    def test_syntax_error_raises(self):
        """構文の誤りは落ちる（黙って器の読み方に戻らない）"""
        with self.assertRaises(SyntaxError):
            fresh(self.write("local/bad.py", "def read_material(body)\n    return {}\n"))

    def test_exception_raises(self):
        """読むときの例外は落ちる"""
        with self.assertRaises(ZeroDivisionError):
            fresh(self.write("local/boom.py", "x = 1 / 0\n"))

    def test_not_callable_raises(self):
        """表の名前が関数でない物は落ちる"""
        with self.assertRaises(TypeError):
            fresh(self.write("local/notfn.py", "read_material = {}\n"))

    def test_stray_public_function_raises(self):
        """表に無い公開の関数（打ち違い・表の外の関数の差し替え）は落ちる・_ で始まる下ごしらえは通る"""
        with self.assertRaises(TypeError):
            fresh(self.write("local/typo.py", "def read_materials(body):\n    return {}\n"))
        with self.assertRaises(TypeError):
            fresh(self.write("local/other.py", "def read_council(projects):\n    return [], [], []\n"))
        B = fresh(self.write("local/helper.py", "import re\nKEYS = ('推奨',)\ndef _h(x):\n    return x\n"))
        self.assertEqual(B.LOCAL_USED, [])


class RunsDirs(unittest.TestCase):
    """Routine の節の実行の列が、差し込み口の runs_dirs で決めた窓だけを読むか"""

    def setUp(self):
        self.old_tz = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.honjin = os.path.join(t, "本陣")
        self.inner = os.path.join(self.honjin, "中のOS")
        self.sd, self.rd = os.path.join(t, "sched"), os.path.join(t, "routine")
        for d in (self.sd, self.rd):
            os.makedirs(d)
        sched = [{"id": "dddd0001", "label": "試しの便（probe-bin）", "cron": "0 6 * * *"}]
        files = {
            os.path.join(self.sd, "schedules.json"): json.dumps({"schedules": sched}, ensure_ascii=False),
            os.path.join(self.sd, "fires.log"): json.dumps({"schedule_id": "dddd0001", "result": "spawned",
                                                            "ts": "2026-01-10T06:00:00Z"}) + "\n",
            os.path.join(self.rd, "routines.json"): json.dumps({"routines": []}),
            os.path.join(self.rd, "runs.log"): "",
            # 中の OS の窓（在る＝取得不能にならない）には別の便だけ・本陣のルートの窓に試しの 1 行
            os.path.join(self.inner, "11一時ファイル", "便の実行-2026-01.tsv"): "2026-01-10T05:00:00Z\tother-bin\t成功\tr0\t\n",
            os.path.join(self.honjin, "11一時ファイル", "便の実行-2026-01.tsv"): "2026-01-10T06:00:00Z\tprobe-bin\t成功\tr1\t\n",
        }
        for path, text in files.items():
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)

    def tearDown(self):
        self.tmp.cleanup()
        if self.old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.old_tz
        time.tzset()

    def local(self, text):
        p = os.path.join(self.tmp.name, "local", "runs.py")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def ran(self, B):
        B.ROOT, B.HONJIN = self.inner, self.honjin
        B.RUNS_DIRS = [os.path.join(self.inner, "11一時ファイル"), os.path.join(self.honjin, "11一時ファイル")]
        B.SCHED_DIR, B.ROUTINE_DIR, B.PROC_DIRS = self.sd, self.rd, []
        rows, _src, found = B.read_routine(None, None)
        self.assertTrue(found)
        return [r["実行"] for r in rows if r["便"].startswith("試しの便")]

    def test_no_local_reads_both(self):
        """陽性対照: local が無ければ 2 か所を読む＝本陣のルートの窓の 1 行が実行の列に出る"""
        B = fresh(os.path.join(self.tmp.name, "無い.py"))
        self.assertIs(B.runs_dirs, B.KIT_ORIGINAL["runs_dirs"])
        self.assertEqual(self.ran(B), ["01-10 06:00 成功"])

    def test_local_one_dir_hides_honjin_root(self):
        """local が中の OS の 1 か所だけを返す → 本陣のルートの窓の 1 行は出ない"""
        B = fresh(self.local("def runs_dirs(default):\n    return default[:1]\n"))
        self.assertEqual(B.LOCAL_USED, ["runs_dirs"])
        self.assertEqual(self.ran(B), ["なし"])

    def test_local_outside_raises(self):
        """中の OS・本陣の外（他の会員・共有の場所）を指したら落ちる（黙って既定へ戻らない）"""
        B = fresh(self.local("def runs_dirs(default):\n    return default + ['/tmp']\n"))
        with self.assertRaises(ValueError):
            self.ran(B)
        B = fresh(self.local("import os\ndef runs_dirs(default):\n    return [os.path.join(default[0], '..', '..', '..')]\n"))
        with self.assertRaises(ValueError):
            self.ran(B)

    def test_local_symlink_out_raises(self):
        """置き場の中のリンクが外を指す道も落ちる（道の字面でなく realpath で比べる）"""
        out = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, out)
        os.symlink(out, os.path.join(self.inner, "外へのリンク"))
        B = fresh(self.local("import os\ndef runs_dirs(default):\n    return [os.path.join(os.path.dirname(default[0]), '外へのリンク')]\n"))
        with self.assertRaises(ValueError):
            self.ran(B)

    def test_local_bad_shape_raises(self):
        """道の一覧でない返り（文字列 1 本・空・None）は落ちる"""
        for ret in ("default[0]", "[]", "None"):
            B = fresh(self.local(f"def runs_dirs(default):\n    return {ret}\n"))
            with self.assertRaises(TypeError, msg=ret):
                self.ran(B)


if __name__ == "__main__":
    unittest.main()
