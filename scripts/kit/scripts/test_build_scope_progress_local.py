#!/usr/bin/env python3
"""全体像の生成器の「会員の差し込み口」（scripts/local/build_scope_progress_local.py）の試し。依存なし:
`python3 scripts/test_build_scope_progress_local.py -v`（macOS の既定の /usr/bin/python3＝3.9 でも同じく緑になること）

仕様から書く（終わりの定義・箱 n=6875＝会員の頼み）:
  local の紙が無い → 何も差し替えない（今と同じ出力）・00朝廷 の紙の本文は読まない
  local が在る → 表 LOCAL_HOOKS（read_material・read_paper_material・is_body_ask）のうち定義された名前だけを差し替える
    読む前に kit（生成器）を差し込む＝local から kit.cell を使える・差し替える前の器の版は kit.KIT_ORIGINAL
  00朝廷 の紙: local が read_paper_material を差し替えたときだけ本文を読み、frontmatter が空の鍵だけ埋める（frontmatter に在る鍵が勝つ）
  ⛔ 落ちる（黙って器の読み方に戻らない）: 構文の誤り・読むときの例外・表の名前が関数でない・表に無い公開の関数（打ち違い）
"""
import importlib.util
import os
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
