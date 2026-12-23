#!/usr/bin/env python3
"""皆伝の道具 honjin_wt.py push と箱の門 pre-commit-box.sh の試験。依存なし: `python3 scripts/kit/scripts/皆伝/test_honjin_wt.py -v`

🚨 仕様（会員の提案 2 点・CTO 箱 n=5656）:
   ① 差分が無くても、自席の HEAD に origin/main に無い commit が在れば送る（前の push が途中で止まった後の撃ち直し）
      陽性対照: 差分ありは今どおり送る／陰性対照: 差分なし・送っていない commit 0 本なら何もしない
   ② 箱の門は commit が触る箱だけを検める。他の席の箱 B が語彙外でも、箱に触れない保存は通る
      陰性対照: 箱 B を含む保存は今どおり止まる。止まったら <道> の下で積んだ index を戻す
   ③ 出し切りの門: open は新しく切った木の git status 0 行を確かめてから通す。わざと出し切らない木（取り出しの
      直後に紙が消える）では止まる。既に在る木は印が在れば席の未 commit を止めない（陰性対照）・印が無く紙が欠けていれば止まる
   ④ 畳む口 close --only-missing: 手元に在る物が全部 HEAD と同じ中身のときだけ畳む。本物の変更・HEAD に無い紙・送っていない
      commit が 1 つでも在れば畳まない（陰性対照）。kill の形（index 無し・全件 `D `・残りは `??`）も畳める
   ⑤ 一時ファイルの門（箱 n=7000・会員の報告）: close は、作業木の 一時ファイル の置き場（中の OS の 11一時ファイル/・箱の 一時ファイル/）に
      HEAD と同じと確認できない紙が 1 本でも残れば rc 2 で畳まない。空の置き場（と .DS_Store だけ）は畳む（陰性対照）
🚨 本物の本陣・中の OS には触らない: 毎回、使い捨ての本陣の形（入れ子 2 本＋bare 2 本）を一時ディレクトリに作る。
"""
import os
import shlex
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))       # scripts/kit/scripts/皆伝
TOOLS = os.path.dirname(HERE)                            # scripts/kit/scripts
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
ENV.pop("HONJIN_WT_DIR", None)
ENV.pop("HONJIN_WT_FULL", None)
SID = "0123abcd"
BAD = "---\ntitle: 悪い箱\nstate: 未着手\nowner: x\nabsorb: x\nupdated: 2000-01-02\n---\n# 悪い箱\n"


def run(cwd, *a, env=None, check=True):
    p = subprocess.run(list(a), cwd=cwd, capture_output=True, text=True, env={**ENV, **(env or {})})
    if check and p.returncode != 0:
        raise AssertionError(f"{a} rc={p.returncode}\n{p.stdout}\n{p.stderr}")
    return p


def git(cwd, *a, check=True):
    return run(cwd, "git", *a, check=check)


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def write(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)


class Shelf(unittest.TestCase):
    """本陣（検体の本陣）の中に 中の OS（検体OS）が別の保管場所として入れ子。scripts は 検体OS/scripts への別名"""

    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp(prefix="honjin_wt_"))
        self.addCleanup(shutil.rmtree, self.d, True)
        hj = self.hj = os.path.join(self.d, "本陣")
        os1 = self.os1 = os.path.join(hj, "検体OS")
        sc = os.path.join(os1, "scripts")
        os.makedirs(os.path.join(sc, "git-hooks"))
        shutil.copy(os.path.join(HERE, "honjin_wt.py"), os.path.join(sc, "honjin_wt.py"))
        shutil.copy(os.path.join(TOOLS, "kiroku.py"), os.path.join(sc, "kiroku.py"))
        shutil.copy(os.path.join(TOOLS, "git-hooks", "pre-commit-box.sh"), os.path.join(sc, "git-hooks", "pre-commit-box.sh"))
        write(os.path.join(sc, "git-hooks", "pre-commit"), '#!/bin/sh\nsh "$(dirname "$0")/pre-commit-box.sh"\n')
        os.chmod(os.path.join(sc, "git-hooks", "pre-commit"), 0o755)
        write(os.path.join(os1, ".gitignore"), "11一時ファイル/\n__pycache__/\n")
        write(os.path.join(os1, "01商品資産", "a.md"), "base\n")
        os.symlink("検体OS/scripts", os.path.join(hj, "scripts"))
        write(os.path.join(hj, ".gitignore"), "検体OS/\n")
        write(os.path.join(hj, "c.txt"), "base\n")
        write(os.path.join(hj, "09アーカイブ", "案件", "2000-01-00-凍結", "証跡.md"), "凍結\n")   # open が外す道（sparse）
        os.makedirs(os.path.join(hj, "08プロジェクト"))
        for slug in ("2000-01-01-箱A", "2000-01-02-箱B"):
            run(hj, sys.executable, "scripts/kiroku.py", "box", "--slug", slug, "--title", "検体", "--state", "起案",
                "--owner", "検体", "--absorb", "なし")
        for r in (hj, os1):
            git(r, "init", "-q", "-b", "main")
            git(r, "config", "core.hooksPath", "scripts/git-hooks")
            git(r, "add", "-A")
            git(r, "commit", "-qm", "base")
            git(self.d, "init", "-q", "--bare", "-b", "main", r + ".git")
            git(r, "remote", "add", "origin", r + ".git")
            git(r, "push", "-q", "origin", "HEAD:main")
        out = self.wt_cmd(hj, "open", SID).stdout.strip().splitlines()[-1]
        self.w = out
        self.wi = os.path.join(out, "検体OS")

    def wt_cmd(self, cwd, *a, check=True):
        return run(cwd, sys.executable, os.path.join(self.hj, "scripts", "honjin_wt.py"), *a,
                   env={"HONJIN_ROOT": self.hj}, check=check)

    def origin(self, repo, path):
        return git(self.d, "--git-dir", repo + ".git", "show", f"main:{path}", check=False)

    def head(self, repo):
        return git(self.d, "--git-dir", repo + ".git", "rev-parse", "main").stdout.strip()

    def test_bad_paths_before_either_save(self):
        write(os.path.join(self.wi, "01商品資産/a.md"), "変更")
        write(os.path.join(self.w, "c.txt"), "変更")
        def tips():
            return [(git(w, "rev-parse", "HEAD").stdout, self.head(r),
                     git(w, "diff", "--cached").stdout)
                    for w, r in ((self.w, self.hj), (self.wi, self.os1))]
        before = tips()
        for cwd, paths, missing in [
            (self.w, ["無い.md"], ["無い.md"]),
            (self.wi, ["検体OS/01商品資産/a.md"], ["検体OS/01商品資産/a.md", "01商品資産/a.md"]),
            (self.w, ["main", ":(glob)*.txt"], ["main", ":(glob)*.txt"]),
            (self.w, ["c.txt", "検体OS/01商品資産/a.md", "誤 字", "検体OS/無い"],
             ["誤 字", "検体OS/無い"]),
        ]:
            with self.subTest(paths=paths):
                p = self.wt_cmd(cwd, "push", "-m", "検体", "--", *paths, check=False)
                self.assertEqual(tips(), before)
                self.assertEqual(p.returncode, 2)
                for name in missing:
                    self.assertIn(name, p.stderr)

    def test_lookup_failure_stops_before_save(self):
        git(self.w, "update-ref", "-d", "refs/remotes/origin/main")
        write(os.path.join(self.wi, "01商品資産/a.md"), "変更")
        before = self.head(self.os1)
        p = self.wt_cmd(self.w, "push", "-m", "検体", "--", "検体OS/01商品資産/a.md", "不明", check=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("git", p.stderr)
        self.assertIn("失敗", p.stderr)
        self.assertNotIn("見つからない道", p.stderr)
        self.assertEqual(self.head(self.os1), before)

    def test_delete_and_retry(self):
        os.unlink(os.path.join(self.w, "c.txt"))
        self.wt_cmd(self.w, "push", "-m", "削除", "--", "c.txt")
        self.assertNotEqual(self.origin(self.hj, "c.txt").returncode, 0)
        git(self.wi, "rm", "01商品資産/a.md")
        git(self.wi, "commit", "-qm", "削除")
        self.wt_cmd(self.wi, "push", "-m", "再送", "--", "01商品資産/a.md")
        self.assertEqual(self.head(self.os1), git(self.wi, "rev-parse", "HEAD").stdout.strip())

    def test_move_and_literal(self):
        git(self.w, "mv", "c.txt", "新 規.txt")
        self.wt_cmd(self.w, "push", "-m", "改名", "--", "c.txt", "新 規.txt")
        self.assertEqual(self.origin(self.hj, "新 規.txt").stdout, "base\n")
        self.assertNotEqual(self.origin(self.hj, "c.txt").returncode, 0)
        write(os.path.join(self.w, "[a].txt"), "対象")
        write(os.path.join(self.w, "a.txt"), "対象外")
        self.wt_cmd(self.w, "push", "-m", "文字", "--", "[a].txt")
        self.assertEqual(self.origin(self.hj, "[a].txt").stdout, "対象")
        self.assertNotEqual(self.origin(self.hj, "a.txt").returncode, 0)
        write(os.path.join(self.wi, "01商品資産/a.md"), "変更")
        self.wt_cmd(self.wi, "push", "-m", "一式", "--", "01商品資産")
        self.assertEqual(self.origin(self.os1, "01商品資産/a.md").stdout, "変更")

    def test_sparse_is_not_deletion(self):
        path = "09アーカイブ/案件/2000-01-00-凍結/証跡.md"
        self.assertFalse(os.path.exists(os.path.join(self.w, path)))
        before = self.head(self.hj)
        self.wt_cmd(self.w, "push", "-m", "凍結", "--", path)
        self.assertEqual(self.head(self.hj), before)

    # ---------- ① ----------
    def test_push_with_diff_lands(self):
        """陽性対照: 差分ありの push は今どおり載る"""
        write(os.path.join(self.w, "c.txt"), "直した\n")
        self.wt_cmd(self.w, "push", "-m", "検体", "--", "c.txt")
        self.assertEqual(self.origin(self.hj, "c.txt").stdout, "直した\n")

    def test_no_diff_but_unsent_commit_is_pushed(self):
        """差分なし・送っていない commit 1 本 → origin/main に載る（本陣と中の OS の両方）"""
        for top, path in ((self.w, "c.txt"), (self.wi, "01商品資産/a.md")):
            write(os.path.join(top, path), "未送り\n")
            git(top, "commit", "-qm", "前の push が途中で止まった", "--", path)
        self.wt_cmd(self.w, "push", "-m", "撃ち直し", "--", "c.txt", "検体OS/01商品資産/a.md")
        self.assertEqual(self.origin(self.hj, "c.txt").stdout, "未送り\n")
        self.assertEqual(self.origin(self.os1, "01商品資産/a.md").stdout, "未送り\n")

    def test_no_diff_nothing_unsent_does_nothing(self):
        """陰性対照: 差分なし・送っていない commit 0 本なら送らない（origin は動かない・rc=0）"""
        before = self.head(self.hj), self.head(self.os1)
        p = self.wt_cmd(self.w, "push", "-m", "検体", "--", "c.txt", "検体OS/01商品資産/a.md")
        self.assertEqual((self.head(self.hj), self.head(self.os1)), before)
        self.assertNotIn("push した", p.stdout)

    # ---------- ② ----------
    def _break_box_b_on_origin(self):
        """他の席が箱 B を語彙外のまま保存して同期された（門を抜けて origin に在る）"""
        write(os.path.join(self.hj, "08プロジェクト", "2000-01-02-箱B", "status.md"), BAD)
        git(self.hj, "commit", "-qm", "他の席の書きかけ", "--no-verify", "--", "08プロジェクト/2000-01-02-箱B/status.md")
        git(self.hj, "push", "-q", "origin", "HEAD:main")
        self.wt_cmd(self.w, "sync")

    def test_unrelated_commit_passes_with_bad_other_box(self):
        """箱 B が語彙外のまま、箱に触れない c.txt だけの push が通る"""
        self._break_box_b_on_origin()
        write(os.path.join(self.w, "c.txt"), "箱に触れない\n")
        self.wt_cmd(self.w, "push", "-m", "検体", "--", "c.txt")
        self.assertEqual(self.origin(self.hj, "c.txt").stdout, "箱に触れない\n")

    def test_other_good_box_passes_with_bad_other_box(self):
        """箱 A（語彙どおり）を直す push は、箱 B が語彙外でも通る"""
        self._break_box_b_on_origin()
        p = os.path.join(self.w, "08プロジェクト", "2000-01-01-箱A", "status.md")
        write(p, read(p) + "\n- 現在地: 検体\n")
        self.wt_cmd(self.w, "push", "-m", "検体", "--", "08プロジェクト/2000-01-01-箱A/status.md")
        self.assertIn("現在地: 検体", self.origin(self.hj, "08プロジェクト/2000-01-01-箱A/status.md").stdout)

    def test_commit_touching_bad_box_is_stopped_and_index_restored(self):
        """陰性対照: 箱 B を含む push は今どおり止まる。止まった後、index に積んだ物は戻っている"""
        write(os.path.join(self.w, "08プロジェクト", "2000-01-02-箱B", "status.md"), BAD)
        write(os.path.join(self.w, "c.txt"), "一緒に\n")
        before = self.head(self.hj)
        p = self.wt_cmd(self.w, "push", "-m", "検体", "--", "c.txt", "08プロジェクト/2000-01-02-箱B/status.md", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("pre-commit-box", p.stderr)
        self.assertIn("index は撃つ前の形に戻した", p.stderr)
        self.assertEqual(self.head(self.hj), before)
        self.assertEqual(git(self.w, "diff", "--cached", "--name-only").stdout.strip(), "")
        self.assertEqual(read(os.path.join(self.w, "c.txt")), "一緒に\n")   # 手元は変えない


    # ---------- ③ 出し切りの門 ----------
    def mark(self, top):
        return os.path.join(git(top, "rev-parse", "--absolute-git-dir").stdout.strip(), "honjin_wt-opened")

    def test_fresh_open_passes_gate_and_marks(self):
        """陽性対照: いま切った木は status 0 行で門を通り、2 本とも印が置かれる"""
        p = self.wt_cmd(self.hj, "open", "1111aaaa")
        self.assertIn("出し切りの門: 中の OS は git status 0 行", p.stdout)
        self.assertIn("出し切りの門: 本陣 は git status 0 行", p.stdout)
        w = p.stdout.strip().splitlines()[-1]
        self.assertFalse(os.path.exists(os.path.join(w, "09アーカイブ", "案件", "2000-01-00-凍結")))   # sparse で外した道は欠けに数えない
        for top in (w, os.path.join(w, "検体OS")):
            self.assertEqual(git(top, "status", "--porcelain").stdout, "")
            self.assertTrue(os.path.exists(self.mark(top)))

    def test_fresh_open_stops_when_not_fully_out(self):
        """わざと出し切らない木: 取り出しの直後に紙が消える（post-checkout）→ 門が止まり、撃ち直しても止まる"""
        hook = os.path.join(self.os1, "scripts", "git-hooks", "post-checkout")
        write(hook, '#!/bin/sh\nrm -f 01商品資産/a.md\n')
        os.chmod(hook, 0o755)
        git(self.os1, "add", "scripts/git-hooks/post-checkout")
        git(self.os1, "commit", "-qm", "出し切らない検体", "--no-verify")
        git(self.os1, "push", "-q", "origin", "HEAD:main")
        p = self.wt_cmd(self.hj, "open", "2222bbbb", check=False)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("出し切りの門: 中の OS の作業木", p.stderr)
        self.assertIn("git status が 1 行", p.stderr)
        w = os.path.join(os.path.dirname(self.w), "本陣-wt-2222bbbb")
        self.assertFalse(os.path.exists(self.mark(os.path.join(w, "検体OS"))))
        p = self.wt_cmd(self.hj, "open", "2222bbbb", check=False)          # 撃ち直し（在る＝作り直さない）でも素通りしない
        self.assertEqual(p.returncode, 1)
        self.assertIn("手元に無い追跡の紙が 1 本", p.stderr)

    def test_reopen_with_own_edits_passes(self):
        """陰性対照: 印の在る木は、席が直した・消した紙が在っても open を止めない"""
        write(os.path.join(self.wi, "01商品資産", "a.md"), "席の直し\n")
        os.remove(os.path.join(self.w, "c.txt"))
        p = self.wt_cmd(self.hj, "open", SID)
        self.assertIn("前に出し切った印が在る", p.stdout)

    def test_reopen_unmarked_broken_stops_and_clean_passes(self):
        """印の無い古い木: 紙が欠けていれば止まる／欠けが無ければ通って印を置く"""
        os.remove(self.mark(self.wi))
        os.remove(os.path.join(self.wi, "01商品資産", "a.md"))
        p = self.wt_cmd(self.hj, "open", SID, check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("close --only-missing", p.stderr)
        git(self.wi, "checkout", "--", "01商品資産/a.md")
        self.wt_cmd(self.hj, "open", SID)
        self.assertTrue(os.path.exists(self.mark(self.wi)))

    def test_close_interrupted_leaves_no_mark_and_open_stops(self):
        """畳む途中で落ちた木（実物の 4 本の形: index は残り一部だけ ` D`）を、次の open が拾う"""
        git(self.os1, "worktree", "lock", self.wi)                         # remove を落とす
        p = self.wt_cmd(self.w, "close", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(os.path.exists(self.mark(self.wi)))               # 畳む前に印は外れている
        git(self.os1, "worktree", "unlock", self.wi)
        os.remove(os.path.join(self.wi, "01商品資産", "a.md"))             # remove が紙を消した所で落ちた形
        p = self.wt_cmd(self.hj, "open", SID, check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("手元に無い追跡の紙が 1 本", p.stderr)

    def test_marked_but_index_lock_stops(self):
        """印が在っても index.lock が残っていれば止める"""
        gd = git(self.wi, "rev-parse", "--absolute-git-dir").stdout.strip()
        write(os.path.join(gd, "index.lock"), "")
        p = self.wt_cmd(self.hj, "open", SID, check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("index.lock", p.stderr)
        os.remove(os.path.join(gd, "index.lock"))

    # ---------- ④ 畳む口 ----------
    def break_wi(self, kill_shape=False):
        """中の OS の木を『消えた見え』にする: 紙 1 本を消す（kill の形は index も消して全件 `D `）"""
        os.remove(os.path.join(self.wi, "01商品資産", "a.md"))
        if kill_shape:
            gd = git(self.wi, "rev-parse", "--absolute-git-dir").stdout.strip()
            os.remove(os.path.join(gd, "index"))
            write(os.path.join(gd, "locked"), "initializing\n")

    def assert_kept(self, p):
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("畳まない", p.stderr)
        self.assertTrue(os.path.isdir(self.wi) and os.path.isdir(self.w))

    def test_close_only_missing_folds_missing_only(self):
        """陽性対照: 手元に無い紙だけ → 本数を見せて畳む。origin は動かない。素の close は畳まずに口を教える"""
        self.break_wi()
        before = self.head(self.hj), self.head(self.os1)
        p = self.wt_cmd(self.w, "close", check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("close --only-missing", p.stderr)
        p = self.wt_cmd(self.w, "close", "--only-missing")
        self.assertIn("手元に無い 1 本", p.stdout)
        self.assertFalse(os.path.exists(self.w))
        self.assertEqual((self.head(self.hj), self.head(self.os1)), before)
        self.wt_cmd(self.hj, "open", SID)                                   # 畳んだ後は切り直せる

    def test_close_only_missing_folds_kill_shape(self):
        """kill の形（index 無し・initializing の lock）も中身を突き合わせて畳む"""
        self.break_wi(kill_shape=True)
        p = self.wt_cmd(self.w, "close", "--only-missing")
        self.assertIn("手元に無い 1 本", p.stdout)
        self.assertFalse(os.path.exists(self.w))

    def test_close_only_missing_keeps_real_edit(self):
        """陰性対照: 本物の変更が 1 本混じれば畳まない"""
        self.break_wi()
        write(os.path.join(self.wi, ".gitignore"), "直した\n")
        self.assert_kept(self.wt_cmd(self.w, "close", "--only-missing", check=False))

    def test_close_only_missing_keeps_untracked(self):
        """陰性対照: HEAD に無い紙（本陣側）が 1 本在れば畳まない"""
        self.break_wi()
        write(os.path.join(self.w, "新しい紙.md"), "未保存\n")
        self.assert_kept(self.wt_cmd(self.w, "close", "--only-missing", check=False))

    def test_close_only_missing_keeps_unpushed_commit(self):
        """陰性対照: 送っていない commit が在れば畳まない"""
        write(os.path.join(self.w, "c.txt"), "未送り\n")
        git(self.w, "commit", "-qm", "未送り", "--no-verify", "--", "c.txt")
        self.break_wi()
        self.assert_kept(self.wt_cmd(self.w, "close", "--only-missing", check=False))


    # ---------- ⑤ 一時ファイルの門 ----------
    def assert_tmp_kept(self, p, *left):
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("一時ファイル", p.stderr)
        for f in left:
            self.assertIn(os.path.relpath(f, self.w), p.stderr)              # 残る紙の道を出す
            self.assertTrue(os.path.isfile(f), f)                            # 紙は消えていない
        self.assertTrue(os.path.isdir(self.wi) and os.path.isdir(self.w))

    def saved_tmp(self):
        f = os.path.join(self.wi, "11一時ファイル", "保存済み.txt")
        write(f, "保存済み\n")
        git(self.wi, "add", "-f", "--", f)
        git(self.wi, "commit", "-qm", "置き場の紙を保存")
        git(self.wi, "push", "-q", "origin", "HEAD:main")
        return f

    def test_close_folds_saved_tmp(self):
        self.saved_tmp()
        self.wt_cmd(self.w, "close")
        self.assertFalse(os.path.exists(self.w))

    def test_close_keeps_saved_tmp_and_extra(self):
        saved = self.saved_tmp()
        extra = os.path.join(self.wi, "11一時ファイル", "未保存.txt")
        write(extra, "途中")
        p = self.wt_cmd(self.w, "close", check=False)
        self.assert_tmp_kept(p, extra)
        self.assertNotIn(os.path.basename(saved), p.stderr)
        self.assertEqual(read(saved), "保存済み\n")
        self.assertEqual(read(extra), "途中")

    def test_close_keeps_changed_saved_tmp(self):
        f = self.saved_tmp()
        write(f, "変更後")
        git(self.wi, "add", "-f", "--", f)
        self.assert_tmp_kept(self.wt_cmd(self.w, "close", check=False), f)
        self.assertEqual(read(f), "変更後")

    def test_close_keeps_tmp_directory_link(self):
        link = os.path.join(self.wi, "11一時ファイル", "別名")
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(self.w, link)
        p = self.wt_cmd(self.w, "close", check=False)
        self.assert_tmp_kept(p)
        self.assertTrue(os.path.islink(link))

    def test_close_keeps_tmp_in_inner_os(self):
        """陽性対照: 中の OS の 11一時ファイル/ に紙が 1 本 → rc 2 で畳まない（素の close）"""
        f = os.path.join(self.wi, "11一時ファイル", "途中.txt")
        write(f, "途中\n")
        self.assertEqual(git(self.wi, "status", "--porcelain").stdout, "")  # git の外＝今までの門は見えない
        self.assert_tmp_kept(self.wt_cmd(self.w, "close", check=False), f)

    def test_close_keeps_tmp_in_box(self):
        """陽性対照: 箱の 一時ファイル/（深い所）に紙が 1 本 → rc 2。--only-missing でも同じ"""
        write(os.path.join(self.w, ".gitignore"), "検体OS/\n**/一時ファイル/\n")
        git(self.w, "commit", "-qm", "gi", "--no-verify", "--", ".gitignore")
        self.wt_cmd(self.w, "push", "-m", "gi", "--", ".gitignore")
        f = os.path.join(self.w, "08プロジェクト", "2000-01-01-箱A", "一時ファイル", "写し", "a.png")
        write(f, "png\n")
        self.assert_tmp_kept(self.wt_cmd(self.w, "close", check=False), f)
        self.assert_tmp_kept(self.wt_cmd(self.w, "close", "--only-missing", check=False), f)

    def test_close_folds_with_empty_tmp(self):
        """陰性対照: 置き場が空（.DS_Store だけ）なら今どおり畳む"""
        os.makedirs(os.path.join(self.wi, "11一時ファイル", "空の箱"))
        write(os.path.join(self.wi, "11一時ファイル", ".DS_Store"), "x")
        p = self.wt_cmd(self.w, "close")
        self.assertIn("畳んだ", p.stdout)
        self.assertFalse(os.path.exists(self.w))


class Refresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="更新 試験 ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.hj = self.base / "本陣"
        self.inner = self.hj / "検体OS"
        self.state = self.inner / "11一時ファイル"
        self.kit = self.base / "器"
        sc = self.inner / "scripts"
        sc.mkdir(parents=True)
        (self.hj / "scripts").symlink_to("検体OS/scripts")
        shutil.copy(Path(HERE) / "honjin_wt.py", sc)
        shutil.copy(Path(TOOLS) / "honjin.py", sc)
        write(self.hj / ".gitignore", "検体OS/\n")
        write(self.hj / ".claude/rules/主君.md", "# 主君 — 検体\n")
        write(self.inner / ".gitignore", "11一時ファイル/\n")
        write(sc / "make-kit.sh", "# kit\n")
        write(sc / "a.py", "# base\n")
        for name in ("make-kit.sh", "a.py"):
            for root in (self.kit, sc / "kit"):
                write(root / "scripts" / name, read(sc / name))
        shutil.copy(sc / "honjin.py", self.kit / "scripts")
        shutil.copy(sc / "honjin.py", sc / "kit/scripts")
        for repo in (self.hj, self.inner):
            git(repo, "init", "-q", "-b", "main")
            for name in git(repo, "ls-files", "-zo", "--exclude-standard").stdout.split("\0"):
                if name:
                    git(repo, "add", "--", name)
            git(repo, "commit", "-qm", "base")
            git(repo, "init", "-q", "--bare", "-b", "main", str(repo) + ".git")
            git(repo, "remote", "add", "origin", str(repo) + ".git")
            git(repo, "push", "-q", "origin", "main")
        self.w = Path(self.wt(self.hj, "open", SID).stdout.strip().splitlines()[-1])

    def wt(self, cwd, *args, check=True):
        return run(cwd, sys.executable, "scripts/honjin_wt.py", *args,
                   env={"HONJIN_ROOT": str(self.hj)}, check=check)

    def refresh(self, cwd):
        return run(cwd, sys.executable, "scripts/honjin.py", "refresh", cwd, self.kit,
                   env={"TMPDIR": str(self.base)}).stdout

    def changed(self, mine):
        write(self.kit / "scripts/a.py", "# new\n")
        write(self.kit / "紙.md", "新しい紙\n")
        if mine:
            write(self.w / "検体OS/scripts/a.py", "# mine\n")
        msg = self.refresh(self.w)
        cmd = shlex.split(next(x for x in msg.splitlines() if x.strip().endswith("--apply-rules")))
        out = Path(cmd[-2])
        self.assertEqual(out.parent, self.state)
        self.assertIn(str(out / "差分.md"), msg)
        self.assertEqual(read(self.w / "検体OS/scripts/a.py"), "# mine\n" if mine else "# new\n")
        run(self.w, *cmd)
        self.assertEqual(read(self.w / "検体OS/紙.md"), "新しい紙\n")
        self.wt(self.w, "push", "-m", "更新", "--", "検体OS/scripts/a.py",
                "検体OS/scripts/kit/scripts/a.py", "検体OS/紙.md")
        self.wt(self.w, "close")
        self.assertFalse(self.w.exists())
        self.assertTrue(read(out / "差分.md"))
        self.assertEqual(read(out / "混ぜた紙/中の OS/紙.md"), "新しい紙\n")
        if mine:
            self.assertTrue((out / "器と違う道具/scripts/a.py.diff").is_file())

    def test_changed(self):
        self.changed(False)

    def test_kept(self):
        self.changed(True)

    def test_two(self):
        other = Path(self.wt(self.hj, "open", "1234abcd").stdout.strip().splitlines()[-1])
        for w in (other, self.w):
            write(self.kit / "紙.md", w.name)
            msg = self.refresh(w)
            cmd = shlex.split(next(x for x in msg.splitlines() if x.strip().endswith("--apply-rules")))
            self.wt(w, "close")
            self.assertEqual(read(Path(cmd[-2]) / "混ぜた紙/中の OS/紙.md"), w.name)
        self.assertEqual(len(list(self.state.glob("器の更新-*/差分.md"))), 2)

    def test_current(self):
        self.assertIn("判定: 更新なし", self.refresh(self.w))
        self.wt(self.w, "close")
        self.assertFalse(self.w.exists())
        self.assertFalse(list(self.base.glob("器の取得-*")))
        self.assertIn("判定: 更新なし", self.refresh(self.hj))
        self.assertEqual(len(list(self.state.glob("器の更新-*/差分.md"))), 2)
        self.assertFalse(git(self.inner, "status", "--porcelain").stdout)

    def test_unrelated(self):
        paper = self.w / "検体OS/11一時ファイル/途中.txt"
        write(paper, "残す")
        self.refresh(self.w)
        self.assertEqual(self.wt(self.w, "close", check=False).returncode, 2)
        self.assertEqual(read(paper), "残す")
        self.assertEqual(list(paper.parent.iterdir()), [paper])

    def test_failed_copy_is_retained(self):
        (self.kit / "scripts/make-kit.sh").unlink()
        result = run(self.w, sys.executable, "scripts/honjin.py", "refresh", self.w, self.kit,
                     env={"TMPDIR": str(self.base)}, check=False)
        self.assertNotEqual(result.returncode, 0)
        copy, = self.base.glob("器の取得-*")
        self.assertIn(str(copy), result.stdout)
        self.assertTrue((copy / "kit/scripts/a.py").exists())

    def test_fallback(self):
        # 根の一時領域が git に載る場合は書かない
        write(self.inner / ".gitignore", "")
        self.assertIn("畳む前に読む", self.refresh(self.w))
        self.assertTrue(list((self.w / "検体OS/11一時ファイル").glob("器の更新-*/差分.md")))

    def test_legacy_update(self):
        run(self.w, sys.executable, self.kit / "scripts/honjin.py", "update", self.w, self.kit)
        self.assertTrue(list((self.w / "検体OS/11一時ファイル").glob("器の更新-*/差分.md")))


if __name__ == "__main__":
    unittest.main()
