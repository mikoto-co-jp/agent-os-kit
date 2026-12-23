#!/usr/bin/env python3
"""席ごとに 本陣 と 中の OS の作業木を切り、他席に触れずに commit/push する（皆伝の機体だけに置く・器の版 本陣-1）。

皆伝の機体は席（常駐の席・便）が何体も同時に本陣で起きる。git の index は 1 本しかなく全席で共有される（規矩 X-1'）ので、
1 席がフォルダを動かしている間、他席の git は index.lock で落ちるか、他席の動かし途中を自分の commit に拾う。
⇒ 席は自分の作業木で手を動かし、保存はこの道具で道を全部書いて 1 回で撃つ（開発の陣の席ごとの作業木と同じ形）。

本陣の中に中の OS が別の保管場所として入れ子になっている（本陣の .gitignore に `<中の OS>/`）。
⇒ 席の作業木も**入れ子で 2 本**切る: `<作業場>/<本陣>-wt-<席ID>/` と、その中の `<中の OS>/`。
   こうすると `scripts -> <中の OS>/scripts` の別名も、本陣の hook（core.hooksPath=scripts/git-hooks）も、席の作業木の中で今と同じに解ける。
   ⛔ 片方だけ切らない——中の OS が無いと本陣の hook の置き場が空になり、**門が黙って撃たれない**（git は hook が無ければ何も言わない）。
中の OS の名前は本陣の `scripts` の別名の先から読む（固有値を書かない）。⛔ 外への写し（origin）が無い棚では撃たない（作業木は origin/main から切る）。

usage:
  python3 honjin_wt.py open <short_id>               席の作業木 2 本を切る（在ればそのパスを返すだけ）。stdout 最終行＝本陣側のパス
  python3 honjin_wt.py sync                          自席の作業木 2 本を origin/main へ追随させる（cwd が自席の作業木の中）
  python3 honjin_wt.py push -m <msg> -- <path>...    <path> だけを commit して origin/main へ push する。
                                                     今いる作業木の根からの道を指定。存在しない道があれば両方とも保存せず終了（削除・改名・未送信の再送は可）。
                                                     差分が無くても、自席の HEAD に origin/main に無い commit が在れば送る（0 本なら何もしない）。
                                                     門（hook）が commit を止めたら、<path> の下で index に積んだ物を戻してから止まる
                                                     `<中の OS>/` で始まる道は中の OS の作業木で、それ以外は本陣の作業木で commit する
  python3 honjin_wt.py close                         自席の作業木 2 本を畳む。未 commit か未 push が在れば何も消さず rc=1
  python3 honjin_wt.py close --only-missing          『消えた見えだけ』の作業木 2 本を畳む（open が出し切れなかった木）。
                                                     手元に在る物が全部 HEAD と同じ中身・HEAD が origin/main の祖先・index の差が削除だけ、
                                                     のときだけ畳む（本数を数えて見せる）。1 本でも違えば何も消さず rc=1

🚪 出し切りの門（open）: 新しく切った木は git status が 0 行・index.lock 無しのときだけ通し、作業木の git の置き場に
   印（OPENED_MARK）を置く。既に在る木は、印が在れば通す（席の未 commit は止めない）。印が無ければ
   手元に無い追跡の紙・index.lock・取り出し途中の lock（initializing）を数え、1 つでも在れば止まる（rc=1）。
   🔑 close は畳む前に印を消す: `git worktree remove` は紙を先に消し git の置き場（index と印）を最後に消すので、
      畳む途中で落ちると index の残った ` D` の木に印だけが残る（2 万本の再現で 2,032 本 ` D`・印あり＝実物の 4 本と同じ形）。
   🔬 取り出しの途中で落ちた木は「在る＝作り直さない」で素通りし、git status で数千本が『消えた』見えのまま残った
      （誰かがそこで保存すると一括の削除が origin に載る）。kill の再現では index 未書き込み・全件 `D `・
      initializing の lock が残る形、実物では index は在り一部だけ ` D` の形＝門は形を問わず拾う。

前提:   git 2.38 以上（git merge-tree --write-tree を使う・macOS に元から在る Apple git 2.39 で足りる）。足りなければ撃つ前に「git 2.38 以上が要る」と言って止まる（need_git）。

置き場: 既定は `<本陣>/<中の OS>/11一時ファイル/作業場/`（両方の保管場所で git の外＝**規則を 1 行も足さずに置ける**）。
        `HONJIN_WT_DIR` で替えられる。対象の本陣は `HONJIN_ROOT`（既定はこの道具の置き場から引く）。
        ⛔ 作業場が git の外でなければ切らない（check-ignore で確かめる）。
"""
import os
import re
import subprocess
import sys

REMOTE = "origin"
BRANCH = "main"
INNER = None   # 中の OS の名前。本陣の scripts の別名の先から読む（_inner）
ARCHIVED_BOXES = "09アーカイブ/案件"
PUSH_TRIES = 5
OPENED_MARK = "honjin_wt-opened"   # 作業木の git の置き場（作業木ごと）に置く「出し切った」印
REGEN = ("__pycache__", ".DS_Store")   # 畳む口で数えない作り直せる物
GIT_MIN = (2, 38)   # replay が `git merge-tree --write-tree` を使う（2.38 から）。`--merge-base=`（2.40 から）は使わない＝macOS に元から在る Apple git 2.39 で動く




class Stop(Exception):
    def __init__(self, rc, msg):
        super().__init__(msg)
        self.rc = rc


def git(*args, cwd=None, check=True, env=None):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                       env={**os.environ, **(env or {})})
    if check and p.returncode != 0:
        raise Stop(2, f"❌ git {' '.join(args)} が失敗（rc={p.returncode}）: {p.stderr.strip()}")
    return p


def honjin_root():
    """対象の本陣。`HONJIN_ROOT` が無ければ**本器の置き場から引く**（cwd は見ない）:
    中の OS/scripts に在れば 中の OS の本体の親、本陣の中（箱の下）に在れば本陣の本体。席の作業木の中の本器から撃っても本体を返す。"""
    if os.environ.get("HONJIN_ROOT"):
        return os.path.realpath(os.environ["HONJIN_ROOT"])
    here = os.path.dirname(os.path.realpath(__file__))
    p = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=here, check=False)
    if p.returncode == 0:
        main = os.path.dirname(os.path.realpath(p.stdout.strip()))
        # 中の OS に在れば その親（本陣の別名 scripts が中の OS を指す）、本陣の中（箱の下）に在れば本陣の本体
        parent = os.path.dirname(main)
        sc = os.path.join(parent, "scripts")
        if os.path.islink(sc) and os.path.realpath(sc) == os.path.join(main, "scripts"):
            return parent
        return main
    raise Stop(2, "⛔ 本陣が分からない。HONJIN_ROOT を渡すか、本陣の中の道具から撃つ")


def _inner(root):
    """中の OS の名前＝本陣の scripts（別名）の先の親のフォルダ名。別名でなければ本陣の形ではない"""
    global INNER
    if INNER:
        return INNER
    sc = os.path.join(root, "scripts")
    if not os.path.islink(sc):
        raise Stop(2, f"⛔ {sc} が別名でない＝本陣の形ではない（古い形の棚は先に honjin.py move）")
    tgt = os.path.realpath(sc)
    if os.path.dirname(os.path.dirname(tgt)) != os.path.realpath(root):
        raise Stop(2, f"⛔ {sc} の先（{tgt}）が本陣の中の OS ではない")
    INNER = os.path.basename(os.path.dirname(tgt))
    return INNER


def _need_origin(repo):
    if git("remote", "get-url", REMOTE, cwd=repo, check=False).returncode != 0:
        raise Stop(2, f"⛔ {repo} に外への写し（{REMOTE}）が無い。この道具は外への写しを作った後の皆伝の機体で使う")


def workspace(root):
    return os.environ.get("HONJIN_WT_DIR") or os.path.join(root, _inner(root), "11一時ファイル", "作業場")


def _common(cwd):
    return os.path.realpath(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=cwd).stdout.strip())


def _worktrees(repo):
    out = git("worktree", "list", "--porcelain", cwd=repo).stdout
    return {os.path.realpath(l.split(" ", 1)[1]) for l in out.splitlines() if l.startswith("worktree ")}


def _ensure_ignored(root, ws):
    """作業場が本陣でも中の OS でも git の外か。外でなければ切らない（作業木が git status に出て、誰かの add に混じる）。"""
    os.makedirs(ws, exist_ok=True)
    for repo in (root, os.path.join(root, INNER)):
        rel = os.path.relpath(os.path.realpath(ws), os.path.realpath(repo))
        if rel.startswith(".."):
            continue                               # その保管場所の外＝関係ない
        if git("check-ignore", "-q", rel + "/", cwd=repo, check=False).returncode != 0:
            raise Stop(2, f"⛔ 作業場 {ws} が {repo} の git の外ではない。.gitignore に載せてから（または HONJIN_WT_DIR を替えて）撃つ")


def cmd_open(short_id):
    if not re.fullmatch(r"[0-9a-f]{8}", short_id or ""):
        raise Stop(2, f"❌ short_id は 16 進 8 桁（例: 1dcde143）: {short_id!r}")
    root = honjin_root()
    inner_root = os.path.join(root, _inner(root))
    _need_origin(root); _need_origin(inner_root)
    ws = workspace(root)
    _ensure_ignored(root, ws)
    dest = os.path.join(ws, f"{os.path.basename(root)}-wt-{short_id}")
    inner_dest = os.path.join(dest, INNER)

    fresh_outer = fresh_inner = False
    if os.path.exists(dest):
        if os.path.realpath(dest) not in _worktrees(root):
            raise Stop(2, f"⛔ {dest} は在るが本陣の作業木ではない。⛔ 消さない——持ち主を確かめてから")
        print(f"✅ 本陣の作業木は既に在る（作り直さない）: {dest}")
    else:
        git("fetch", "-q", REMOTE, BRANCH, cwd=root)
        git("worktree", "add", "-q", "--no-checkout", "--detach", dest, f"{REMOTE}/{BRANCH}", cwd=root)
        if not os.environ.get("HONJIN_WT_FULL"):
            # 🔑 凍結した箱（09アーカイブ/案件/<slug>/）の中身は写さない（本陣の重さの大半がここに溜まる＝席ごとに丸ごと写すと重い）。
            #    墓標の 1 枚（案件/<slug>.md）は残る。
            #    ⚠️ 箱を凍結で 案件/<slug>/ へ動かすときは `git mv --sparse`（外した道へ動かすため）。丸ごと要る席は HONJIN_WT_FULL=1
            git("sparse-checkout", "set", "--no-cone", "/*", f"!/{ARCHIVED_BOXES}/*/", cwd=dest)
        git("checkout", "-q", "--detach", f"{REMOTE}/{BRANCH}", cwd=dest)
        fresh_outer = True
        print(f"✅ 本陣の作業木を切った: {dest}（detached @ {REMOTE}/{BRANCH}）")

    if os.path.exists(inner_dest):
        if os.path.realpath(inner_dest) not in _worktrees(inner_root):
            raise Stop(2, f"⛔ {inner_dest} は在るが中の OS の作業木ではない。⛔ 消さない——持ち主を確かめてから")
        print(f"✅ 中の OS の作業木は既に在る（作り直さない）: {inner_dest}")
    else:
        git("fetch", "-q", REMOTE, BRANCH, cwd=inner_root)
        git("worktree", "add", "-q", "--detach", inner_dest, f"{REMOTE}/{BRANCH}", cwd=inner_root)
        fresh_inner = True
        print(f"✅ 中の OS の作業木を切った: {inner_dest}（detached @ {REMOTE}/{BRANCH}）")

    # 🚪 出し切りの門（中の OS を先に: 本陣の木の status は中の OS を見ない＝別に測る）
    _gate_full(inner_dest, "中の OS", fresh_inner, inner_root)
    _gate_full(dest, "本陣", fresh_outer, root)

    # 🚪 本陣の hook が席の作業木の中で解けるか（scripts -> 中の OS/scripts の別名を通る）
    hp = git("config", "--get", "core.hooksPath", cwd=dest, check=False).stdout.strip()
    if hp and not os.path.exists(os.path.join(dest, hp, "pre-commit")):
        raise Stop(2, f"🚨 本陣の hook（{hp}/pre-commit）が席の作業木で解けない＝門が黙って撃たれない。commit しない")
    print(dest)
    return 0


def _gitdir(top):
    return git("rev-parse", "--absolute-git-dir", cwd=top).stdout.strip()


def _wt_locked_initializing(top):
    lk = os.path.join(_gitdir(top), "locked")
    if not os.path.exists(lk):
        return False
    with open(lk, encoding="utf-8", errors="replace") as f:
        return "initializing" in f.read()


def _status(top, untracked=True):
    """git status --porcelain の (XY, 道) の並び（-z で読む・道の引用なし）"""
    args = ["status", "--porcelain=v1", "-z", "--no-renames"] + ([] if untracked else ["--untracked-files=no"])
    out = git(*args, cwd=top).stdout.split("\0")
    return [(e[:2], e[3:]) for e in out if e]


def _not_out(top, fresh):
    """出し切れていない印を 1 文ずつ返す（空なら出し切れている）。
    fresh（いま切った木）は status 0 行が条件。既に在る木は席の未 commit を止めないよう、手元に無い追跡の紙だけを数える。"""
    why = []
    if os.path.exists(os.path.join(_gitdir(top), "index.lock")):
        why.append("index.lock が残っている（取り出しか書き替えが途中で落ちた）")
    if _wt_locked_initializing(top):
        why.append("作業木が取り出し途中の lock（initializing）のまま")
    st = _status(top, untracked=fresh)
    if fresh:
        if st:
            why.append(f"いま切ったのに git status が {len(st)} 行（0 行のはず）")
    else:
        gone = [p for xy, p in st if "D" in xy]
        if gone:
            why.append(f"手元に無い追跡の紙が {len(gone)} 本（例: {gone[0]}）")
    return why


def _gate_full(top, label, fresh, repo):
    mark = os.path.join(_gitdir(top), OPENED_MARK)
    why = _not_out(top, fresh)
    if not fresh and os.path.exists(mark):
        why = [w for w in why if not w.startswith("手元に無い")]   # 印が在れば席の消しは止めない（lock の 2 つは見る）
        if not why:
            print(f"✅ 出し切りの門: {label} は前に出し切った印が在る（席の未 commit は見ない）")
            return
    if why:
        raise Stop(1, f"🚨 出し切りの門: {label} の作業木（{top}）が出し切れていない＝ここで保存すると削除が origin に載る。commit しない\n"
                      + "\n".join(f"   - {w}" for w in why)
                      + f"\n   ⇒ 中で `python3 scripts/honjin_wt.py close --only-missing` で畳んでから open を撃ち直す"
                        f"（手元に在る物が HEAD と同じ中身のときだけ畳む）")
    with open(mark, "w", encoding="utf-8") as f:
        f.write("出し切った（honjin_wt.py open の門）\n")
    n = git("ls-files", cwd=top).stdout.count("\n")
    print(f"✅ 出し切りの門: {label} は git status {'0 行' if fresh else 'に手元の欠け 0 本'}・追跡 {n} 本（印を置いた）")


def own_pair(cwd):
    """cwd から自席の (本陣の作業木, 中の OS の作業木) を返す。共有の本陣のルートや別リポなら撃たせない。"""
    root = honjin_root()
    inner_root = os.path.join(root, _inner(root))
    top = os.path.realpath(git("rev-parse", "--show-toplevel", cwd=cwd).stdout.strip())
    common = _common(cwd)
    if common == _common(inner_root):                      # 中の OS の作業木の中から撃った
        inner_top, top = top, os.path.dirname(top)
    elif common == _common(root):
        inner_top = os.path.join(top, INNER)
    else:
        raise Stop(2, f"⛔ ここ（{cwd}）は本陣の作業木ではない（別リポ）")
    if top == root or inner_top == os.path.realpath(inner_root):
        raise Stop(2, f"⛔ ここは本陣のルート（全席の作業場所）。撃たない。先に `honjin_wt.py open <自分の short_id>` で自席の作業木を切り、そこで撃つ")
    if not re.fullmatch(r".+-wt-[0-9a-f]{8}", os.path.basename(top)):
        raise Stop(2, f"⛔ {top} は席の作業木の名前（<本陣>-wt-<席ID>）ではない")
    if not os.path.isdir(inner_top) or os.path.realpath(inner_top) not in _worktrees(inner_root):
        raise Stop(2, f"🚨 {inner_top} に中の OS の作業木が無い。`open` を撃ち直す（無いままでは本陣の hook が解けない）")
    return top, inner_top


def replay(top, onto):
    """自席の未 push commit を onto の上へ作業木に触れずに積み直し、新しい先頭を返す。競合なら Stop(1)。"""
    commits = git("rev-list", "--reverse", "HEAD", "--not", onto, cwd=top).stdout.split()
    head = git("rev-parse", onto, cwd=top).stdout.strip()
    for c in commits:
        parent = git("rev-parse", f"{c}^", cwd=top).stdout.strip()
        # 3 点（base=parent・ours=head・theirs=c）の merge を、git 2.38 から在る形だけで撃つ。
        # `--merge-base=` は git 2.40 から＝macOS に元から在る Apple git 2.39 で落ちるので使わない。
        # 代わりに head の木を parent の子として付け替えた仮の commit を作る（作業木に触れない・参照も作らない）＝
        # 仮の commit と c の共通の祖先は parent 1 つになり、merge-tree が parent を base に選ぶ。
        ours = subprocess.run(["git", "commit-tree", f"{head}^{{tree}}", "-p", parent, "-m", "replay の仮の commit"],
                              cwd=top, capture_output=True, text=True,
                              env={**os.environ, "GIT_AUTHOR_NAME": "replay", "GIT_AUTHOR_EMAIL": "replay@localhost",
                                   "GIT_COMMITTER_NAME": "replay", "GIT_COMMITTER_EMAIL": "replay@localhost"})
        if ours.returncode != 0:
            raise Stop(2, f"❌ 仮の commit が作れない: {ours.stderr.strip()}")
        mt = git("merge-tree", "--write-tree", "--name-only", ours.stdout.strip(), c, cwd=top, check=False)
        if mt.returncode == 1:
            files = mt.stdout.split("\n\n", 1)[0].splitlines()[1:]
            raise Stop(1, f"⚠️ 競合: 自席の commit {c[:8]} が上流と同じ所を変えている（{', '.join(files) or '不明'}）。"
                          f"何も動かしていない。上流を読んでから直して撃ち直す")
        if mt.returncode != 0:
            raise Stop(2, f"❌ merge-tree が失敗: {mt.stderr.strip()}")
        tree = mt.stdout.splitlines()[0]
        meta = git("log", "-1", "--format=%an%x00%ae%x00%aI%x00%B", c, cwd=top).stdout
        an, ae, ad, msg = meta.split("\0", 3)
        p = subprocess.run(["git", "commit-tree", tree, "-p", head], cwd=top, input=msg, capture_output=True, text=True,
                           env={**os.environ, "GIT_AUTHOR_NAME": an, "GIT_AUTHOR_EMAIL": ae, "GIT_AUTHOR_DATE": ad})
        if p.returncode != 0:
            raise Stop(2, f"❌ commit-tree が失敗: {p.stderr.strip()}")
        head = p.stdout.strip()
    return head


def move_to(top, new):
    p = git("checkout", "-q", "--detach", new, cwd=top, check=False)
    if p.returncode != 0:
        raise Stop(1, f"⚠️ 競合: 自席の未 commit が上流の変更と同じファイルに在る。何も動かしていない。\n{p.stderr.strip()}")


def _sync_one(top):
    git("fetch", "-q", REMOTE, BRANCH, cwd=top)
    new = replay(top, f"{REMOTE}/{BRANCH}")
    move_to(top, new)
    return new


def cmd_sync(cwd):
    top, inner_top = own_pair(cwd)
    a, b = _sync_one(top), _sync_one(inner_top)
    print(f"✅ 追随した: 本陣={a[:8]} 中の OS={b[:8]}（stash 不使用・自席の未 commit はそのまま）")
    return 0


def push_head(top, label):
    for i in range(1, PUSH_TRIES + 1):
        git("fetch", "-q", REMOTE, BRANCH, cwd=top)
        new = replay(top, f"{REMOTE}/{BRANCH}")
        p = git("push", "-q", REMOTE, f"{new}:refs/heads/{BRANCH}", cwd=top, check=False)
        if p.returncode == 0:
            print(f"✅ {label} を push した: {REMOTE}/{BRANCH}={new[:8]}（{i} 回目）")
            try:
                move_to(top, new)
            except Stop as e:
                raise Stop(1, f"⚠️ push は済んだが作業木は追随していない（自席の未 commit が上流と重なる）。{e}")
            return 0
        print(f"… {label} の push 拒否（他席が先に push した）→ 取り直して積み直す（{i}/{PUSH_TRIES}）", file=sys.stderr)
    raise Stop(2, f"❌ {label}: {PUSH_TRIES} 回続けて push が拒否された。commit は自席の HEAD に在る（消えていない）")


def _in_archived(p):
    p = os.path.normpath(p)
    return p == ARCHIVED_BOXES or p.startswith(ARCHIVED_BOXES + os.sep)


def _sparse_staged(top, paths):
    """道の下で、sparse の外（skip-worktree）の印が付いたまま HEAD と違う物を index に積んでいる道。
    `git commit -- <道>` は手元の実物から commit を作り直すので、印の付いた物を見ずに飛ばす（漏れる）。"""
    skip = {l[2:] for l in git("--literal-pathspecs", "ls-files", "-t", "-z", "--", *paths, cwd=top).stdout.split("\0") if l.startswith("S ")}
    staged = git("--literal-pathspecs", "diff", "--cached", "--name-only", "--no-renames", "-z", "--", *paths, cwd=top).stdout.split("\0")
    return skip.intersection(staged)


def _commit_from_index(top, msg, paths, label):
    # 🔑 rebase・sync の checkout は sparse を当て直し、`git mv --sparse` で 案件/ へ動かした物を手元から消して
    #    skip-worktree の印を付ける。`git commit -- <道>` はその物を飛ばし、旧い道の削除だけが commit される
    #    （手本の棚で実際に数百本が漏れた）。
    #    ⇒ その時だけ、一時の index（HEAD ＋ 自席の index の <道> の下）を作って commit する。<道> の外は入らない（-- <道> と同じ）。
    tmp = os.path.join(git("rev-parse", "--absolute-git-dir", cwd=top).stdout.strip(), "honjin_wt-index")
    env = {"GIT_INDEX_FILE": tmp}
    try:
        git("read-tree", "HEAD", cwd=top, env=env)
        git("--literal-pathspecs", "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--sparse", "--", *paths, cwd=top, env=env)
        entries = git("--literal-pathspecs", "ls-files", "-s", "-z", "--", *paths, cwd=top).stdout
        if entries:
            p = subprocess.run(["git", "update-index", "-z", "--index-info"], cwd=top, input=entries,
                               capture_output=True, text=True, env={**os.environ, **env})
            if p.returncode != 0:
                raise Stop(2, f"❌ {label}: 一時の index に積めない: {p.stderr.strip()}")
        p = subprocess.run(["git", "commit", "-q", "-m", msg], cwd=top, capture_output=True, text=True,
                           env={**os.environ, **env})
        sys.stdout.write(p.stdout); sys.stderr.write(p.stderr)
        if p.returncode != 0:
            raise Stop(2, f"❌ {label}: commit が失敗（hook が止めた可能性・上の出力を読む）rc={p.returncode}。{_unstage(top, paths)}")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    if git("--literal-pathspecs", "diff", "--cached", "--quiet", "HEAD", "--", *paths, cwd=top, check=False).returncode != 0:
        raise Stop(2, f"🚨 {label}: commit の後も <道> の下に index と HEAD の差が残る（漏れ）。push しない")
    return True


def _commit(top, msg, paths, label):
    # 🔑 git mv（フォルダを動かす）を新旧の両方の道で渡せる:
    #    在る道は add、消えた道は index から外すだけ（git mv 済みなら何もしない）。⛔ -A は撃たない（道を 1 本ずつ書く・まとめて載せない）
    # 🔑 凍結の箱（09アーカイブ/案件/<slug>/）は open で外した道＝ `git mv --sparse` で動かした先は add も rm も
    #    `--sparse` が無いと「sparse-checkout の外」で落ちる（手本の棚の陰性対照で確かめた）。
    #    ⇒ 案件/ の下の道にだけ `--sparse` を渡す（他の道は今までどおり＝外した道へ黙って書かない）
    here = [p for p in paths if os.path.lexists(os.path.join(top, p))]
    # 手元に展開していない index の項目は削除しない。フォルダ内も個別に判定する。
    absent = [p for p in paths if p not in here]
    gone = []
    if absent:
        entries = git("--literal-pathspecs", "ls-files", "-t", "-z", "--", *absent, cwd=top)
        gone = [line[2:] for line in entries.stdout.split("\0") if line and not line.startswith("S ")]
    for sparse in (False, True):
        flag = ["--sparse"] if sparse else []
        add = [p for p in here if _in_archived(p) == sparse]
        rm = [p for p in gone if _in_archived(p) == sparse]
        if add:
            git("--literal-pathspecs", "add", *flag, "--", *add, cwd=top)
        if rm:
            git("--literal-pathspecs", "rm", "-r", "-q", "--cached", "--ignore-unmatch", *flag, "--", *rm, cwd=top)
    if git("--literal-pathspecs", "diff", "--cached", "--quiet", "--", *paths, cwd=top, check=False).returncode == 0:
        print(f"— {label}: 差分なし（commit しない）")
        return False
    if _sparse_staged(top, paths):
        return _commit_from_index(top, msg, paths, label)
    p = subprocess.run(["git", "--literal-pathspecs", "commit", "-q", "-m", msg, "--", *paths], cwd=top, capture_output=True, text=True)
    sys.stdout.write(p.stdout); sys.stderr.write(p.stderr)
    if p.returncode != 0:
        raise Stop(2, f"❌ {label}: commit が失敗（hook が止めた可能性・上の出力を読む）rc={p.returncode}。{_unstage(top, paths)}")
    return True


def _unstage(top, paths):
    """commit が止まったとき、この道具が <道> の下で index に積んだ物を HEAD の形へ戻す（手元のファイルはそのまま）。
    🔑 戻さないと、止まった後に席が撃つ別の commit（`git commit` の素撃ち・他の道具）が、積んだままの物を黙って拾う。
    → 戻せた／戻せなかった（戻し方）を 1 文で返す（Stop の言い方に足す）"""
    p = git("--literal-pathspecs", "reset", "-q", "HEAD", "--", *paths, cwd=top, check=False)
    if p.returncode == 0:
        return "index は撃つ前の形に戻した（手元のファイルは変えていない）"
    return (f"⚠️ index に積んだ物が残っている（戻せなかった: {p.stderr.strip()}）。"
            f"戻すには git -C {top} reset -q HEAD -- <道>")


def _ahead(top):
    """自席の HEAD に在って origin/main に無い commit の本数（取り直した origin/main と比べる）"""
    git("fetch", "-q", REMOTE, BRANCH, cwd=top)
    return int(git("rev-list", "--count", "HEAD", "--not", f"{REMOTE}/{BRANCH}", cwd=top).stdout.strip() or 0)


def _save(top, msg, paths, label):
    """<道> を commit して送る。差分が無くても、自席の HEAD に送っていない commit が在れば送る。
    🔑 前の push が途中で止まった（積み直しの上限・網）と commit は HEAD に残る。同じ道で撃ち直すと「差分なし」になり、
       旧は送らずに rc=0 で黙った＝保存したつもりで別の機体へ届かない。⛔ 送っていない commit が 0 本なら今どおり何もしない"""
    if _commit(top, msg, paths, label):
        return push_head(top, label)
    n = _ahead(top)
    if n == 0:
        return 0
    print(f"… {label}: 差分は無いが、{REMOTE}/{BRANCH} に無い commit が自席の HEAD に {n} 本在る → 送る")
    return push_head(top, label)


def _known_path(top, path):
    if os.path.lexists(os.path.join(top, path)):
        return True
    # --with-tree は index から既に消えた HEAD の道も含む。git の失敗は Stop のまま返す。
    if git("--literal-pathspecs", "ls-files", "-z", "--with-tree=HEAD", "--", path, cwd=top).stdout:
        return True
    # 削除の commit の後で送信が止まった場合も、同じ道で再送できる。
    return bool(git("--literal-pathspecs", "log", "-1", "--format=%H",
                    f"refs/remotes/{REMOTE}/{BRANCH}..HEAD", "--", path, cwd=top).stdout)


def cmd_push(msg, paths, cwd):
    if not msg or not paths:
        raise Stop(2, "❌ push には -m <msg> と -- <path>... が要る（⛔ 全部は commit しない）")
    top, inner_top = own_pair(cwd)
    outer, inner = [], []
    missing = []
    for p in paths:
        ap = os.path.normpath(p if os.path.isabs(p) else os.path.join(cwd, p))
        rel = os.path.relpath(ap, top)
        if rel.startswith(".."):
            raise Stop(2, f"⛔ {p} は自席の作業木の外")
        if rel == INNER or rel.startswith(INNER + os.sep):
            repo, group, path = inner_top, inner, os.path.relpath(ap, inner_top)
        else:
            repo, group, path = top, outer, rel
        if not _known_path(repo, path):
            hint = ""
            if repo == inner_top and path.startswith(INNER + os.sep):
                short = os.path.relpath(path, INNER)
                if _known_path(repo, short):
                    hint = f"（中の OS からなら {short}）"
            missing.append(p + hint)
        group.append(path)
    if missing:
        raise Stop(2, "❌ 見つからない道: " + "、".join(missing) +
                   "\n今いる作業木の根からの道を確かめて、指定し直してください。")
    # 中の OS を先に: 本陣の commit が中の OS の道具（hook）を新しい形で撃てるように
    if inner:
        _save(inner_top, msg, inner, "中の OS")
    if outer:
        _save(top, msg, outer, "本陣")
    return 0


def _assert_clean_pushed(top, label):
    dirty = git("status", "--porcelain", cwd=top).stdout.strip()
    if dirty:
        raise Stop(1, f"⛔ 畳まない: {label} に未 commit が在る\n{dirty}")
    git("fetch", "-q", REMOTE, BRANCH, cwd=top)
    if git("merge-base", "--is-ancestor", "HEAD", f"{REMOTE}/{BRANCH}", cwd=top, check=False).returncode != 0:
        ahead = git("rev-list", "--count", f"{REMOTE}/{BRANCH}..HEAD", cwd=top).stdout.strip()
        raise Stop(1, f"⛔ 畳まない: {label} に {REMOTE}/{BRANCH} に無い commit が {ahead} 本在る → 先に `push` する")


def _head_tree(top):
    tree = {}
    for e in git("ls-tree", "-r", "-z", "HEAD", cwd=top).stdout.split("\0"):
        if e:
            meta, path = e.split("\t", 1)
            mode, _, sha = meta.split(" ")
            tree[path] = (mode, sha)
    return tree


def _only_missing(top, label, skip=None):
    """手元に在る物が全部 HEAD と同じ中身か（＝畳んでも何も失わないか）を数える。違えば Stop(1)。
    → (HEAD の追跡の本数, 手元に在る本数, 手元に無い本数)"""
    why = []
    git("fetch", "-q", REMOTE, BRANCH, cwd=top)
    if git("merge-base", "--is-ancestor", "HEAD", f"{REMOTE}/{BRANCH}", cwd=top, check=False).returncode != 0:
        why.append(f"HEAD に {REMOTE}/{BRANCH} に無い commit が在る（先に push）")
    staged = [l for l in git("diff", "--cached", "--name-status", "--no-renames", "-z", "HEAD", cwd=top).stdout.split("\0") if l]
    kinds = staged[0::2]
    if any(k != "D" for k in kinds):
        why.append(f"index に削除でない差が {sum(k != 'D' for k in kinds)} 本在る（積んだ変更）")
    tree = _head_tree(top)
    on_disk, extra = [], []
    for d, dirs, files in os.walk(top):
        rel_d = os.path.relpath(d, top)
        dirs[:] = [x for x in dirs if x != ".git" and x not in REGEN
                   and not (rel_d == "." and skip and x == skip)]
        names = files + [x for x in dirs if os.path.islink(os.path.join(d, x))]
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x))]
        for f in names:
            if f in REGEN or f == ".git":
                continue
            rel = os.path.normpath(os.path.join(rel_d, f))
            (on_disk if rel in tree else extra).append(rel)
    if extra:
        why.append(f"HEAD に無い紙が手元に {len(extra)} 本（例: {extra[0]}）")
    files = [p for p in on_disk if tree[p][0] != "120000" and not os.path.islink(os.path.join(top, p))]
    links = [p for p in on_disk if p not in files]
    differ = []
    if files:
        sha = subprocess.run(["git", "hash-object", "--stdin-paths"], cwd=top, input="\n".join(files) + "\n",
                             capture_output=True, text=True)
        if sha.returncode != 0:
            raise Stop(2, f"❌ {label}: hash-object が失敗: {sha.stderr.strip()}")
        differ += [p for p, h in zip(files, sha.stdout.split()) if h != tree[p][1]]
    for p in links:
        blob = git("cat-file", "-p", tree[p][1], cwd=top).stdout if tree[p][0] == "120000" else None
        if not os.path.islink(os.path.join(top, p)) or os.readlink(os.path.join(top, p)) != blob:
            differ.append(p)
    if differ:
        why.append(f"HEAD と中身が違う紙が {len(differ)} 本（例: {differ[0]}）")
    if why:
        raise Stop(1, f"⛔ 畳まない（--only-missing）: {label} の作業木に本物の未保存が在る。何も消していない\n"
                      + "\n".join(f"   - {w}" for w in why))
    total = len(tree)
    print(f"🔢 {label}: HEAD の追跡 {total} 本＝手元に在る {len(on_disk)} 本（全部 HEAD と同じ中身）＋手元に無い {total - len(on_disk)} 本"
          f"（HEAD は {REMOTE}/{BRANCH} の祖先＝消える物は 0）")
    return total, len(on_disk), total - len(on_disk)


TMP_DIRS = ("一時ファイル", "11一時ファイル")   # 途中物の置き場（メモリシステム「一時ファイル の規則」）


def _tmp_left(top, skip=None):
    """作業木の 一時ファイル の置き場で HEAD と同一と確認できない紙（.DS_Store・__pycache__ は数えない）。
    🩸 会員の報告（箱 n=7000）: 置き場は .gitignore で外れる＝status にも push の確かめにも出ず、`git worktree remove` が中身ごと消す（5 回）"""
    left = []

    def unreadable(error):
        raise Stop(2, f"⛔ 一時ファイルの有無を確認できないため畳まない: {error}")

    for d, dirs, files in os.walk(top, onerror=unreadable):
        rel_d = os.path.relpath(d, top)
        in_tmp = any(p in TMP_DIRS for p in rel_d.split(os.sep))
        for name in dirs[:]:
            path = os.path.join(d, name)
            if name == ".git" or (rel_d == "." and name == skip):
                dirs.remove(name)
            elif os.path.islink(path):
                dirs.remove(name)
                if in_tmp or name in TMP_DIRS:
                    left.append(path)
        if in_tmp:
            left += [os.path.join(d, f) for f in files if f not in ("__pycache__", ".DS_Store")]
    if not left:
        return []
    tree = _head_tree(top)
    unsaved = []
    for path in sorted(left):
        rel = os.path.relpath(path, top)
        mode, blob = tree.get(rel, (None, None))
        if (mode in ("100644", "100755") and not os.path.islink(path)
                and os.path.isfile(path)):
            # index や clean フィルターを介さず、手元の中身そのものを比べる。
            result = git("hash-object", "--no-filters", "--", rel, cwd=top, check=False)
            if result.returncode == 0 and result.stdout.strip() == blob:
                continue
        unsaved.append(path)
    return unsaved


def _assert_no_tmp(top, inner_top, inner):
    left = _tmp_left(inner_top) + _tmp_left(top, skip=inner)
    if left:
        shown = "\n".join(f"   - {os.path.relpath(f, top)}" for f in left[:20])
        more = f"\n   （ほか {len(left) - 20} 本）" if len(left) > 20 else ""
        raise Stop(2, f"⛔ 畳まない: 作業木の 一時ファイル にHEAD と同じ中身と確認できない紙が {len(left)} 本残る。何も消していない。\n"
                      f"   要る物は 一時ファイル の外（一次資料/ など）へ移して保存し、要らない物は 1 本ずつ消してから撃ち直す\n{shown}{more}")


def _drop_marks(*tops):
    """畳む直前に「出し切った」印を外す（畳む途中で落ちた木を次の open が拾えるように）"""
    for t in tops:
        m = os.path.join(_gitdir(t), OPENED_MARK)
        if os.path.exists(m):
            os.remove(m)


def cmd_close(cwd, only_missing=False):
    top, inner_top = own_pair(cwd)
    root = honjin_root()
    _assert_no_tmp(top, inner_top, INNER)          # 一時ファイルの門（素の close も --only-missing も）
    if only_missing:
        _only_missing(inner_top, "中の OS")
        _only_missing(top, "本陣", skip=INNER)
        _drop_marks(inner_top, top)
        # 🔑 -f を 2 つ: 未保存の見え（手元に無い追跡の紙）と、取り出し途中の lock（initializing）を越えて畳む。上で中身は突き合わせ済み
        git("worktree", "remove", "-f", "-f", inner_top, cwd=os.path.join(root, INNER))
        git("worktree", "remove", "-f", "-f", top, cwd=root)
        print(f"✅ 畳んだ（--only-missing）: {top}（と中の {INNER}）")
        return 0
    for t, label in ((inner_top, "中の OS"), (top, "本陣")):
        # 🔑 「出し切れていない」の判定は open の門と同じ _not_out の 1 か所だけ（close で別の式を持たない）
        if any(w.startswith("手元に無い") for w in _not_out(t, fresh=False)):
            print(f"💡 {label} に手元に無い追跡の紙が在る＝open が出し切れなかった木（畳む途中で落ちた木）なら "
                  f"`close --only-missing`（中身を HEAD と突き合わせてから畳む・本物の変更が在れば畳まない）", file=sys.stderr)
    _assert_clean_pushed(inner_top, "中の OS")
    _assert_clean_pushed(top, "本陣")       # 本陣の status は .gitignore で 中の OS/ を見ない＝別に測る
    _drop_marks(inner_top, top)
    git("worktree", "remove", inner_top, cwd=os.path.join(root, INNER))
    git("worktree", "remove", top, cwd=root)
    print(f"✅ 畳んだ: {top}（と中の {INNER}）")
    return 0


def need_git():
    """git の版を測り、GIT_MIN に足りなければ止まる（足りないまま撃つと sync・push の途中で merge-tree が意味の分からない言い方で落ちる）。
    ⚠️ 測るのはこの道具が呼ぶ git（PATH の先頭）。新しい git を入れても、素の窓（何も足さない shell）で古い git が先に見えることがある。"""
    p = subprocess.run(["git", "--version"], capture_output=True, text=True)
    m = re.search(r"(\d+)\.(\d+)(?:\.\d+)?", p.stdout or "")
    if p.returncode != 0 or not m:
        raise Stop(2, f"⛔ git の版が測れない（git --version: {(p.stdout or p.stderr).strip() or '出力なし'}）。git 2.38 以上が要る")
    have = (int(m.group(1)), int(m.group(2)))
    if have < GIT_MIN:
        raise Stop(2, f"⛔ git 2.38 以上が要る（いま呼ばれる git は {m.group(0)}・{p.stdout.strip()}）。"
                      f"この道具は git merge-tree --write-tree を使う。新しい git を入れたら、素の窓（env -i HOME=$HOME zsh -lc 'git --version'）でも新しい版が見えるか確かめてから撃ち直す")


def main(argv, cwd=None):
    cwd = cwd or os.getcwd()
    try:
        need_git()
        if len(argv) == 2 and argv[0] == "open":
            return cmd_open(argv[1])
        if argv == ["sync"]:
            return cmd_sync(cwd)
        if argv == ["close"]:
            return cmd_close(cwd)
        if argv == ["close", "--only-missing"]:
            return cmd_close(cwd, only_missing=True)
        if argv[:1] == ["push"] and "--" in argv:
            k = argv.index("--")
            opts, paths = argv[1:k], argv[k + 1:]
            msg = opts[1] if len(opts) == 2 and opts[0] == "-m" else None
            return cmd_push(msg, paths, cwd)
        print(next(b for b in __doc__.split("\n\n") if b.startswith("usage:")), file=sys.stderr)
        return 2
    except Stop as e:
        print(str(e), file=sys.stderr)
        return e.rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
