#!/usr/bin/env python3
"""箱と起票の紙の読み書きの部品（箱 n=7261）。正本は社の表。道具は全部ここを通る（正本は 1 つ）。

🔑 切り替えの印＝{@link MARK}（JSON `{"tenant_id": …, "shelf": …, "requester_seat_key": …（任意）}`）。
   印が無い置き場では {@link enabled} が偽＝呼び手は今どおり紙を読み書きする。印が在れば表だけを使い、⛔ 紙へ落ちない。
   印を見る木は、取得済みの本線（<remote>/main）が在ればそこ・無ければ作業ツリー（古い作業木が紙へ書き戻さないため）。
🔑 読む: {@link view}(root)＝表の中身を今と同じ置き方（02案件/<slug>/{status,requirements}.md・01起票依頼/・04アーカイブ/）で
   リポの外の控えに写した道。読む道具は root をこれに替えるだけで、分類や判定の式は 1 つも写さない。
   引くのは版の軽い一覧と、版の変わった箱の本文だけ。社へ届かない周は最後の控えを返し「何時の控えか」を 1 行言う。
🔑 書く: 読んだ版が今の版でなければ {@link Conflict}（黙って上書きしない）。社へ届かなければ {@link Offline}＝書けていない。
🔑 別の棚・別の機体で使う: 入口（enabled・open_store・view・times・stamp・file_ticket・main）に
   places＝{@link Places}・call＝口の層 `call(道具の名, 引数の dict) -> (HTTP の状態, 返りの文, 誤りか)`・cache＝控えの置き場 を渡す。
   どれも省けば、開発の棚・隣の _mcp.py・{@link cache_home}。
⛔ 会社の id・札の名・道をここに書かない（公開の器で配る物）。

撃ち方（席が箱の本文を直す手はこの 1 つ）:
  python3 scripts/box_store.py out <slug か n>            1 箱を手元に出す → 置いた dir を 1 行
  （status.md・requirements.md を直す）
  python3 scripts/box_store.py back <dir> [--by <席>]     読んだ版で書き戻す（版が違えば断り、何が変わったかを出す）
  python3 scripts/box_store.py view [--closed]            読むだけの写しの置き場を 1 行（シェルの道具はここを読む・印が無ければリポの根）
  python3 scripts/box_store.py show <slug か n>           今の版と文を印字
終了コード: 0＝済み／1＝断られた（門・版）／2＝撃ち方の誤り／4＝社へ届かない（書く手は書けていない）
"""
import argparse
import contextlib
import datetime as _dt
import difflib
import hashlib
import json
import os
import re as _re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

HERE = os.path.dirname(os.path.abspath(__file__))


class Places(NamedTuple):
    """棚の置き場の名（棚の根から・`/` 区切り）。別の名の棚は、これを作って入口の places= に渡す。"""
    cases: str      # 開いた箱 <cases>/<slug>/status.md（requirements.md は在る箱だけ）
    tickets: str    # 紙 <tickets>/<slug>.md
    graves: str     # 閉じた箱 <graves>/<slug>/。その 1 段目がアーカイブの根
    mark: str       # 切り替えの印
    in_text: tuple = ()   # 列へ出さず、本文の行に値ごと残す欄（{@link COLUMN_KEYS} の一部。社の表がその欄を持たない棚）
    guarded: tuple = ()   # その箱の席は書き替えられない欄（書く人が別に決まっている物。ほかの席・無人の便は対象外）

    @property
    def archive(self):
        return self.graves.split("/")[0]


DEV = Places("02案件", "01起票依頼", "04アーカイブ/案件", "02案件/.正本は社の表", guarded=(
    "title", "n", "state", "配車", "owner", "scope", "constraints", "escalate", "absorb", "稟議区分", "領域", "返事の先", "返事の案"))
CASES, TICKETS, GRAVES, MARK = DEV[:4]
OPEN_STATES, CLOSED_STATES = ("起案", "実行中"), ("完了", "吸収済")
MARK_TTL = 20      # 秒。長く動く道具（艦隊オフィス）が切り替えと戻しに気づくまで
FRESH = 5          # 秒。この間に取った控えは引き直さない（1 本の道具が同じ棚を何度も読むため）
FRESH_CLOSED = 60  # 秒。閉じた箱の一覧（数千行）を引き直す間
BATCH = 50         # 本文を 1 回で引く箱の数（口の上限）


class StoreError(Exception):
    """部品の誤りの親。rc＝道具の終了コード。"""
    rc = 1


class Refused(StoreError):
    """社の門か部品が断った（理由は文）。"""


class Conflict(StoreError):
    """読んだ版が今の版でない＝先に別の席が書いた。current＝今の版・by＝先に書いた席と時刻（社の返り）。"""

    def __init__(self, message, current=None, by=None):
        super().__init__(message)
        self.current, self.by = current, by or {}


class Offline(StoreError):
    """社へ届かない。書く手なら書けていない（時間切れだけは書けたか分からない＝文に書く）。"""
    rc = 4


# ── status.md の文 ⇔ 表の列（箱 n=7261）。値を持つのは列だけ・now_text ではその行の値を空にする ──

COLUMN_KEYS = ("title", "n", "state", "手番", "返事の場所", "next", "配車", "updated")
JST = _dt.timezone(_dt.timedelta(hours=9))
_HEAD = _re.compile(r"\A---\n(.*?)\n---(?=\n|\Z)", _re.S)
_HAISHA = _re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d) ([0-9a-f]{8})")


def _instant(value):
    """表の時刻（ISO・Z か +09:00）→ JST の datetime。"""
    return _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(JST)


def split_status(text, shelf="dev", in_text=()):
    """status.md の全文 → (列の dict, 値を抜いた now_text)。読めない形は ValueError（⛔ 黙って落とさない）。
    コロンの後の元の空白は now_text に残す（join_status は値だけを差し込む＝往復で 1 バイトも変えない）。"""
    m = _HEAD.match(text)
    if not m:
        raise ValueError("frontmatter（--- で囲んだ頭）が読めない")
    raw, lines = {}, m[1].split("\n")
    for i, line in enumerate(lines):
        key, sep, value = line.partition(":")
        if sep and key in COLUMN_KEYS and key not in in_text:
            if key in raw:
                raise ValueError(f"frontmatter の {key}: が 2 行在る")
            raw[key] = value.strip()
            if raw[key]:
                lines[i] = key + ":" + value[:len(value) - len(value.lstrip())]
    col = dict.fromkeys(("n", "teban_who", "teban_ref", "teban_what", "teban_kenshou", "reply_place", "next",
                         "dispatched_at", "seat_id", "updated_at"))
    col.update(title=raw.get("title") or None, state=raw.get("state") or None,
               reply_place=raw.get("返事の場所") or None, next=raw.get("next") or None)
    if raw.get("n"):
        if not _re.fullmatch(r"[1-9]\d*", raw["n"]):
            raise ValueError(f"n: が番号でない: {raw['n'][:40]}")
        col["n"] = int(raw["n"])
    if raw.get("手番"):
        who, what, proof = (raw["手番"].split("｜", 2) + [None, None])[:3]
        col.update(teban_who=who, teban_what=what, teban_kenshou=proof)
        if who == "他の箱":   # 指す箱は文の n= から引くだけ（文は what がそのまま持つ）
            r = _re.search(r"n=(\d+)", what or "")
            col["teban_ref"] = f"{shelf}:{r[1]}" if r else None
    if raw.get("配車"):
        h = _HAISHA.fullmatch(raw["配車"])
        if not h:
            raise ValueError(f"配車: が『時刻 席』の形でない: {raw['配車'][:40]}")
        col.update(dispatched_at=h[1] + "+09:00", seat_id=h[2])
    if raw.get("updated"):
        col["updated_at"] = _dt.date.fromisoformat(raw["updated"]).isoformat() + "T00:00:00+09:00"
    return col, "---\n" + "\n".join(lines) + text[m.end(1):]


def join_status(col, now_text, in_text=()):
    """列の dict ＋ now_text → status.md の全文（split_status の逆）。行が無い欄に値が在れば頭の末尾に足す。"""
    m = _HEAD.match(now_text)
    if not m:
        raise ValueError("now_text の frontmatter が読めない")
    teban = "｜".join(col[k] for k in ("teban_who", "teban_what", "teban_kenshou") if col.get(k) is not None)
    haisha = (_instant(col["dispatched_at"]).strftime("%Y-%m-%dT%H:%M:%S") + " " + col["seat_id"]
              if col.get("dispatched_at") and col.get("seat_id") else "")
    value = {"title": col.get("title"), "n": col.get("n"), "state": col.get("state"), "手番": teban,
             "返事の場所": col.get("reply_place"), "next": col.get("next"), "配車": haisha,
             "updated": _instant(col["updated_at"]).date().isoformat() if col.get("updated_at") else None}
    value = {k: "" if v is None else str(v) for k, v in value.items() if k not in in_text}
    seen, lines = set(), m[1].split("\n")
    for i, line in enumerate(lines):
        key, sep, rest = line.partition(":")
        if sep and key in value:
            if rest.strip():
                raise ValueError(f"now_text の {key}: に値が在る（値を持つのは列だけ）")
            seen.add(key)
            if value[key]:
                lines[i] = key + ":" + rest + value[key]
    lines += [f"{k}: {v}" for k, v in value.items() if v and k not in seen and k != "updated"]
    return "---\n" + "\n".join(lines) + now_text[m.end(1):]


# ── 印 ──
def _run_git(root, *args):
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None, b""
    return r.returncode, r.stdout


def _mark_text(root, places):
    """印の中身（無ければ None）。本線の木が読めるならそこ・読めなければ作業ツリー。"""
    rc, out = _run_git(root, "config", "--get", "branch.main.remote")
    ref = "refs/remotes/%s/main" % ((out.decode("utf-8", "replace").strip() if rc == 0 else "") or "origin")
    rc, _ = _run_git(root, "rev-parse", "--verify", "-q", ref + "^{commit}")
    if rc == 0:
        rc, out = _run_git(root, "ls-tree", "-z", "--full-tree", "--name-only", "%s:./%s" % (ref, os.path.dirname(places.mark)))
        if rc == 0:
            if os.path.basename(places.mark).encode() not in out.split(b"\0"):
                return None
            rc, out = _run_git(root, "cat-file", "blob", "%s:./%s" % (ref, places.mark))
            if rc != 0:
                raise Refused("切り替えの印は在るのに中身を読めない（%s）" % places.mark)
            return out.decode("utf-8")
    elif _run_git(root, "rev-parse", "--is-bare-repository") == (0, b"true\n"):   # 読むだけの mirror（巡回の check）
        rc, out = _run_git(root, "ls-tree", "-z", "--name-only", "main", os.path.dirname(places.mark) + "/")
        if rc == 0 and places.mark.encode() in out.split(b"\0"):
            return _run_git(root, "cat-file", "blob", "main:" + places.mark)[1].decode("utf-8")
        return None
    try:
        with open(os.path.join(str(root), *places.mark.split("/")), encoding="utf-8") as f:
            return f.read()
    except (FileNotFoundError, NotADirectoryError):
        return None


_MARKS = {}


def read_mark(root, fresh=False, places=DEV):
    """印の中身の dict か None（印なし＝紙が正本）。⛔ 壊れた印を「印なし」と読まない＝Refused。"""
    key = os.path.realpath(str(root))
    hit = _MARKS.get((key, places.mark))
    if hit and not fresh and time.monotonic() - hit[0] < MARK_TTL:
        return hit[1]
    text = _mark_text(key, places)
    mark = None
    if text is not None:
        try:
            mark = json.loads(text)
            ok = isinstance(mark, dict) and all(isinstance(mark.get(k), str) and mark[k] for k in ("tenant_id", "shelf"))
        except ValueError:
            ok = False
        if not ok:
            raise Refused("切り替えの印 %s が読めない（JSON の tenant_id と shelf が要る）" % places.mark)
    _MARKS[key, places.mark] = (time.monotonic(), mark)
    return mark


def enabled(root, places=DEV):
    """この置き場の正本が社の表か。"""
    return read_mark(root, places=places) is not None


def cache_home():
    return os.environ.get("BOX_STORE_CACHE") or os.path.join(os.path.expanduser("~"), ".cache", "box-store")


def open_store(root, call=None, cache=None, places=DEV):
    """印の会社と棚の Store。印が無ければ Refused（⛔ 印なしで表へ書かない）。"""
    mark = read_mark(root, places=places)
    if mark is None:
        raise Refused("この置き場の正本は紙（%s が無い）" % places.mark)
    return Store(mark["tenant_id"], mark["shelf"], call=call, cache=cache, requester_key=mark.get("requester_seat_key"), places=places)


def view(root, closed=False, call=None, cache=None, places=DEV):
    """読む道具が root の代わりに使う道。印なしなら root のまま。closed＝閉じた箱まで要るか。"""
    return open_store(root, call, cache, places).view(closed=closed) if enabled(root, places) else root


def auto_seat(name):
    """無人の便が名乗る席の id（便の名から決まる 16 進 8 桁・同じ便は毎回同じ）。"""
    return hashlib.sha1(("auto:" + name).encode("utf-8")).hexdigest()[:8]


def stamp(root, call=None, cache=None, places=DEV):
    """開いた箱と紙の版の指紋。変わっていれば読み直す（艦隊オフィスの速い周）。"""
    rows = open_store(root, call, cache, places).sync()[0]["rows"].values()
    return hashlib.sha256(repr(sorted((r["id"], r["version"]) for r in rows if r["state"] in OPEN_STATES)).encode()).hexdigest()


def times(root, call=None, cache=None, places=DEV):
    """{slug: {teban_at, seat_at, touched_at, created_at}}（ISO）。計器が git log の代わりに読む。印なしなら {}。"""
    return open_store(root, call, cache, places).times() if enabled(root, places) else {}


# ── 口 ──
def _default_call(tool, args):
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import _mcp
    return _mcp.call("company-ops", tool, args)


_CODES = {"OPS_BOX_VERSION": 409, "OPS_BOX_CLOSED": 409, "OPS_BOX_DUPLICATE": 409, "OPS_BOX_DISPATCHED": 409,
          "OPS_BOX_NOT_FOUND": 404, "OPS_BOX_INVALID": 400, "OPS_BOX_NO_REQUESTER": 400,
          "OPS_BOX_NOT_YOURS": 403, "OPS_BOX_NOT_REQUESTER": 403, "OPS_BOX_IMPORT_CLOSED": 403}


@contextlib.contextmanager
def _locked(path):
    """プロセスをまたぐ錠（Mac・Linux は fcntl・Windows は msvcrt）。"""
    with open(path, "a+b") as f:
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
            undo = lambda: fcntl.flock(f, fcntl.LOCK_UN)
        except ImportError:
            import msvcrt
            f.seek(0)
            while True:
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    time.sleep(0.2)
            undo = lambda: (f.seek(0), msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1))
        try:
            yield
        finally:
            undo()


def _put(path, text):
    """0600 で置き換える（読んでいる道具に半分の文を見せない）。"""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8"))
        for left in range(9, -1, -1):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:      # Windows は、ほかの道具が読んでいる間は置き換えられない
                if os.name != "nt" or not left:
                    raise
                time.sleep(0.05)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _read(path):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def _cols(row):
    """社の 1 行 → 列の dict（split_status と同じ名）。"""
    t = row.get("teban") or {}
    return {"title": row.get("title"), "n": row.get("n"), "state": row.get("state"),
            "teban_who": t.get("who"), "teban_ref": t.get("ref"), "teban_what": t.get("what"),
            "teban_kenshou": t.get("kenshou"), "reply_place": row.get("reply_place"), "next": row.get("next"),
            "dispatched_at": row.get("dispatched_at"), "seat_id": row.get("seat_id"), "updated_at": row.get("updated_at")}


def _teban(col):
    """列の dict → 口の手番（空なら None）。"""
    if not col.get("teban_who"):
        return None
    names = (("who", "teban_who"), ("ref", "teban_ref"), ("what", "teban_what"), ("kenshou", "teban_kenshou"))
    return {k: col[c] for k, c in names if col.get(c)}


_PAPER_TEBAN = _re.compile(r"^(手番):[ \t]*(.*)$", _re.M)


def split_ticket(text):
    """起票の紙の全文 → (手番の列の dict, 手番の値を空にした文)。手番の行が無ければ文はそのまま。"""
    m = _HEAD.match(text)
    hit = _PAPER_TEBAN.search(text, 0, m.end(1)) if m else None
    if not hit or not hit[2].strip():
        return {}, text
    who, what, proof = (hit[2].strip().split("｜", 2) + [None, None])[:3]
    return ({"teban_who": who, "teban_what": what, "teban_kenshou": proof},
            text[:hit.start(2)] + text[hit.end():])


def join_ticket(col, text):
    """split_ticket の逆。"""
    if not col.get("teban_who"):
        return text
    value = "｜".join(col[k] for k in ("teban_who", "teban_what", "teban_kenshou") if col.get(k) is not None)
    m = _HEAD.match(text)
    if not m:
        raise ValueError("起票の紙の frontmatter が読めない")
    hit = _PAPER_TEBAN.search(text, 0, m.end(1))
    return text[:hit.start(2)] + value + text[hit.end():] if hit else text[:m.end(1)] + "\n手番: " + value + text[m.end(1):]


def _rel_of(row, places=DEV):
    """棚の根からの置き場: 紙はファイルの道・箱は dir の道。⛔ 社の道を信じて控えの外へ書かない。"""
    slug, stage = row["slug"], row["stage"]
    path = _re.sub(r"^[^/:]+:(?=0\d)", "", row.get("paper_path") or "")
    if row["state"] in OPEN_STATES:
        rel = "%s/%s.md" % (places.tickets, slug) if stage == "紙" else "%s/%s" % (places.cases, slug)
    elif path.startswith(places.archive + "/"):
        rel = _re.sub(r"/status\.md$", "", path)
    else:
        rel = "%s/%s" % (places.graves, slug)
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts) or "\0" in rel or "\\" in slug or "/" in slug:
        raise Refused("置き場の道が使えない: %r" % rel)
    return rel


class Doc:
    """1 箱か 1 枚の紙。status・requirements は紙と同じ全文。"""

    def __init__(self, store, row, root):
        self._store, self.row = store, row
        for k in ("id", "slug", "stage", "n", "state", "version", "paper_path", "updated_at", "title", "seat_id"):
            setattr(self, k, row.get(k))
        self.rel = row["rel"]
        base = os.path.join(root, *self.rel.split("/"))
        paper = self.stage == "紙"
        self.requirements = _read(base if paper else os.path.join(base, "requirements.md"))
        self.status = "" if paper else _read(os.path.join(base, "status.md"))

    @property
    def events(self):
        return self._store.events(self.id)


class Store:
    def __init__(self, tenant_id, shelf, call=None, cache=None, requester_key=None, places=DEV):
        self.tenant_id, self.shelf, self.requester_key = tenant_id, shelf, requester_key
        self._call, self.places = call or _default_call, places
        self.home = os.path.join(cache or cache_home(), hashlib.sha256(
            ("%s\0%s" % (tenant_id, shelf)).encode()).hexdigest()[:16])
        self.root = os.path.join(self.home, "view")
        self._index = os.path.join(self.home, "index.json")

    # ---- 口 ----
    def _ask(self, tool, args, write=False):
        lost = "書けていない" if write else "読めない"
        try:
            status, text, err = self._call(tool, args)
        except Exception as e:  # noqa: BLE001 — 口の層の例外は全部「届かない」
            raise Offline("社へ届かない（%s）＝%s%s" % (
                type(e).__name__, lost, "か、書けたか分からない。版を読み直してから撃ち直す" if write else "")) from e
        try:
            obj = json.loads(text)
        except (TypeError, ValueError):
            obj = None
        body = obj if isinstance(obj, dict) else {}
        code = body.get("code")
        if status == 200 and not err and isinstance(obj, dict) and body.get("success") is not False:
            data = body.get("data")
            return data if "success" in body and isinstance(data, dict) else obj
        if code not in _CODES:
            raise Offline("社へ届かない（%s・HTTP %s）＝%s%s" % (
                tool, status, lost, "か、書けたか分からない。版を読み直してから撃ち直す" if write else ""))
        why = "／".join(str(w) for w in body.get("why") or ()) or str(body.get("error") or code)
        if code == "OPS_BOX_VERSION":
            by = body.get("written_by") or {}
            raise Conflict("書いていない: 先に別の席が書いた（今の版 %s・席 %s・%s）" % (
                body.get("current_version"), by.get("seat") or "不明", by.get("at") or "時刻不明"),
                body.get("current_version"), by)
        raise Refused("社が断った（%s）: %s" % (code, why))

    def _list(self, args):
        """list_boxes を最後の頁まで。返り: (行, サーバーの時刻)。別の会社の札なら Refused。"""
        rows, cursor, as_of = [], None, None
        while True:
            got = self._ask("list_boxes", dict(args, shelf=self.shelf, **({"cursor": cursor} if cursor else {})))
            if got.get("tenant_id") != self.tenant_id:
                raise Refused("札の会社が、この置き場の印の会社と違う（⛔ 0 件と読まない）")
            if not isinstance(got.get("boxes"), list):
                raise Refused("社の表の返りの形が違う（boxes が無い）")
            rows += got["boxes"]
            as_of = as_of or got.get("as_of")
            nxt = got.get("next_cursor")
            if not nxt:
                return rows, as_of
            if nxt == cursor:
                raise Refused("社の表の続きが進まない（同じ cursor）")
            cursor = nxt

    # ---- 控え ----
    def _load(self):
        """索引（数千行）。ファイルが変わっていなければ読み直さない（計器は 1 周に何度も引く）。"""
        try:
            st = os.stat(self._index)
            key = (st.st_ino, st.st_mtime_ns, st.st_size)
            hit = _INDEXES.get(self._index)
            if hit and hit[0] == key:
                return dict(hit[1], rows=dict(hit[1]["rows"]))   # 写し: 前に渡した索引を後の読みで書き換えない
            with open(self._index, encoding="utf-8") as f:
                idx = json.load(f)
            if isinstance(idx.get("rows"), dict):
                _INDEXES[self._index] = (key, idx)
                return idx
        except (OSError, ValueError):
            pass
        return {"rows": {}}

    def _save(self, idx):
        _put(self._index, json.dumps(idx, ensure_ascii=False))
        st = os.stat(self._index)
        _INDEXES[self._index] = ((st.st_ino, st.st_mtime_ns, st.st_size), idx)

    def _files(self, row):
        """社の 1 行（本文つき）→ (棚の根からの置き場, {置き場の下の名: 全文})。"""
        c = row["content"]
        rel = _rel_of(dict(row, stage=c.get("stage") or row.get("stage")), self.places)
        req, now = c.get("requirements") or "", c.get("now_text") or ""
        if c.get("stage") == "紙":
            return rel, {"": join_ticket(_cols(row), req) if row["state"] in OPEN_STATES else req}
        files = {"status.md": join_status(_cols(row), now, self.places.in_text) if row["state"] in OPEN_STATES or _blank_state(now) else now}
        if req:
            files["requirements.md"] = req
        return rel, files

    def _drop(self, rel, names):
        for name in names:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(os.path.join(self.root, *rel.split("/"), name) if name else os.path.join(self.root, *rel.split("/")))
        with contextlib.suppress(OSError):
            os.rmdir(os.path.join(self.root, *rel.split("/")))

    def _place(self, idx, row):
        rel, files = self._files(row)
        for name, text in files.items():
            _put(os.path.join(self.root, *rel.split("/"), *([name] if name else [])), text)
        old = idx["rows"].get(row["id"])
        if old:
            self._drop(old["rel"], [n for n in old["names"] if old["rel"] != rel or n not in files])
        keep = ("id", "n", "slug", "state", "version", "title", "paper_path", "seat_id", "dispatched_at", "teban_at",
                "created_at", "updated_at", "closed_at", "received_at")
        idx["rows"][row["id"]] = dict({k: row.get(k) for k in keep}, stage=row["content"]["stage"], rel=rel,
                                      names=sorted(files))

    def _fetch(self, idx, ids):
        """ids の本文を引いて置く。社に無い id は控えからも外す。"""
        ids = list(ids)
        parts = [ids[i:i + BATCH] for i in range(0, len(ids), BATCH)]
        if len(parts) > 4:
            print("社の表から %d 件を取り込む（初回だけ）" % len(ids), file=sys.stderr)

        def one(part):
            return part, self._list({"ids": part, "export": True, "limit": BATCH})[0]
        with ThreadPoolExecutor(max_workers=4) as ex:
            for k, (part, rows) in enumerate(ex.map(one, parts)):
                got = set()
                for row in rows:
                    if not isinstance(row.get("content"), dict):
                        raise Refused("社の表の返りに本文が無い: %s" % row.get("slug"))
                    self._place(idx, row)
                    got.add(row["id"])
                for gone in set(part) - got:
                    old = idx["rows"].pop(gone, None)
                    if old:
                        self._drop(old["rel"], old["names"])
                if k % 10 == 9:
                    self._save(idx)      # 途中で切れても続きから

    def sync(self, closed=False, force=False):
        """控えを今の表に合わせる。返り: (控えの索引, 届かなかったか)。"""
        for d in (self.places.cases, self.places.tickets):       # 0 件でも棚は在る（読む道具が「置き場が無い」と読まない）
            os.makedirs(os.path.join(self.root, d), mode=0o700, exist_ok=True)
        with _THREAD, _locked(os.path.join(self.home, "lock")):
            idx, now = self._load(), time.time()
            due = force or not 0 <= now - idx.get("open_at", 0) < FRESH
            due_closed = closed and (force or not 0 <= now - idx.get("closed_at", 0) < FRESH_CLOSED)
            if not due and not due_closed:
                return idx, False
            try:
                states = (list(OPEN_STATES) if due else []) + (list(CLOSED_STATES) if due_closed else [])
                listed, _ = self._list({"versions": True, "state": states})
                seen = {r["id"]: r["version"] for r in listed}
                rows = idx["rows"]
                want = [i for i, v in seen.items() if (rows.get(i) or {}).get("version") != v]
                want += [i for i, r in rows.items() if r["state"] in states and i not in seen]   # 閉じた・外した・消えた
                try:
                    self._fetch(idx, dict.fromkeys(want))
                    if due:
                        idx["open_at"] = now
                    if due_closed:
                        idx["closed_at"] = now
                finally:
                    self._save(idx)
                return idx, False
            except Offline as e:
                if not idx.get("open_at") or (closed and not idx.get("closed_at")):
                    raise
                at = _dt.datetime.fromtimestamp(idx["closed_at" if closed and not due else "open_at"]).strftime("%m-%d %H:%M:%S")
                if (self.home, at) not in _WARNED:
                    _WARNED.add((self.home, at))
                    print("⚠️ %s。%s の控えで読む" % (e, at), file=sys.stderr)
                return idx, True

    # ---- 読む ----
    def view(self, closed=False):
        self.sync(closed)
        return self.root

    def times(self):
        out = {}
        for r in self.sync()[0]["rows"].values():
            if r["state"] in OPEN_STATES:
                out[r["slug"]] = {"teban_at": r.get("teban_at"), "seat_at": r.get("dispatched_at"),
                                  "touched_at": r.get("updated_at"), "created_at": r.get("created_at")}
        return out

    def _docs(self, stage, closed):
        idx, _ = self.sync(closed)
        rows = [r for r in idx["rows"].values() if r["stage"] == stage and (closed or r["state"] in OPEN_STATES)]
        return [Doc(self, r, self.root) for r in sorted(rows, key=lambda r: r["slug"])]

    def boxes(self, closed=False):
        return self._docs("箱", closed)

    def tickets(self, closed=False):
        return self._docs("紙", closed)

    def _ref(self, ref):
        s = str(getattr(ref, "id", ref)).strip()
        return s if _re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", s) else "%s:%s" % (
            self.shelf, s[2:] if _re.fullmatch(r"n=\d+", s) else s)

    def _one(self, ref):
        got = self._ask("list_boxes", {"box": self._ref(ref), "export": True, "limit": 200})
        if got.get("tenant_id") != self.tenant_id:
            raise Refused("札の会社が、この置き場の印の会社と違う")
        return got

    def get(self, ref):
        """今の版の Doc（必ず社から引く＝書く前に読む版）。無ければ Refused。社へ届かなければ Offline。"""
        key = self._ref(ref)
        if key.startswith(self.shelf + ":"):        # 番号か slug → id。1 箱の返りには 段・手番の時刻 が付かない＝本文は ids で引く
            key = self._one(ref)["box"]["id"]
        rows, _ = self._list({"ids": [key], "export": True, "limit": 1})
        if not rows:
            raise Refused("社の表に箱が無い: %s" % ref)
        row = rows[0]
        if not isinstance(row.get("content"), dict):
            raise Refused("社の表に本文が無い: %s" % row.get("slug"))
        return self._took(row)

    def events(self, ref):
        return self._one(ref).get("events") or []

    def _took(self, row):
        """社の返りの 1 行（本文つき）を控えに入れて Doc にする。"""
        os.makedirs(self.root, mode=0o700, exist_ok=True)
        with _THREAD, _locked(os.path.join(self.home, "lock")):
            idx = self._load()
            self._place(idx, row)
            self._save(idx)
            return Doc(self, idx["rows"][row["id"]], self.root)

    # ---- 書く ----
    def _split(self, status):
        return split_status(status, self.shelf, self.places.in_text)

    def _send(self, tool, args, seat, role):
        got = self._post(tool, args, seat, role)
        return self.get((got.get("box") or {}).get("id"))

    def _post(self, tool, args, seat, role):
        if not _re.fullmatch(r"[0-9a-f]{8}", seat or ""):
            raise Refused("書く席の short_id（8 桁の 16 進）が要る（--by <席>）")
        return self._ask(tool, dict(args, seat=seat, **({"role": role} if role else {})), write=True)

    def _requester(self, seat):
        if not self.requester_key:
            raise Refused("切り替えの印に requester_seat_key が無い＝箱も紙も開けられない（書いていない）")
        return {"kind": "席", "seat_key": self.requester_key, "seat_id": seat}

    def change(self, doc, requirements=None, status=None):
        """読んだ Doc と書きたい全文の差 → write_box の引数（差が無ければ {}）。
        ⛔ n・state・配車 は書けない（社が振る・配車と閉じる手だけが変える）＝変わっていれば Refused。"""
        out, patch = {}, {}
        if doc.stage == "紙":
            if requirements is not None and requirements != doc.requirements:
                (old_t, old), (new_t, new) = split_ticket(doc.requirements), split_ticket(requirements)
                if old != new:
                    patch["requirements"] = new
                if _teban(old_t) != _teban(new_t):
                    out["to"] = _teban(new_t)
        else:
            if requirements is not None and requirements != doc.requirements:
                patch["requirements"] = requirements
            if status is not None and status != doc.status:
                (old_c, old), (new_c, new) = self._split(doc.status), self._split(status)
                locked = [k for k, c in (("n", "n"), ("state", "state"), ("配車", "dispatched_at"), ("配車", "seat_id"))
                          if old_c[c] != new_c[c]]
                if locked:
                    raise Refused("%s は本文の直しでは変えられない（番号は社が振る・配車は kiroku.py haisha・閉じるのは seat_wt.py close-box）"
                                  % "・".join(dict.fromkeys(locked)))
                if old != new:
                    patch["now_text"] = new
                if _teban(old_c) != _teban(new_c):
                    out["to"] = _teban(new_c)
                for k in ("title", "next", "reply_place"):
                    if old_c[k] != new_c[k]:
                        out[k] = new_c[k]
        if patch:
            out["patch"] = patch
        return out

    def write(self, ref, version, seat, *, requirements=None, status=None, role=None):
        """全文（紙と同じ形）を渡して書く。version＝読んだ版。今の版と違えば Conflict。"""
        doc = self.get(ref)
        if doc.version != version:
            # 読んだ後に別の席が書いた＝差を取る土台が違う。誰が書いたかは記録の最後の行から言う
            last = (self.events(doc.id) or [{}])[-1]
            by = {"seat": _seat_of(last), "at": last.get("created_at"), "actor": last.get("actor"), "kind": last.get("kind")}
            raise Conflict("書いていない: 先に別の席が書いた（読んだ版 %s・今の版 %s・席 %s・%s）" % (
                version, doc.version, by["seat"] or "不明", by["at"] or "時刻不明"), doc.version, by)
        if doc.stage == "箱" and status is not None and seat in _box_seats(doc.status):
            old, new = _fields(doc.status), _fields(status)
            bad = [k for k in self.places.guarded if old.get(k) != new.get(k)]
            if bad:
                raise Refused("箱の席 %s が書く人でない欄を変えている: %s（元の値に戻してから撃ち直す。変えたい時は CTO へ）" % (seat, "・".join(bad)))
        args = self.change(doc, requirements, status)
        return self._send("write_box", dict(args, box=doc.id, expect_version=version), seat, role) if args else doc

    def open(self, slug, seat, *, requirements="", status=None, role=None):
        """status なし＝起票の紙・あり＝箱（番号は社が振る。status の n は無視しない＝値が在れば断る）。"""
        args = {"shelf": self.shelf, "slug": slug, "requester": self._requester(seat)}
        if status is None:
            col, text = split_ticket(requirements)
            fm = _re.search(r"^title:[ \t]*(.*)$", requirements, _re.M)
            args.update(title=(fm[1].strip().strip('"') if fm else "") or slug, paper_path="%s/%s.md" % (self.places.tickets, slug),
                        content={"stage": "紙", "requirements": text, "now_text": "", "evidence_at": None})
        else:
            col, now = self._split(status)
            if col["n"] is not None or col["state"] != "起案" or col["seat_id"]:
                raise Refused("新しい箱は 起案・番号なし・配車なし で開ける（番号は社が振る）")
            args.update(title=col["title"] or slug, paper_path="%s/%s/status.md" % (self.places.cases, slug),
                        content={"stage": "箱", "requirements": requirements, "now_text": now, "evidence_at": None})
            args.update({k: col[k] for k in ("next", "reply_place") if col[k]})
        if _teban(col):
            args["teban"] = _teban(col)
        return self._send("open_box", args, seat, role)

    def load(self, slug, seat, *, requirements="", status=None, state=None, n=None, title=None, paper_path=None,
             times=None, role=None):
        """取り込み（社の窓が開いている間だけ）。同じ slug は置き換わる（席が 1 度でも書いた箱は断られる）。返り: (Doc, "新"｜"置き換え"｜"同じ")。
        status なし＝紙・あり＝箱。閉じた物（state が 完了／吸収済）は文を元のまま入れ、読める欄だけを列にする。
        times＝{created_at, updated_at, teban_at, received_at, dispatched_at, closed_at, seat_id, close_evidence} のうち分かる物（紙の履歴から）。"""
        times, paper = {k: v for k, v in (times or {}).items() if v}, status is None
        try:
            col, text = split_ticket(requirements) if paper else self._split(status)
        except ValueError:
            if state not in CLOSED_STATES:      # 開いた物は列を抜けなければ入れない
                raise
            col, text = {}, status
        state = state or col.get("state") or "起案"
        closed = state in CLOSED_STATES
        if closed and not times.get("closed_at"):
            raise Refused("閉じた物の取り込みには closed_at が要る: %s" % slug)
        if closed:
            text = requirements if paper else status
        P = self.places
        imp = dict({k: col[k] for k in ("seat_id", "dispatched_at", "updated_at") if col.get(k)}, **times, state=state)
        args = {"shelf": self.shelf, "slug": slug, "requester": self._requester(seat), "import": imp,
                "title": title or col.get("title") or slug,
                "paper_path": paper_path or (("%s/%s.md" % (P.tickets, slug)) if paper and not closed else
                                             "%s/%s" % (P.graves, slug) if closed else "%s/%s/status.md" % (P.cases, slug)),
                "content": {"stage": "紙" if paper else "箱", "requirements": text if paper else requirements,
                            "now_text": "" if paper else text, "evidence_at": None}}
        if not paper:
            args["n"] = n if n is not None else col.get("n")
        if not closed:
            args.update({k: col[k] for k in ("next", "reply_place") if col.get(k)})
            if _teban(col):
                args["teban"] = _teban(col)
        got = self._post("open_box", args, seat, role)
        return self.get((got.get("box") or {}).get("id")), got.get("replaced")

    def receive(self, ref, version, seat, status, *, role="日直参謀"):
        """受領: 紙 → 起案の箱（番号は社が振る）。"""
        doc = self.get(ref)
        col, now = self._split(status)
        if col["state"] != "起案" or col["seat_id"] or col["n"] is not None:
            raise Refused("受領した箱は 起案・番号なし・配車なし（番号は社が振る）")
        args = {"receive": {"now_text": now}, "to": _teban(col)}
        args.update({k: col[k] for k in ("next", "reply_place") if col[k]})
        if col["title"] and col["title"] != doc.title:
            args["title"] = col["title"]
        return self._send("write_box", dict(args, box=doc.id, expect_version=version), seat, role)

    def dispatch(self, ref, version, seat, to_seat, gate, *, role="CTO"):
        """配車（配り直しも）。gate＝現場の一覧（kiroku.py が 05手順/ から読む）。残す手番は社が決める。"""
        return self._send("hand_off", {"box": self._ref(ref), "expect_version": version, "to": None,
                                       "dispatch": {"seat_id": to_seat, "gate": gate}}, seat, role)

    def teban(self, ref, version, seat, teban, *, reply_place=None, role=None):
        """手番だけを替える。teban＝`誰が｜何を｜🔬…` か ""（空にする）。"""
        col, _ = split_status("---\n手番: %s\n---\n" % teban, self.shelf)
        args = {"box": self._ref(ref), "expect_version": version, "to": _teban(col)}
        if reply_place is not None:
            args["reply_place"] = reply_place or None
        return self._send("hand_off", args, seat, role)

    def close(self, ref, version, seat, *, state="完了", archive_path=None, evidence=None, formula=None,
              absorbed_by=None, reply_sent=None, role=None):
        """閉じる・外す・却下する（どれかは archive_path）。省いた evidence・formula は社が本文の節から写す。"""
        args = {"box": self._ref(ref), "expect_version": version, "state": state, "archive_path": archive_path}
        args.update({k: v for k, v in (("evidence", evidence), ("formula", formula), ("absorbed_by", absorbed_by),
                                       ("reply_sent", reply_sent)) if v})
        if not archive_path:
            args["archive_path"] = "%s/%s" % (self.places.graves, self.get(ref).slug)
        return self._send("close_box", args, seat, role)


_THREAD = threading.RLock()
_WARNED = set()
_INDEXES = {}


def _blank_state(now_text):
    """閉じた箱の本文が、列を抜いた形（表の上で閉じた物）か。取り込んだ古い箱は元の文のまま＝偽。"""
    m = _HEAD.match(now_text)
    return bool(m) and bool(_re.search(r"^state:[ \t]*$", m[1], _re.M))


def _fields(text):
    """frontmatter の 1 行ずつの値（最初の行を採る）。"""
    out = {}
    for k, v in _re.findall(r"^([^:\s]+):[ \t]*(.*)$", (text.split("---", 2) + ["", ""])[1], _re.M):
        out.setdefault(k, v.strip())
    return out


def _box_seats(text):
    """その箱の席＝配車: の末尾と、本文 1 行目の 席:。"""
    got = _re.findall(r"\b([0-9a-f]{8})$", _fields(text).get("配車", ""))
    first = _re.match(r"席:\s*([0-9a-f]{8})\s*$", (text.partition("\n---\n")[2] + "\n").split("\n", 1)[0])
    return set(got) | ({first[1]} if first else set())


def _seat_of(event):
    m = _re.match(r"seat:([0-9a-f]{8})", event.get("note") or "")
    return m[1] if m else None


def current_seat(explicit=None):
    """書く席の short_id: 渡された物 → 席の作業木の名 → tmux の session の名。分からなければ None（⛔ 作らない）。"""
    if explicit:
        return explicit.strip()
    m = _re.search(r"CTO-wt-([0-9a-f]{8})(?=/|\\|$)", os.getcwd())
    if m:
        return m[1]
    if os.environ.get("TMUX_PANE"):
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            r = subprocess.run(["tmux", "display-message", "-p", "-t", os.environ["TMUX_PANE"], "#S"],
                               capture_output=True, text=True, timeout=5)
            m = _re.fullmatch(r"(?:monster|sched)-([0-9a-f]{8})", r.stdout.strip())
            if m:
                return m[1]
    return None


# ── 1 箱を手元に出す → 直す → 書き戻す ──
_NOTE = ".読んだ版.json"
_PARTS = ("status.md", "requirements.md")


def take_out(store, ref, into=None):
    """1 箱（か 1 枚の紙）を手元の dir に出す。返り: dir。読んだ文も一緒に置く（書き戻すとき何が変わったかを言うため）。"""
    doc = store.get(ref)
    if doc.state not in OPEN_STATES:
        raise Refused("閉じた箱は直せない: %s" % doc.slug)
    base = into or tempfile.mkdtemp(prefix="box-")
    d = os.path.join(base, store.places.cases if doc.stage == "箱" else store.places.tickets, doc.slug)
    texts = {"requirements.md": doc.requirements} if doc.requirements or doc.stage == "紙" else {}   # status.md 1 枚だけの箱
    if doc.stage == "箱":
        texts["status.md"] = doc.status
    for name, text in texts.items():
        _put(os.path.join(d, name), text)
    _put(os.path.join(d, _NOTE), json.dumps({"id": doc.id, "slug": doc.slug, "stage": doc.stage, "version": doc.version,
                                             "texts": texts}, ensure_ascii=False))
    return d


def put_back(store, d, seat, role=None, check=None):
    """出した dir を、読んだ版で書き戻す。check(dir, stage) は門＝断る理由の list。"""
    try:
        with open(os.path.join(d, _NOTE), encoding="utf-8") as f:
            note = json.load(f)
    except (OSError, ValueError) as e:
        raise Refused("box_store.py out で出した dir ではない: %s" % d) from e
    new = {name: _read(os.path.join(d, name)) for name in _PARTS if name in note["texts"] or os.path.exists(os.path.join(d, name))}
    if any(not t.strip() and note["texts"].get(n, "").strip() for n, t in new.items()):
        raise Refused("空のファイルが在る＝書き戻さない（消えた本文で上書きしない）")
    if new == note["texts"]:
        return store.get(note["id"]), False
    bad = check(d, note["stage"]) if check else []
    if bad:
        raise Refused("門に落ちた: " + "／".join(bad))
    try:
        doc = store.write(note["id"], note["version"], seat, role=role, requirements=new.get("requirements.md"),
                          status=new.get("status.md"))
    except Conflict as e:
        now = store.get(note["id"])
        cur = {"requirements.md": now.requirements, "status.md": now.status}
        diff = [ln for name, old in note["texts"].items() for ln in difflib.unified_diff(
            old.splitlines(), cur[name].splitlines(), "読んだ " + name, "今の " + name, lineterm="", n=0)]
        raise Conflict("%s\n%s\n⇒ もう 1 度 out で出し、自分の直しを当て直してから back" % (e, "\n".join(diff[:80])),
                       e.current, e.by) from e
    take_out(store, doc.id, into=os.path.dirname(os.path.dirname(d)))   # 続けて直せるように読んだ版を進める
    return doc, True


# ── 無人の便が起票の紙を 1 枚起こす・開いている紙に足す ──
def file_ticket(root, seat, slug, text, add=None, same=None, call=None, cache=None, places=DEV):
    """開いている紙に same(Doc) が真の物（省けば同じ slug）が在り add を渡されていれば足す。無ければ text で 1 枚起こす。
    返り: 紙の道（棚の根から）。⛔ 社へ届かなければ StoreError＝書けていない（紙へ落とさない）。"""
    store = open_store(root, call, cache, places)
    hit = [d for d in store.tickets() if (same(d) if same else d.slug == slug)]
    if hit and add is not None:
        doc = store.get(hit[-1].id)
        store.write(doc.id, doc.version, seat, requirements=doc.requirements + add)
        return "%s/%s.md" % (places.tickets, doc.slug)
    store.open(slug, seat, requirements=text)
    return "%s/%s.md" % (places.tickets, slug)


# ── 今の道具の書き方のまま表へ書く ──
class Work:
    """紙を書く道具（kiroku.py）に渡す写し。道具は今どおりここへ紙を書き、{@link Work.changed} の差だけを表へ送る。
    ⇒ 道具の門（書式・語彙・重なり）は 1 つも写さず、そのまま効く。"""

    def __init__(self, store):
        idx, _ = store.sync(closed=True)
        self.store = store
        self.rows = {r["slug"]: dict(r) for r in idx["rows"].values() if r["state"] in OPEN_STATES}   # 読んだ版
        self.base = tempfile.mkdtemp(prefix="work-", dir=store.home)
        for shelf in (self.store.places.cases, self.store.places.tickets):
            src, dst = os.path.join(store.root, shelf), os.path.join(self.base, shelf)
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                os.makedirs(dst)
        src = os.path.join(store.root, store.places.archive)
        os.makedirs(src, mode=0o700, exist_ok=True)
        try:
            os.symlink(src, os.path.join(self.base, self.store.places.archive), target_is_directory=True)
        except OSError:      # Windows の権限の無い機体
            shutil.copytree(src, os.path.join(self.base, self.store.places.archive))
        self._before = self._snap()

    def _snap(self):
        out = {}
        for shelf in (self.store.places.cases, self.store.places.tickets):
            for d, _dirs, names in os.walk(os.path.join(self.base, shelf)):
                for n in names:
                    p = os.path.join(d, n)
                    out[os.path.relpath(p, self.base).replace(os.sep, "/")] = _read(p)
        return out

    def changed(self):
        """{棚の根からの道: 新しい文}（書かれた・足された物だけ）。"""
        return {p: t for p, t in self._snap().items() if self._before.get(p) != t}

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        link = os.path.join(self.base, self.store.places.archive)
        if os.path.islink(link):
            os.unlink(link)          # 控えの本体をたどって消さない
        shutil.rmtree(self.base, ignore_errors=True)


def _gate_paper(d, stage):
    """書き戻す前の門＝kiroku.py --check と同じ関数（⛔ 式を写さない）。"""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import kiroku
    ok, why = kiroku.check_one(os.path.join(d, "status.md" if stage == "箱" else "requirements.md"),
                               "box" if stage == "箱" else "ticket")
    return [] if ok else why


def main(argv=None, call=None, cache=None, places=DEV, gate=_gate_paper):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=os.path.dirname(HERE), help="棚の根（既定 この道具の置き場のリポ）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("out", "show"):
        sub.add_parser(name).add_argument("ref")
    p = sub.add_parser("back")
    p.add_argument("dir")
    p.add_argument("--by", help="書く席の short_id（省けば席の作業木か tmux の名から）")
    p.add_argument("--role", choices=("CTO", "日直参謀"), help="箱を持たない席が書くときの名乗り")
    sub.add_parser("view").add_argument("--closed", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "view":
            print(view(a.root, a.closed, call, cache, places))
            return 0
        store = open_store(a.root, call, cache, places)
        if a.cmd == "out":
            print(take_out(store, a.ref))
        elif a.cmd == "show":
            doc = store.get(a.ref)
            print("版 %s・%s・%s\n" % (doc.version, doc.stage, doc.state) + (doc.status or doc.requirements))
        else:
            doc, wrote = put_back(store, os.path.abspath(a.dir), current_seat(a.by), a.role, gate)
            print("%s: %s（版 %s）" % ("書いた" if wrote else "変わった所が無い", doc.slug, doc.version))
        return 0
    except StoreError as e:
        print("❌ %s" % e, file=sys.stderr)
        return e.rc
    except ValueError as e:
        print("❌ 書いていない: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
