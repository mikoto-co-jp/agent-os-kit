#!/usr/bin/env python3
"""honjin_boxes.py（箱と受付を会社の表へ移す道具）と保存の門の試し。

本番の口は撃たない: `_mcp.py` の差し替え（BL_MCP_STUB）に、書いた物を覚える偽の会社の表（この紙の fake）を渡す。
本陣は一時の置き場に建て、本物の門（pre-commit の全部）を通して保存する。
使い方: python3 test_honjin_boxes.py [試しの名前…]   省けば全部（4 本ずつ同時に撃つ）。exit 0＝合格
"""
import concurrent.futures
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import honjin_boxes as B  # noqa: E402
from honjin_boxes import Table  # noqa: E402


# ================================================================ 偽の会社の表（社の口と同じ決まり: 版・状態・棚・照合）
def fake():
    path = os.environ["FAKE_TABLE"]
    req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    for _ in range(3000):
        try:
            os.mkdir(path + ".lock")
        except (FileExistsError, PermissionError):
            time.sleep(0.01); continue
        with open(path, encoding="utf-8") as f:
            db = json.load(f)
        first = (db.get("fault") or {}).get("先に着く")      # 並べて撃つ口のうち、この文の 1 件が着いてから、ほかを受ける（切れる前に着く 1 件を決める）
        if not first or db["fault"]["on"] != req["tool"] or first in json.dumps([req["arguments"], db["boxes"]], ensure_ascii=False):
            break
        os.rmdir(path + ".lock"); time.sleep(0.01)
    else:
        sys.exit("偽の表の鍵が開かない")
    try:
        db["calls"].append(req["tool"] + (":" + req["arguments"]["action"] if req["tool"] == "manage_shelf" else ""))
        db["who"] = os.environ.get("FAKE_WHO", "会社 1 の本人")
        out = answer(db, req["tool"], req["arguments"])
        with open(path, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False)
    finally:
        os.rmdir(path + ".lock")
    sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))


class No(Exception):
    pass


def answer(db, tool, a):
    fault = db.get("fault")
    name = db["calls"][-1]
    if fault and fault["on"] == name:
        fault["skip"] = fault.get("skip", 0) - 1
        if fault["skip"] < 0:
            if fault["kind"] == "届かない":
                return {"status": 503, "text": "upstream", "error": True}
            if fault["kind"] == "社が落ちた":              # 社の 5xx は、入口が HTTP 200 の誤りの文にする
                return {"status": 200, "text": "Bad gateway: upstream returned 500", "error": True}
            if fault["kind"] == "権限":                    # 棚の口は code で断る（止まった理由の 権限なし だけは残せる）。箱の口は手前の門が断る＝code の無い文だけ
                if tool == "manage_shelf":
                    return refused(No("OPS_BOX_SHELF_FORBIDDEN"))
                return {"status": 200, "text": "社のアカウントが未連携か、この操作の権限がありません（Insufficient permissions）", "error": True}
            if fault["kind"] == "席が無い":                # 会社の道具を使える席を持たない人（実物の返り 2 つ）
                return {"status": 403, "text": json.dumps({"success": False, "message": "Access denied"}), "error": True}
            if fault["kind"] == "道具が無い":
                return {"status": 200, "text": "❌ No cloud_proxy handler for mcpId: company-ops", "error": True}
            if fault["kind"] == "まだ開いていない":        # 断るのは begin と stop（権限なし）だけ。status は通る
                return refused(No("OPS_BOX_SHELF_NOT_YET_OPEN"))
            if fault["kind"] == "化ける":
                a["content"]["now_text" if a["content"]["stage"] == "箱" else "requirements"] += "x"
            if fault["kind"] == "間に始める":              # この口が切れ、その間に別の PC が同じ棚の取り込みを始めた
                for x in db["shelves"].values():
                    x.update(回=x.get("回", 0) + 1, state="取り込み中")
                return {"status": 503, "text": "upstream", "error": True}
            if fault["kind"] == "返事だけ消える":
                rules(db, tool, a)
                return {"status": 504, "text": "timeout", "error": True}
    try:
        return {"status": 200, "text": json.dumps(rules(db, tool, a), ensure_ascii=False), "error": False}
    except No as e:
        return refused(e)


# 社の断りの文（入口は社の 4xx も HTTP 200 の誤りで返し、文に code などを付ける。why は OPS_BOX_INVALID だけ）
SAY = {"OPS_BOX_INVALID": "箱の決まりに合いません", "OPS_BOX_NOT_FOUND": "箱が見つかりません", "OPS_BOX_CLOSED": "完了の箱には書けません", "OPS_BOX_VERSION": "版が違います",
       "OPS_BOX_DUPLICATE": "同じ棚に同じ slug か番号の箱が既に在ります", "OPS_BOX_DISPATCHED": "配車は起案の箱に 1 回だけ（もう実行中です）", "OPS_BOX_NOT_YOURS": "この棚は今、読むだけです",
       "OPS_BOX_IMPORT_CLOSED": "移しの窓が閉じています", "OPS_BOX_SHELF_NOT_FOUND": "棚が見つかりません", "OPS_BOX_SHELF_FORBIDDEN": "棚を扱うには、経営の権限が必要です",
       "OPS_BOX_SHELF_STATE": "この操作はできません", "OPS_BOX_SHELF_MISMATCH": "箱の数が合いません", "OPS_BOX_SHELF_NOT_YET_OPEN": "まだ使えません"}


def refused(e):
    code, why = e.args[0], list(e.args[1:])
    more = {"why": why} if code == "OPS_BOX_INVALID" else dict(why[0]) if why else {}
    return {"status": 200, "text": json.dumps({"error": SAY[code], "code": code, **more}, ensure_ascii=False), "error": True}


# 社（JavaScript の trim）が空白と数える字。Python の strip とは 6 字違う（\ufeff は社だけ・\x1c〜\x1f と \x85 は Python だけ）
JS_BLANK = "\t\n\v\f\r \u00a0\u1680" + "".join(map(chr, range(0x2000, 0x200b))) + "\u2028\u2029\u202f\u205f\u3000\ufeff"
SHELF_RX, SEAT_RX, OPEN = r"honjin-[0-9a-f]{16}", r"[0-9a-f]{8}", ("起案", "実行中")
SHUT = ("完了", "吸収済")
size = lambda v: len(v.encode("utf-16-le")) // 2           # 社の字数（絵文字は 2）


def only(a, need, may=(), name="(入り)"):
    """社は知らない鍵を断る"""
    bad = [f"{name}: {k}" for k in [*set(need) - set(a), *set(a) - set(need) - set(may)]]
    if bad:
        raise No("OPS_BOX_INVALID", *bad)


def columns(a):
    """列で送られた値の決まり（会員の棚）。前後の空白を落としてから見る。本文に置いたままの値は、社は見ない"""
    bad = []
    for k, top in (("title", 300), ("next", 20000), ("reply_place", 500)):
        if a.get(k) is None:
            if k in a and k == "title":
                bad.append(k)
            continue
        a[k] = a[k].strip(JS_BLANK)
        if size(a[k]) > top or k != "reply_place" and (not a[k] or re.search(r"[\r\n]", a[k])):
            bad.append(k)
    t = a.get("teban") or a.get("to")
    if t:
        only(t, ("who", "what"), ("ref", "kenshou", "sheet_url"), "手番")
        t.update({k: v.strip(JS_BLANK) for k, v in t.items()})
        if t["who"] not in ("主君", "孔明", "CTO", "席", "他の箱", "先方"):
            bad.append("誰が")
        if not t["what"] or size(t["what"]) > 500 or re.search(r"[\r\n]", t["what"]) or size(t.get("kenshou", "")) > 4000:
            bad.append("何を・🔬")
        if t["who"] == "主君" and not t.get("kenshou", "").startswith("🔬"):
            bad.append("主君に 🔬 が無い")
        if "着手待ち" in t["what"] and not (t["who"] == "席" and t["what"] == "着手待ち" and re.search(r"\b[0-9a-f]{8}\b", t.get("kenshou", ""), re.A)):
            bad.append("着手待ちの書き方が違う")
        if t["who"] == "席" and t.get("ref") and not re.fullmatch(SEAT_RX, t["ref"]):
            bad.append("席の手番の ref")
    if bad:
        raise No("OPS_BOX_INVALID", *bad)


def rules(db, tool, a):
    if tool == "list_staff":
        return {"company": {"id": "会社 1"}, "members": [{"operator_id": "v1", "name": "検体 一郎", "role": "member", "is_active": True, "is_self": False}], "invitations": []}
    if tool == "manage_shelf":
        return {"account_key": hashlib.sha256(db["who"].encode()).hexdigest()[:16], **shelf_rules(db, a)}
    return box_rules(db, tool, a)


owns = lambda db, s: not s.get("other") and s.get("who", db["who"]) == db["who"]      # 持ち主を書いていない検体の棚は、撃った人の物


def hidden(db, k):
    """人の棚と別の会社の棚は、在ることも教えない（other＝人が見せてくれている棚）"""
    s = db["shelves"].get(k)
    return not s or not owns(db, s) and not s.get("other") and db["who"] not in s.get("viewers", [])


def shelf_rules(db, a):
    shelves, boxes = db["shelves"], db["boxes"]
    act = a.get("action")
    need = {"status": (), "begin": ("shelf",), "switch": ("shelf", "count", "digest"), "stop": ("shelf", "reason"), "back": ("shelf",), "erase": ("shelf", "count"), "share": ("shelf", "viewers")}
    if act not in need:
        raise No("OPS_BOX_INVALID", "action")
    only(a, ("action", *need[act]), {"status": ("shelf",), "begin": ("kit_version",)}.get(act, ()))
    if "shelf" in a and not re.fullmatch(SHELF_RX, a["shelf"]) or not re.fullmatch(r"[0-9A-Za-z._+-]{1,40}", a.get("kit_version", "1")) \
            or act == "stop" and a["reason"] not in ("差", "途中で切れた", "権限なし", "読めない紙", "社へ届かない") \
            or act == "switch" and not re.fullmatch("[0-9a-f]{64}", a["digest"]) or "count" in a and (type(a["count"]) is not int or a["count"] < 0):
        raise No("OPS_BOX_INVALID", "棚の口の値")
    view = lambda k, s: {"shelf": k, "owner": owns(db, s), "state": s["state"], "rules": "緩い", "stop_reason": s.get("reason"), "box_count": s.get("count"),
                         "digest": s.get("digest"), "kit_version": s.get("kit"), "switched_at": s.get("at"), "updated_at": "2000-02-02T00:00:00.%03dZ" % s.get("回", 0)}
    if act == "status":                                   # 見せている相手は、持ち主にだけ返す
        got = [{**view(k, s), **({"viewers": s.get("viewers", [])} if owns(db, s) else {})} for k, s in shelves.items() if a.get("shelf", k) == k and not hidden(db, k)]
        if "shelf" in a and not got:
            raise No("OPS_BOX_SHELF_NOT_FOUND")
        return {"shelves": got}
    k = a["shelf"]
    if k not in shelves and (act == "begin" or act == "stop" and a["reason"] == "権限なし"):
        shelves[k] = {"state": "取り込み中", "who": db["who"]}
    s = shelves.get(k)
    if not s or not owns(db, s):
        raise No("OPS_BOX_SHELF_NOT_FOUND")
    live = [b for b in boxes if b["shelf"] == k and b["state"] in OPEN]
    if not (act == "begin" and s["state"] == "表"):       # 社と同じ: 棚を書く手だけが時刻を替える（箱の書き込みでは替わらない）
        s["回"] = s.get("回", 0) + 1
    if act == "begin":
        if s["state"] != "表":
            s.update(state="取り込み中", reason=None, kit=a.get("kit_version", s.get("kit")))
    elif act == "stop":
        if s["state"] == "表":
            raise No("OPS_BOX_SHELF_STATE")
        s.update(state="止まった", reason=a["reason"])
    elif act == "erase":
        if s["state"] != "紙へ戻した":
            raise No("OPS_BOX_SHELF_STATE")
        if a["count"] != len(live):
            raise No("OPS_BOX_SHELF_MISMATCH")
        gone = sum(b["shelf"] == k for b in boxes)
        boxes[:] = [b for b in boxes if b["shelf"] != k]
        del shelves[k]
        return {"erased": k, "deleted": {"boxes": gone, "contents": gone, "events": gone}}
    elif act == "share":
        s["viewers"] = a["viewers"]
        return {"shelf": {**view(k, s), "viewers": a["viewers"]}}
    elif act == "back":
        s.update(state="紙へ戻した", reason=None)
    elif act == "switch" and not (s["state"] == "表" and (s["count"], s.get("digest")) == (a["count"], a["digest"])):     # 返事が届かず撃ち直した同じ控えは、成功を返す
        lines = sorted((f"{b['content']['stage']}\t{unicodedata.normalize('NFC', b['slug'])}\t"
                        + hashlib.sha256((b["content"]["requirements"] + b["content"]["now_text"]).encode()).hexdigest() + "\n").encode() for b in live)
        if s["state"] != "取り込み中":
            raise No("OPS_BOX_SHELF_STATE")
        if len(live) != a["count"] or hashlib.sha256(b"".join(lines)).hexdigest() != a["digest"]:
            s.update(state="止まった", reason="差")
            raise No("OPS_BOX_SHELF_MISMATCH")
        s.update(state="表", count=a["count"], digest=a["digest"], at="2000-01-0%dT00:00:00.000Z" % (list(shelves).index(k) + 1))
    return {"shelf": view(k, s)}


KEYS = {"list_boxes": ((), ("box", "shelf", "export", "stage", "state", "limit", "cursor", "versions", "ids")),
        "open_box": (("shelf", "slug", "title", "paper_path", "seat"), ("content", "teban", "next", "reply_place", "requester", "import")),
        "write_box": (("box", "expect_version", "seat"), ("content", "to", "next", "reply_place", "title")),
        "hand_off": (("box", "expect_version", "to", "seat"), ("reply_place", "dispatch", "requester", "note")),
        "close_box": (("box", "expect_version", "state", "archive_path", "seat"), ("evidence", "formula"))}


def content_rules(db, a, shelf):
    c = a.get("content")
    if not c:
        return
    only(c, ("stage", "requirements", "now_text", "evidence_at"), (), "content")
    if c["stage"] not in ("紙", "箱", "紙のまま") or any(size(c[k]) > 500000 or "\0" in c[k] for k in ("requirements", "now_text")) or c["evidence_at"] == "":
        raise No("OPS_BOX_INVALID", "content")
    imp = a.get("import") or {}
    if c["stage"] == "紙のまま" and (c["requirements"] + c["now_text"] or c["evidence_at"] or a.get("teban") or a.get("to") or a.get("next") or a.get("reply_place")
                                     or imp.get("seat_id") or imp.get("state", "起案") != "起案"):
        raise No("OPS_BOX_INVALID", "紙のまま の行に中身が在る")
    if db.get("refuse") and db["refuse"] in c["requirements"] + c["now_text"]:
        raise No("OPS_BOX_INVALID", "この 1 件だけの決まり")
    # 社は空の本文を断らない。断られても器が動くように、本物より厳しい形で試す
    if c["stage"] != "紙のまま" and not imp and not (c["requirements"] + ("" if c["stage"] == "紙" else c["now_text"])).strip(JS_BLANK):
        raise No("OPS_BOX_INVALID", f"{c['stage']}の本文が空")


def box_rules(db, tool, a):
    shelves, boxes = db["shelves"], db["boxes"]
    only(a, *KEYS[tool])
    seat = a.get("seat")
    if tool != "list_boxes" and not re.fullmatch(SEAT_RX, seat):
        raise No("OPS_BOX_INVALID", "seat")
    columns(a)
    show = lambda b: {"n": None, "closed_at": None, **{k: v for k, v in b.items() if k not in ("content", "evidence")}}
    writable = lambda k: owns(db, shelves[k]) and shelves[k]["state"] in ("取り込み中", "表")
    if tool == "list_boxes" and (a.get("versions") or "ids" in a) and (db.get("古い社") or a.get("versions") and set(a) - {"shelf", "versions", "state", "limit", "cursor"} or "ids" in a and (not a.get("export") or not 1 <= len(a["ids"]) <= 50)):
        raise No("OPS_BOX_INVALID", "versions・ids")
    if tool == "list_boxes" and "box" not in a:
        if "shelf" not in a or not 1 <= a.get("limit", 50) <= (2000 if a.get("versions") else 200) or not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", a.get("cursor", str(uuid.UUID(int=0)))):
            raise No("OPS_BOX_INVALID", "一覧の条件")
        if hidden(db, a["shelf"]):                        # 棚の口と違い、箱の口は「箱が無い」と同じ code で断る
            raise No("OPS_BOX_NOT_FOUND")
        body, limit = a.get("export"), a.get("limit", 50)
        db.setdefault("読んだ", []).append("軽い" if a.get("versions") else "名指し" if "ids" in a else "全部")
        # 紙のまま は、棚の全部を本文つきで引く時だけ。本文も段も求めない一覧には、受付も出ない
        out = lambda stage: False if a.get("versions") else stage == "紙のまま" and (not body or "stage" in a or db.get("紙のままを返さない")) or stage != a.get("stage", stage) or stage == "紙" and not body and "stage" not in a
        if db.get("間") and db["読んだ"][-1] == ("軽い" if db["読んだ"][0] == "全部" else "名指し"):      # この口の直前に、別の PC が書いた
            x = next(x for x in boxes if x["slug"] == "2000-01-02-b"); x["version"] += 1
            if db.pop("間") == "書き替え":
                x["content"]["now_text"] += "間の直し\n"
            else:
                x["state"] = "完了"
        rows = sorted((b for b in boxes if b["shelf"] == a["shelf"] and b["state"] in a.get("state", SHUT + OPEN if "ids" in a else OPEN) and b["id"] in a.get("ids", [b["id"]]) and not out(b["content"]["stage"]) and b["id"] > a.get("cursor", "")), key=lambda b: b["id"])
        page = rows[:limit]
        if a.get("versions"):
            return {"boxes": [{**{k: b[k] for k in ("id", "slug", "state", "version", "updated_at")}, "stage": b["content"]["stage"], "body_sha": hashlib.sha256((b["content"]["requirements"] + b["content"]["now_text"]).encode()).hexdigest()} for b in page],
                    "next_cursor": page[-1]["id"] if len(rows) > limit else None}
        db["本文を引いた"] = db.get("本文を引いた", 0) + (len(page) if body else 0)
        return {"boxes": [{**show(b), **({"stage": b["content"]["stage"], "content": b["content"]} if body else {})} for b in page], "next_cursor": page[-1]["id"] if len(rows) > limit else None}
    if tool == "open_box":
        k, slug, imp, c = a["shelf"], a["slug"], a.get("import"), a.get("content")
        if hidden(db, k):
            raise No("OPS_BOX_NOT_FOUND")
        if not writable(k):
            raise No("OPS_BOX_NOT_YOURS")
        content_rules(db, a, k)
        if not slug or size(slug) > 200 or not imp and (re.search(r"[:\s\ufeff/]", slug) or re.fullmatch(r"\d+", slug) or slug in (".", "..")):
            raise No("OPS_BOX_INVALID", "slug")
        nfc = lambda v: unicodedata.normalize("NFC", v)
        paper_at, box_at = f"00朝廷/{nfc(slug)[3:]}.md" if re.match("受付-.", slug) else None, f"08プロジェクト/{nfc(slug)}/status.md"
        if c and nfc(a["paper_path"]) not in {"紙": (paper_at,), "箱": (box_at,), "紙のまま": (paper_at, box_at)}[c["stage"]]:
            raise No("OPS_BOX_INVALID", "paper_path")
        if imp and shelves[k]["state"] != "取り込み中":
            raise No("OPS_BOX_IMPORT_CLOSED")
        if imp:
            only(imp, (), ("state", "seat_id", "dispatched_at"), "import")
        elif "requester" not in a:
            raise No("OPS_BOX_INVALID", "requester")
        who = a.get("requester")
        if who:
            only(who, ("kind", "seat_key", "seat_id"), (), "requester")
            if re.search(r":monster-[0-9a-f]{8}$|:schedule-[^:]+$|^routine:[^:]+$", who["seat_key"]) or not re.fullmatch(SEAT_RX, who["seat_id"]):
                raise No("OPS_BOX_INVALID", "requester")
        if db.get("替える") and db["替える"] in c["requirements"]:      # 社が文を替えて受けた
            c = {**c, "requirements": c["requirements"].replace(db["替える"], "替わった")}
        old = next((b for b in boxes if b["shelf"] == k and b["slug"] == slug), None)
        if old and not imp:
            raise No("OPS_BOX_DUPLICATE")
        b = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{k}:{slug}")), "shelf": k, "slug": slug, "title": a["title"], "paper_path": a["paper_path"], "version": 1, "state": "起案", "seat_id": None, "content": c,
             "teban": a.get("teban"), "next": a.get("next"), "reply_place": a.get("reply_place"), "requester": who, "dispatched_at": None, "created_at": "2000-02-01T00:00:00.000Z", "updated_at": "2000-02-02T00:00:00.000Z", **(imp or {})}
        if old:                                           # 取り込みは同じ名の行を丸ごと置き換える（中身が同じなら版も動かない）
            b.update(id=old["id"], version=old["version"])
            if b == old:
                return {"box": show(old), "notified": "なし", "replaced": "同じ"}
            old.clear(); old.update({**b, "version": b["version"] + 1})
            return {"box": show(old), "notified": "なし", "replaced": "置き換え"}
        boxes.append(b); shown = show(b)
        if db.get("間に書く") == slug:                    # 返した後に、別の席が書いた
            b.update(version=2, next="別の席の次")
        return {"box": shown, "notified": "なし", **({"replaced": "新"} if imp else {})}
    ref = a["box"].strip(JS_BLANK)
    if not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|[^:\s\ufeff/]+:[^:\s\ufeff]+", ref) or size(ref) > 241:
        raise No("OPS_BOX_INVALID", "box")
    b = next((b for b in boxes if ref in (b["id"], f"{b['shelf']}:{b['slug']}") and not hidden(db, b["shelf"])), None)
    if not b:
        raise No("OPS_BOX_NOT_FOUND")
    if tool == "list_boxes":
        db["本文を引いた"] = db.get("本文を引いた", 0) + bool(a.get("export"))
        return {"box": show(b), **({"content": b["content"]} if a.get("export") else {}), "events": []}
    if not writable(b["shelf"]):
        raise No("OPS_BOX_NOT_YOURS")
    was = b["content"]["stage"]
    if tool == "hand_off" and was == "紙のまま":
        raise No("OPS_BOX_INVALID", "この箱は紙のままです")
    if tool == "write_box":
        if not set(a) & {"content", "to", "next", "reply_place", "title"}:
            raise No("OPS_BOX_INVALID", "書く欄が 1 つも無い")
        content_rules(db, a, b["shelf"])
        if was == "紙のまま" and "content" not in a:
            raise No("OPS_BOX_INVALID", "この箱は紙のままです")
    if b["state"] not in OPEN:
        raise No("OPS_BOX_CLOSED")
    if a["expect_version"] != b["version"]:
        raise No("OPS_BOX_VERSION", {"current_version": b["version"], "written_by": None})
    t = b["teban"] or {}
    mine = b["seat_id"] in (None, seat) or t.get("who") == "席" and t.get("ref") == seat
    if tool == "write_box":
        if not mine:
            raise No("OPS_BOX_NOT_YOURS")
        now = a.get("content", b["content"])["stage"]
        if now != was:
            if now == "紙のまま":
                b.update(teban=None, next=None, reply_place=None)
            elif was != "紙のまま":
                raise No("OPS_BOX_INVALID", "受領は配車で行います")
            elif now == "紙" and (not re.match("受付-.", b["slug"]) or b["state"] != "起案"):
                raise No("OPS_BOX_INVALID", "紙 に替えられない")
        b.update({("teban" if k == "to" else k): a[k] for k in ("title", "to", "reply_place", "next", "content") if k in a})
    elif tool == "hand_off":
        if not mine and (not t or t.get("who") == "席"):
            raise No("OPS_BOX_NOT_YOURS")
        if "dispatch" in a:
            if b["state"] != "起案":
                raise No("OPS_BOX_DISPATCHED")
            b.update(state="実行中", seat_id=a["dispatch"]["seat_id"], dispatched_at="2000-02-02T00:00:00.000Z", content={**b["content"], "stage": "箱"})
        if not ("dispatch" in a and a["to"] is None and t.get("who") in ("主君", "先方")):      # 配車で手番を渡さなければ、主君・先方の番は残る
            b["teban"] = a["to"]
        b.update({k: a[k] for k in ("reply_place",) if k in a})
    elif tool == "close_box":
        proof, how = a.get("evidence", "").strip(JS_BLANK), a.get("formula", "").strip(JS_BLANK)
        if not proof or not how or size(proof) > 20000 or size(how) > 2000 or a["state"] not in ("完了", "吸収済"):
            raise No("OPS_BOX_INVALID", "evidence・formula")
        if b["seat_id"] != seat and not (was == "紙のまま" and b["seat_id"] is None):
            raise No("OPS_BOX_NOT_YOURS")
        if b["teban"]:
            raise No("OPS_BOX_INVALID", "手番が空でない")
        b.update(state=a["state"], evidence=proof, paper_path=a["archive_path"])
    b["version"] += 1
    return {"box": show(b), "notified": "なし"}


# ================================================================ 検体の本陣
def paper(title, state="実行中", body="本文\n"):
    return f"---\ntitle: {title}\nstate: {state}\n手番: \nowner: 検体\nresume: \nnext: \nabsorb: なし\ndue: \ntmp_ttl: \nupdated: 2000-01-01\n---\n{body}"


class Hon:
    """1 つの PC の本陣。clone＝もう 1 台の PC（同じ表・別の写し）。bare＝まっさらな PC（同じ表・控えも紙も無い新しい本陣）"""

    def __init__(self, t, name="a", clone=None, depth=None, bare=False):
        self.hj, self.t = os.path.join(t, name, "本陣"), t
        self.os = os.path.join(self.hj, "検体OS")
        self.table = os.path.join(t, "table.json")
        stub = os.path.join(t, "stub.py")
        if not clone and not bare:
            os.makedirs(t, exist_ok=True)
            with open(self.table, "w") as f:
                json.dump({"calls": [], "shelves": {}, "boxes": []}, f)
            with open(stub, "w", encoding="utf-8") as f:
                f.write(f"import sys\nsys.path.insert(0, {HERE!r})\nsys.dont_write_bytecode = True\nimport test_honjin_boxes\ntest_honjin_boxes.fake()\n")
        self.env = {**os.environ, "BL_MCP_STUB": stub, "FAKE_TABLE": self.table, "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": os.path.join(t, "gitconfig"), **{f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "k"), ("EMAIL", "k@example.invalid"))}}
        for k in [k for k in self.env if k in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "TMUX", "TMUX_PANE") or k.startswith("CLAUDE")]:
            self.env.pop(k)
        self.env.update(CLAUDECODE="1", CLAUDE_CODE_ENTRYPOINT="cli", CLAUDE_CODE_SESSION_ATTENDED="1", TZ="JST-9")      # 人と話している席・日本の PC
        if bare:                                          # 空の HOME と別の機体の名
            home = os.path.join(t, name, "home"); os.makedirs(home)
            self.env.update(HOME=home, USERPROFILE=home, HOSTNAME=name, COMPUTERNAME=name)
        if clone:
            os.makedirs(os.path.dirname(self.hj))
            src = ["--depth", str(depth), "file://" + clone.hj.replace(os.sep, "/")] if depth else [clone.hj]
            self.git("clone", "-q", *src, self.hj, cwd=t)
        else:
            os.makedirs(self.hj)
            self.git("init", "-q")
            self.put(".gitignore", "検体OS/\nscripts\n**/一時ファイル/\n")
        if not clone and not bare:
            self.put("00朝廷/問い合わせ の件.md", "# 件\n受付の本文\n")
            self.put("00朝廷/2000.md", "数字だけの名前\n")
            self.put("08プロジェクト/2000-01-01-が/status.md", paper("濁点の箱 🔬"))
            self.put("08プロジェクト/2000-01-02-b/status.md", paper("b", "起案"))
            self.put("08プロジェクト/2000-01-02-b/証跡/x.md", "証跡は紙のまま\n")
        shutil.copytree(HERE, os.path.join(self.os, "scripts"), ignore=shutil.ignore_patterns("__pycache__", "kit"))
        hook = os.path.join(self.os, "scripts", "git-hooks", "pre-commit")
        if not os.path.exists(hook):                      # 器の正本では pre-commit は make-kit.sh が書き下ろす
            with open(os.path.join(HERE, "make-kit.sh"), encoding="utf-8") as f:
                text = re.search(r"git-hooks/pre-commit\" <<'SH'\n(.*?\n)SH\n", f.read(), re.S).group(1)
            with open(hook, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            os.chmod(hook, 0o755)
        os.symlink(os.path.join("検体OS", "scripts"), os.path.join(self.hj, "scripts"))
        self.git("config", "core.hooksPath", "scripts/git-hooks")
        self.git("config", "gc.auto", "0"); self.git("config", "maintenance.auto", "false")      # 保存の後に git が裏で片付けると、.git の中を前後で比べる試しが揺れる
        if not clone:
            p = self.git("add", ".gitignore") and self.git("commit", "-q", "-m", "最初") if bare else self.save("最初")
            assert p.returncode == 0, p.err

    def git(self, *a, cwd=None, check=True):
        p = subprocess.run(["git", "-c", "core.quotepath=false", *a], cwd=cwd or self.hj, env=self.env, capture_output=True)
        p.out, p.err = p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
        assert not check or p.returncode == 0, p.err
        return p

    def path(self, rel):
        return os.path.join(self.hj, *rel.split("/"))

    def put(self, rel, text):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), "wb") as f:
            f.write(text.encode("utf-8") if isinstance(text, str) else text)

    def get(self, rel):
        with open(self.path(rel), "rb") as f:
            return f.read().decode("utf-8")

    def save(self, msg="保存"):
        self.git("add", "--", *[x for x in (".gitignore", "00朝廷", "08プロジェクト", "09アーカイブ") if os.path.exists(self.path(x))])
        return self.git("commit", "-q", "-m", msg, check=False)

    def gate(self):
        """表へ書く門だけを撃つ（ほかの門は別の試しが見る）"""
        self.git("add", "--", "00朝廷", "08プロジェクト")
        p = subprocess.run(["sh", "scripts/git-hooks/pre-commit-box-table.sh"], cwd=self.hj, env=self.env, capture_output=True)
        p.err = p.stderr.decode("utf-8", "replace")
        return p

    def day(self, value):
        """この PC の今日を value にする（器に日付の抜け道は作らない＝python の起動の時に datetime.date だけを差し替える。機体の時計は動かさない）"""
        d, was = os.path.join(self.t, "日付"), os.environ.get("PYTHONPATH", ""); os.makedirs(d, exist_ok=True)
        more = next((p for p in (os.path.join(x, "sitecustomize.py") for x in was.split(os.pathsep) if x) if os.path.isfile(p)), None)      # 試しの側がもう差し替えを置いていれば、それも効かせる
        with open(os.path.join(d, "sitecustomize.py"), "w", encoding="utf-8") as f:
            f.write("import datetime, os\nclass date(datetime.date):\n    @classmethod\n    def today(cls):\n        return cls.fromisoformat(os.environ['KIT_TEST_DAY'])\n"
                    "if os.environ.get('KIT_TEST_DAY'):\n    datetime.date = date\n" + (f"exec(open({more!r}, encoding='utf-8').read())\n" if more else ""))
        self.env.update(PYTHONPATH=os.pathsep.join(x for x in (d, was) if x), KIT_TEST_DAY=str(value))

    def note(self, **k):
        """手元の控え。k を渡すと書き替える（None は消す）"""
        p = self.path(".git/honjin-boxes.json"); d = {}
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        if k:
            d = {a: b for a, b in {**d, **k}.items() if b is not None}
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f)
        return d

    HEADLESS = {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli", "CLAUDE_CODE_SESSION_ATTENDED": "0"}

    def papers(self):
        """箱と受付の本文 1 本ずつの指紋"""
        return {k: hashlib.sha256(v).hexdigest() for k, v in self.bytes().items() if os.sep + "証跡" + os.sep not in k and not k.endswith(".json")}

    def agree(self):
        """案内を見せて、人が返事をした"""
        self.tool("after-refresh", default="自動"); p = self.tool("boxes-told"); assert p.returncode == 0, p.out

    def tool(self, *a, default=None, env=None):
        """本物の使い方と同じく scripts/ の道具を撃つ。default＝既定の値を替えて撃つ"""
        sc = os.path.join(self.os, "scripts")
        cmd = [sys.executable, os.path.join(sc, "honjin.py"), a[0], self.hj, *a[1:]]
        if a[0] == "after-refresh":
            cmd = [sys.executable, "-c", f"import sys; sys.path.insert(0, {sc!r}); import honjin_boxes as b; b.BOXES_MOVE_DEFAULT = {default!r}; sys.exit(b.main(['after-refresh', {self.hj!r}]))"]
        p = subprocess.run(cmd, env={**self.env, **(env or {})}, capture_output=True)
        p.out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
        return p

    def db(self, **k):
        with open(self.table, encoding="utf-8") as f:
            d = json.load(f)
        if k:
            d.update(k)
            with open(self.table, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
        return d

    def live(self):
        """開いている行を紙の形に組み直した文（組み直しは道具の物を使う。紙と 1 バイトも違わない事は各試しが見る）"""
        return {b["slug"]: Table._row(b, b["content"]).get("text", "") for b in self.db()["boxes"] if b["state"] != "完了"}

    def bytes(self):
        out = {}
        for top in ("00朝廷", "08プロジェクト"):
            for d, _, fs in os.walk(self.path(top)):
                for f in fs:
                    with open(os.path.join(d, f), "rb") as h:
                        out[os.path.relpath(os.path.join(d, f), self.hj)] = h.read()
        return out

    @property
    def mark(self):
        p = self.path("08プロジェクト/.本文は社の表.json")
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def works(self, name="2000-02-01-新しい件"):
        """起票 → 受けて箱にする → 直す → 閉じる を、門を通した保存だけで一巡できるか"""
        steps = []
        self.put("00朝廷/新しい件.md", "件\n"); steps.append(self.save())
        os.makedirs(self.path("09アーカイブ/裁定"), exist_ok=True)
        os.replace(self.path("00朝廷/新しい件.md"), self.path("09アーカイブ/裁定/新しい件.md"))
        self.put(f"08プロジェクト/{name}/status.md", paper("新しい件", "起案")); steps.append(self.save())
        self.put(f"08プロジェクト/{name}/status.md", paper("新しい件", "実行中", "進めた\n")); steps.append(self.save())
        self.put(f"08プロジェクト/{name}/status.md", paper("新しい件", "実行中", "進めた\n").replace("手番: ", "手番: 席｜続きをする｜🔬 見た")); steps.append(self.save())
        os.makedirs(self.path("09アーカイブ/案件"), exist_ok=True)
        self.put(f"08プロジェクト/{name}/status.md", paper("新しい件", "完了", "終えた\n"))
        os.replace(self.path(f"08プロジェクト/{name}"), self.path(f"09アーカイブ/案件/{name}")); steps.append(self.save())
        for i, p in enumerate(steps):
            assert p.returncode == 0, f"{i + 1} 手目の保存が落ちた: {p.err}"


# ================================================================ 試し
def 選ぶまで移さない(t):
    h = Hon(t); before = h.bytes()
    for _ in range(2):
        p = h.tool("after-refresh", default="選んだ時だけ")
        assert p.returncode == 0 and "boxes-move" in p.out and "boxes-stay" in p.out, p.out
    assert h.bytes() == before and h.mark is None
    h.works()
    assert only_asked(h), "選んでいないのに、使えるかを見る以外の口を撃った"


only_asked = lambda h: set(h.db()["calls"]) == {"manage_shelf:status"}      # 使えるかを見ただけ（中身は何も送っていない）


def 使えない人には案内を出さない(t):
    """会社の道具を使えない間は、案内も「使えません」も出さず紙のまま。使えるようになった次の更新で、初めて案内を出す"""
    def one(i, kind, default):
        h = Hon(os.path.join(t, str(i))); before = h.bytes(); h.db(fault={"on": "manage_shelf:status", "kind": kind})
        for _ in range(2):
            p = h.tool("after-refresh", default=default); assert p.returncode == 0 and p.out == "" and h.mark is None and h.bytes() == before, f"{kind}: {p.out}"
        assert only_asked(h) and h.db()["shelves"] == {} and h.tool("boxes-told").returncode == 1
        n = len(h.db()["calls"]); h.put("00朝廷/使えない間.md", "x\n"); p = h.save(); assert p.returncode == 0 and p.err == "" and len(h.db()["calls"]) == n, f"{kind}: {p.err}"
        h.db(fault=None); p = h.tool("after-refresh", default=default); assert p.out.count("📦") == 1 and h.mark is None and only_asked(h), f"{kind}: {p.out}"
        if default == "自動":                             # 案内を出した後で使えなくなったら、まだ見ていない案内は下げる
            h.db(fault={"on": "manage_shelf:status", "kind": kind}); p = h.tool("after-refresh", default=default); assert p.out == "", p.out
            h.put("00朝廷/下げた後.md", "x\n"); p = h.save(); assert p.returncode == 0 and p.err == "", p.err
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        for f in [ex.submit(one, i, *a) for i, a in enumerate([(k, "自動") for k in ("席が無い", "道具が無い", "権限", "社が落ちた", "届かない")] + [("席が無い", "選んだ時だけ")])]:
            f.result()


def 自動は案内を見た次の更新で移す(t):
    h = Hon(t)
    for _ in range(2):                                    # 案内を出しただけでは、何回更新しても移らない
        p = h.tool("after-refresh", default="自動")
        assert all(w in p.out for w in ("boxes-stay", "文章だけ", "終わったプロジェクトの記録と", "技術的には保管場所に触れる", "同じ記録の続きから", "1 回お聞きします")) and h.mark is None and only_asked(h), p.out
    p = h.tool("boxes-told", env=h.HEADLESS); assert p.returncode == 1 and "何も記録していない" in p.out, p.out
    h.tool("after-refresh", default="自動"); assert h.mark is None
    assert h.tool("boxes-told").returncode == 0 and h.mark is None and only_asked(h)
    p = h.tool("after-refresh", default="自動")
    assert h.mark and h.mark["選び"] == "移す", p.out
    n = len(h.db()["calls"])
    h.tool("after-refresh", default="自動")
    assert len(h.db()["calls"]) == n, "移した後の更新で口を撃った"


DAY0 = datetime.date(2026, 12, 28)                         # 年をまたぐ日から数える
plus = lambda n: DAY0 + datetime.timedelta(days=n)


def 返事が無ければ期限の後の更新で移る(t):
    """期限は、初めて人の画面に出た日の 7 日後。期限の日は移らず、その次の日の更新から移る。文の日付は何回出しても同じ"""
    h = Hon(t); old = h.papers(); h.day(DAY0)
    up = lambda **k: h.tool("after-refresh", default="自動", **k)
    p = up(); assert "2027年1月4日を過ぎたあとの更新で移ります" in p.out and "2027年1月4日までに「移さない」と答えてください" in p.out and "{" not in p.out and h.note()["first"] == "2026-12-28", p.out
    for n in (1, 6, 7):                                   # 次の日の保存で 1 回だけ出る・期限の日まで移らない
        h.day(plus(n)); h.put("00朝廷/日ごと.md", f"{n}\n"); p = h.save(); assert p.returncode == 0 and p.err.count("1月4日までに") == 1, p.err
        h.put("00朝廷/日ごと.md", f"{n} の 2 回目\n"); assert h.save().err == ""
        p = up(); q = up(env=h.HEADLESS); assert "1月4日までに" in p.out and h.mark is None and h.note()["first"] == "2026-12-28" and only_asked(h) and h.db()["shelves"] == {}, (n, p.out, q.out)
    h.day(plus(8)); h.put("00朝廷/日ごと.md", "8\n"); p = h.save(); assert p.returncode == 0 and p.err == "" and h.mark is None, p.err      # 過ぎた日付は告げない・保存では移らない
    old = h.papers(); p = up(env=h.HEADLESS); assert h.mark and h.mark["選び"] == "移す" and h.papers() == old and len(h.live()) == len(old), p.out
    # 人が見ていない更新で移った＝次に人と話している席で 1 回だけ、移した事と戻し方を言う
    keep, h.env = h.env, {**h.env, **h.HEADLESS}; h.put("00朝廷/日ごと.md", "無人の保存\n"); p = h.save(); assert p.returncode == 0 and "移しました" not in p.err, p.err
    h.env = keep; h.put("00朝廷/日ごと.md", "人の保存\n"); p = h.save(); assert p.returncode == 0 and p.err.count("移しました") == 1 and "「パソコンに戻して」と頼んでください" in p.err and "人へそのまま" in p.err, p.err
    h.put("00朝廷/日ごと.md", "人の保存 2\n"); p = h.save(); assert p.returncode == 0 and p.err == "" and up().out == "", p.err
    # 人と話している席の更新で移ったら、その場で言って、後では繰り返さない
    b = Hon(os.path.join(t, "人の席")); b.day(DAY0); b.tool("after-refresh", default="自動"); b.day(plus(40)); p = b.tool("after-refresh", default="自動")
    assert b.mark and "移しました" in p.out and b.tool("after-refresh", default="自動").out == "" and "moved" not in b.note(), p.out
    # 伝える前に紙へ戻したら、移した知らせは出さない
    c = Hon(os.path.join(t, "戻した")); c.day(DAY0); c.tool("after-refresh", default="自動"); c.day(plus(8)); c.tool("after-refresh", default="自動", env=c.HEADLESS); assert c.note().get("moved")
    assert c.tool("boxes-back").returncode == 0 and "moved" not in c.note() and c.tool("after-refresh", default="自動").out == ""


# 会員への知らせの文の正。字を直す時は、ここと器の TEXT の両方を直す。〔〕の 1 文は、器の CAN_SHOW が空なら出ない
NEWS = """📦 プロジェクトの記録を、別のパソコンからも使えるようになります
   いま、本陣のプロジェクトと受付の記録は、お使いのパソコンの中だけにあります。これから、この記録の文章を「社」のあなたの会社の中に移します。パソコンを替えても、同じ記録の続きから使えます。
   ・移してよければ、することはありません。{day}を過ぎたあとの更新で移ります。「移してよい」とお返事をいただければ、次の更新で移ります。
   ・移したくない方は、{day}までに「移さない」と答えてください。今までどおり、パソコンの中だけで使えます。
   ・移るのは、いま動いているプロジェクトと受付の、文章だけです。終わったプロジェクトの記録と、画像や資料などのファイルは、パソコンに残ります。移せなかった記録があれば、名前を画面でお知らせします。
   ・見えるのは、ご本人だけです。社員の方にも見えません。〔見せたい方は、ご自分で選べます。〕
   ・あとから戻せます。「パソコンに戻して」と頼んでください。戻し終わったあとに、会社の中の分も消すかどうかを 1 回お聞きします。お返事がなければ、消さずに残します。消した場合も、保守用の予備にはおよそ 1 か月残り、そのあと自動で消えます。
   ・退会された場合は、会社の中の記録は 90 日で消えます。保守用の予備も、そのあとおよそ 1 か月で消えます。
   ・運営について。保管と保守は当社が行います。運営が記録の文章を読むための画面や道具はありません。保守のため、技術的には保管場所に触れることができます。
"""


def 案内の字は知らせの文の正と同じ(t):
    import honjin_boxes as b
    can = re.search("〔(.+?)〕", NEWS).group(1); assert b.CAN_SHOW in ("", can), b.CAN_SHOW
    news = NEWS.replace(f"〔{can}〕", b.CAN_SHOW).format(day="2027年1月4日"); about = news[news.index("   ・移るのは、"):]
    human = lambda out: out[out.index("📦"):out.index("   席へ:")].replace("\r\n", "\n")    # Windows の画面は \r\n
    h = Hon(os.path.join(t, "自動")); h.day(DAY0); p = h.tool("after-refresh", default="自動"); assert human(p.out) == news, p.out
    h = Hon(os.path.join(t, "選ぶ")); p = h.tool("after-refresh", default="選んだ時だけ"); q = human(p.out)
    assert q.endswith(about) and q.count("\n") == about.count("\n") + 1, p.out


def 席への指示は返事を3つに分ける(t):
    """はっきりした返事だけを撃つ。考える・あとで・質問では撃たない＝告げた期限より前に移さない"""
    h = Hon(t); h.day(DAY0); out = h.tool("after-refresh", default="自動").out; a, b, c = (next(x for x in out.splitlines() if x.strip().startswith(m)) for m in "①②③")
    assert "「移さない」と分かる返事" in a and "boxes-stay" in a and "boxes-told" not in a, a
    assert "「移してよい」と分かる返事" in b and "boxes-told" in b and "boxes-stay" not in b and "次の更新で移る" in b, b
    assert all(w in c for w in ("それ以外", "考える", "あとで", "質問", "返事が無い", "人が居ない席", "どちらも撃たない", "質問には答える", "1月4日 を過ぎたら、そのあとの更新で移る")) and "boxes-" not in c, c
    assert out.count("boxes-told") == 1 and out.count("boxes-stay") == 1, out


def 期限の前に断った人は何日たっても移らない(t):
    a = Hon(t); a.day(DAY0); a.tool("after-refresh", default="自動"); assert a.tool("boxes-stay").returncode == 0 and "first" not in a.note()
    for n in (7, 8, 9, 400):
        a.day(plus(n)); assert a.tool("after-refresh", default="自動").out == "" and a.mark["選び"] == "断る" and only_asked(a) and a.db()["shelves"] == {}


def 案内を1度も見ていない人は何日たっても移らない(t):
    """画面なしの席の更新だけの人は、数え始めない。初めて人の画面に出した日から数える"""
    b = Hon(t)
    for n in (0, 8, 9, 400):
        b.day(plus(n)); b.tool("after-refresh", default="自動", env=b.HEADLESS); assert b.mark is None and "first" not in b.note() and b.db()["shelves"] == {}
    p = b.tool("after-refresh", default="自動"); assert b.mark is None and b.note()["first"] == str(plus(400)) and f"{plus(407).month}月{plus(407).day}日までに" in p.out, p.out      # 数え始めは、初めて出した日
    b.day(plus(407)); b.tool("after-refresh", default="自動", env=b.HEADLESS); assert b.mark is None
    b.day(plus(408)); b.tool("after-refresh", default="自動", env=b.HEADLESS); assert b.mark["選び"] == "移す"


def 案内を下げたら数え直す(t):
    """社を使えなくなって案内を下げた後は、告げた日付が古いまま移さない"""
    h = Hon(t); up = lambda **k: h.tool("after-refresh", default="自動", **k)
    h.day(DAY0); up(); h.day(plus(5)); h.db(fault={"on": "manage_shelf:status", "kind": "権限"}); assert up().out == "" and "first" not in h.note() and "notice" not in h.note()
    h.day(plus(10)); h.db(fault=None); p = up(); assert h.mark is None and "1月14日までに" in p.out and h.note()["first"] == str(plus(10)), p.out
    h.day(plus(17)); up(env=h.HEADLESS); assert h.mark is None and h.db()["shelves"] == {}
    h.day(plus(18)); up(env=h.HEADLESS); assert h.mark["選び"] == "移す"


def 時計が戻った時と日付が壊れている時は移さない(t):
    up = lambda h, **k: h.tool("after-refresh", default="自動", **k); safe = lambda h: h.mark is None and h.db()["shelves"] == {} and only_asked(h)
    # 時計が戻った: 移さず、最初の日も動かさない。時計が直れば、告げた日付のとおり
    h = Hon(os.path.join(t, "戻った")); h.day(DAY0); up(h)
    for back in (plus(-3), "2000-01-01"):
        h.day(back); up(h); up(h, env=h.HEADLESS); h.put("00朝廷/x.md", f"{back}\n"); assert h.save().returncode == 0 and safe(h) and h.note()["first"] == str(DAY0), h.note()
    h.day(plus(7)); up(h); assert safe(h); h.day(plus(8)); up(h); assert h.mark
    # 時計が壊れている間に初めて案内を出す所だった: 日付を告げられないので出さない・数え始めない
    b = Hon(os.path.join(t, "壊れた時計")); b.day("2000-01-01"); p = up(b); assert "までに" not in p.out and "first" not in b.note(); b.day(DAY0); up(b); assert safe(b) and b.note()["first"] == str(DAY0)
    # 控えの日付が壊れている・古い器の控えで最初の日が無い: 次に案内が出た日から数える。先の日付なら、その日まで待つ
    c = Hon(os.path.join(t, "控え")); c.day(DAY0); up(c)
    for bad in ("", "x", 5, "1999-01-01", "2026-13-40", "9999-12-31", None):
        c.day(plus(30)); c.note(first=bad, shown=str(DAY0)); up(c, env=c.HEADLESS); assert safe(c), bad
        p = up(c); assert safe(c) and c.note()["first"] == str(plus(30)) and "2月3日までに" in p.out, (bad, p.out)
    c.note(first=str(plus(90))); up(c, env=c.HEADLESS); assert safe(c) and c.note()["first"] == str(plus(90))


def unattended(h):
    """人が見ていない席の環境: 画面なし・印の無い席・別の席や時計が tmux で起こした席・tmux に聞けない席"""
    envs = [h.HEADLESS, {"CLAUDECODE": ""}, {"CLAUDE_CODE_ENTRYPOINT": ""}]
    if os.name != "nt":
        for i, body in enumerate(("echo monster-1", "echo sched-1", "exit 1")):
            d = os.path.join(h.t, f"bin{i}"); os.makedirs(d)
            with open(os.path.join(d, "tmux"), "w") as f:
                f.write("#!/bin/sh\n" + body + "\n")
            os.chmod(os.path.join(d, "tmux"), 0o755)
            envs.append({"TMUX": "x", "PATH": d + os.pathsep + h.env["PATH"]})
    return envs


def 画面なしの更新では移らない(t):
    h = Hon(t); before = h.bytes()
    for e in unattended(h):
        for _ in range(3):
            p = h.tool("after-refresh", default="自動", env=e)
            assert p.returncode == 0 and "移していない" in p.out and "移さない」" not in p.out, p.out
        assert h.tool("boxes-told", env=e).returncode == 1
    assert h.mark is None and only_asked(h) and h.bytes() == before
    # 画面なしの保存では出さない。人と話している席の保存で 1 回出る（同じ日に 2 度は出さない）
    keep, h.env = h.env, {**h.env, **h.HEADLESS}
    h.put("00朝廷/1.md", "x\n"); p = h.save(); assert p.returncode == 0 and "移さない" not in p.err, p.err
    h.env = keep
    h.put("00朝廷/2.md", "x\n"); p = h.save(); assert p.returncode == 0 and "「移さない」と答えて" in p.err, p.err
    h.put("00朝廷/3.md", "x\n"); p = h.save(); assert p.returncode == 0 and p.err == "", p.err
    assert only_asked(h) and h.tool("boxes-told").returncode == 0
    h.tool("after-refresh", default="自動"); assert h.mark["選び"] == "移す"


def 古い器からの更新でも案内が先(t):
    """箱を移す道具が無い器 → 新しい器を 2 回続けて／間の版を 1 つ飛ばして。正規の手順の update --apply-tools と refresh の両方"""
    for i, (how, seen_env) in enumerate((("apply", {}), ("refresh", {}), ("apply", Hon.HEADLESS))):
        d = os.path.join(t, str(i)); h = Hon(d); sc = os.path.join(h.os, "scripts"); h.put(".claude/rules/主君.md", "# 主君 — 検体\n")
        kits = []
        for n in (1, 2, 3):                               # 新しい器の 3 つの版（道具の 1 行だけが違う）
            kits.append(os.path.join(d, f"kit{n}")); shutil.copytree(sc, os.path.join(kits[-1], "scripts"))
            with open(os.path.join(kits[-1], "scripts", "_mcp.py"), "a", encoding="utf-8") as f:
                f.write(f"# 版 {n}\n")
        for x in ("honjin_boxes.py", "test_honjin_boxes.py", "git-hooks/pre-commit-box-table.sh"):
            os.unlink(os.path.join(sc, *x.split("/")))
        hook = os.path.join(sc, "git-hooks", "pre-commit")
        with open(hook, encoding="utf-8") as f:
            text = "".join(l for l in f if "box-table" not in l)
        with open(hook, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        shutil.copytree(sc, os.path.join(d, "old")); shutil.copytree(os.path.join(d, "old"), os.path.join(sc, "kit", "scripts"))

        def up(kit, env={}):
            args = ["refresh", h.hj, kit] if how == "refresh" else ["update", h.hj, kit, "--apply-tools"]
            p = subprocess.run([sys.executable, os.path.join(kit, "scripts", "honjin.py"), *args], env={**h.env, **env}, capture_output=True)
            out = (p.stdout + p.stderr).decode("utf-8", "replace"); assert p.returncode == 0, out
            return out
        for kit in (kits[0], kits[0], kits[2]):           # 2 回続けて・1 つ飛ばして
            out = up(kit, seen_env); assert h.mark is None and only_asked(h), out
            assert (out.count("「移さない」と答えて") == 1) == (not seen_env), out
        if seen_env:
            continue
        assert h.tool("boxes-told").returncode == 0
        out = up(kits[1]); assert h.mark and h.mark["選び"] == "移す", out


def まっさらな別のPCで受け取る(t):
    h = Hon(t); h.put("08プロジェクト/2000-05-01-CRLF/status.md", paper("長い", body="行\n" * 3000 + "終わりに改行なし"))
    h.put("00朝廷/[印] *.md", "角かっこ\n") if os.name != "nt" else None; h.put("00朝廷/化けた.md", b"\xff\n")
    p = h.save(); assert p.returncode == 0, p.err
    old = h.papers(); assert h.tool("boxes-move").returncode == 0; shelf = h.mark["棚"]
    # PC が壊れた: 使えるのは会社の表だけ。新しい PC の自動の更新は、黙って 2 つ目の棚を作らない
    n = Hon(t, "新", bare=True); assert n.papers() == {}
    n.agree(); p = n.tool("after-refresh", default="自動"); assert "boxes-receive" in p.out and list(n.db()["shelves"]) == [shelf] and n.mark is None, p.out
    # 途中で落ちたら空のまま
    n.db(fault={"on": "list_boxes", "kind": "届かない"}); assert n.tool("boxes-receive").returncode == 1 and n.papers() == {} and n.mark is None; n.db(fault=None)
    p = n.tool("boxes-receive"); assert p.returncode == 0 and "1 件は、前のパソコンの紙だけ" in p.out, p.out
    want = {k: v for k, v in old.items() if "化けた" not in k}
    assert n.papers() == want and n.mark["棚"] == shelf and n.git("status", "--porcelain").out == "", "受け取った紙が違うか、保存されていない"
    # 続きから使える: 1 巡でき、前の PC が生きていれば同じ棚で受け取れる
    n.works(); r = "08プロジェクト/2000-01-01-が/status.md"
    n.put(r, paper("が", body="新しい PC で\n")); p = n.save(); assert p.returncode == 0 and n.live()["2000-01-01-が"].endswith("新しい PC で\n"), p.err
    assert h.tool("pull-boxes").returncode == 0 and h.get(r).endswith("新しい PC で\n")
    assert n.tool("boxes-receive").returncode == 1        # もう表に在る
    # 箱が在る本陣では混ぜない
    k = Hon(t, "使い始めた", bare=True); k.put("00朝廷/新.md", "x\n"); assert k.save().returncode == 0
    p = k.tool("boxes-receive"); assert p.returncode == 1 and "混ぜない" in p.out and k.mark is None and list(k.papers()) == [os.path.join("00朝廷", "新.md")], p.out
    # 棚が 2 つ以上なら選ばせる・人の棚は出さない
    assert k.tool("boxes-move").returncode == 0; two = k.mark["棚"]; d = k.db(); d["shelves"].update({"honjin-" + "a" * 16: {"state": "表", "other": True}, "honjin-" + "b" * 16: {"state": "紙へ戻した", "at": "読めない"}}); d["shelves"][two]["at"] = "2000-01-01T23:30:00.000Z"; k.db(shelves=d["shelves"])
    m = Hon(t, "選ぶ", bare=True); p = m.tool("boxes-receive")
    assert p.returncode == 1 and shelf in p.out and f"{two}  移した日 2000-01-02 08:30・" in p.out and f"{shelf}  移した日 2000-01-01 09:00・" in p.out and "移した日 不明・" in p.out and "a" * 16 not in p.out and p.out.count("パソコンに戻した日 2000-02-02 09:00") == 1 and "b" * 16 in p.out and m.papers() == {} and m.mark is None, p.out
    assert m.tool("boxes-receive", "honjin-" + "a" * 16).returncode == 1 and m.tool("boxes-receive", two).returncode == 0 and m.mark["棚"] == two and len(m.papers()) == 1


def 断ったら移さない(t):
    for d in ("自動", "選んだ時だけ"):
        h = Hon(os.path.join(t, d))
        h.tool("after-refresh", default=d); assert only_asked(h)
        before, n = h.bytes(), len(h.db()["calls"])
        assert h.tool("boxes-stay").returncode == 0
        for _ in range(3):
            p = h.tool("after-refresh", default=d)
            assert p.returncode == 0 and p.out == "", p.out
        after = h.bytes(); assert after.pop(os.path.join("08プロジェクト", ".本文は社の表.json")) and after == before
        h.works()
        assert len(h.db()["calls"]) == n, "断ったのに口を撃った"
    # 対照: 移した本陣で同じ一巡をすると、口は撃たれる
    h = Hon(os.path.join(t, "移した")); assert h.tool("boxes-move").returncode == 0
    n = len(h.db()["calls"]); h.works(); assert len(h.db()["calls"]) > n, "対照が成り立たない"


NEXT, LATER = "席へ: 紙を確かめて保存してから、もう一度 boxes-move で会社へ移す（やめるなら boxes-stay）", "次の更新のときにもう一度試す"      # 取り込みの後の次の手／待てば済む止まり方


def _落ちる(t, fault, reason, state="止まった"):
    for d in ("自動", "選んだ時だけ"):
        h = Hon(os.path.join(t, d)); before = h.bytes()
        if d == "自動":                                   # 使えた時に案内を見た人が、その後で落ちる＝理由を言う
            h.agree(); h.db(fault=fault); p = h.tool("after-refresh", default=d)
        else:
            h.db(fault=fault); p = h.tool("boxes-move"); assert p.returncode == 1
        assert "紙のまま" in p.out and p.out.count(LATER) == 1 and ("権限を付けてもらう" in p.out) == (fault["kind"] == "権限"), p.out
        assert h.mark is None and h.bytes() == before, "落ちたのに紙か印が変わった"
        got = list(h.db()["shelves"].values())
        assert [(s["state"], s.get("reason")) for s in got] == ([(state, reason)] if state else []), got
        n = len(h.db()["calls"]); h.works()
        assert len(h.db()["calls"]) == n, "紙のままの本陣の保存が口を撃った"
        # 直った後の更新でもう一度試し、増えずに移る（works で 1 巡した後＝中身も変わっている）
        h.db(fault=None); p = h.tool("after-refresh", default=d)
        assert h.mark and len(h.live()) == 4 and len(h.db()["boxes"]) == 4, p.out


def 差で落ちる(t): _落ちる(t, {"on": "open_box", "kind": "化ける", "skip": 2}, "差")
def 途中で切れる(t): _落ちる(t, {"on": "open_box", "kind": "届かない", "skip": 2}, "途中で切れた")
def 社へ届かない(t): _落ちる(t, {"on": "manage_shelf:status", "kind": "届かない"}, None, None)
def 権限なし(t): _落ちる(t, {"on": "manage_shelf:status", "kind": "権限"}, "権限なし")


def 待っても進まない止まり方は次の更新と言わない(t):
    h = Hon(t); h.put("00朝廷/b の件.md", "受付の文\n"); h.save(); assert h.tool("boxes-move").returncode == 0 and h.tool("boxes-back").returncode == 0
    db, seen = json.dumps(h.db()), h.path(".git/honjin-boxes-seen.json"); keep = open(seen, encoding="utf-8").read(); before = h.papers()
    def 持ち主(d): next(iter(d["shelves"].values()))["other"] = True
    def 名(d): next(x for x in d["boxes"] if x["slug"].startswith("受付-"))["slug"] = "名-1"
    def 控え(d): open(seen, "w", encoding="utf-8").write("{")
    d = json.loads(db); 名(d); h.db(**d); p = h.tool("boxes-move")      # 名の読めない 1 行は、飛ばして残りを移す
    assert p.returncode == 0 and "飛ばした: 名-1" in p.out and "名前が読めない" in p.out and h.papers() == before, p.out
    assert h.tool("boxes-back").returncode == 0; h.db(**json.loads(db)); open(seen, "w", encoding="utf-8").write(keep)
    for hurt, say in ((持ち主, "持ち主ではない"), (控え, "壊れている")):
        d = json.loads(db); hurt(d); h.db(**d); p = h.tool("boxes-move")
        assert p.returncode == 1 and say in p.out and LATER not in p.out and h.papers() == before, p.out
        h.db(**json.loads(db)); open(seen, "w", encoding="utf-8").write(keep)


def 次の更新で試すと言うのは本当に試す本陣だけ(t):
    """戻した・移さないと決めた本陣では、器の更新は何もしない＝自分で撃つ手を言う"""
    for i, (kind, later) in enumerate((("届かない", "あとで、もう一度 boxes-move を撃つ"), ("権限", "権限を付けてもらった後に、もう一度 boxes-move を撃つ"))):
        fault = {"on": "manage_shelf:status", "kind": kind}
        for how in ("初めて", "戻した", "移さない"):
            h = Hon(os.path.join(t, str(i), how))
            if how == "戻した":
                assert h.tool("boxes-move").returncode == 0 and h.tool("boxes-back").returncode == 0
            elif how == "移さない":
                assert h.tool("boxes-stay").returncode == 0
            h.db(fault=fault); p = h.tool("boxes-move"); h.db(fault=None); first = how == "初めて"
            assert p.returncode == 1 and (LATER in p.out) == first and (later in p.out) != first, p.out
            q = h.tool("after-refresh", default="自動"); assert q.returncode == 0 and (h.mark.get("選び") == "移す") == first and (q.out == "") != first, q.out


def まだ開いていない(t):
    """社が会員に開く前: 使えるかの見立て（status）は通り、begin で初めて断られる。紙も控えも前のまま＝次の更新が勝手に続きをしない"""
    def one(d):
        h = Hon(os.path.join(t, d)); before, head = h.bytes(), h.git("rev-parse", "HEAD").out
        h.db(fault={"on": "manage_shelf:begin", "kind": "まだ開いていない"})
        note = lambda: json.load(open(h.path(".git/honjin-boxes.json"), encoding="utf-8")) if os.path.exists(h.path(".git/honjin-boxes.json")) else {}
        if d == "自動":
            h.agree(); assert note().get("seen"), "対照: 案内を見た控えが在る"
            p = h.tool("after-refresh", default=d)
        else:
            p = h.tool("boxes-move"); assert p.returncode == 1
        assert "まだ使えない" in p.out and "次の更新のときに" not in p.out, p.out
        same = lambda: h.mark is None and h.bytes() == before and h.git("rev-parse", "HEAD").out == head and h.git("status", "--porcelain").out == ""
        assert same() and note() == {} and h.db()["shelves"] == {} and h.db()["boxes"] == [], (note(), h.db()["shelves"])
        assert set(h.db()["calls"]) == {"manage_shelf:status", "manage_shelf:begin"}, h.db()["calls"]
        n = h.db()["calls"].count("manage_shelf:begin")
        for _ in range(2):
            h.tool("after-refresh", default=d); assert same() and h.db()["calls"].count("manage_shelf:begin") == n, "頼まれていないのに、もう一度移そうとした"
        h.works(); h.db(fault=None); p = h.tool("boxes-move"); assert p.returncode == 0 and h.mark and len(h.live()) == 4, p.out
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        list(ex.map(one, ("自動", "選んだ時だけ")))


def 権限と不調を言い分ける(t):
    """移した後に: 権限を外された人には「オーナーに頼む」を言い、社の不調は「届かない」と言う。どちらも保存を止め、紙の直しは残る"""
    h = Hon(t); assert h.tool("boxes-move").returncode == 0
    edit, new = "08プロジェクト/2000-01-02-b/status.md", "00朝廷/足した件.md"
    for i, (on, kind) in enumerate((on, k) for on in ("open_box", "manage_shelf:status", "list_boxes", "write_box") for k in ("権限", "社が落ちた", "届かない")):
        if i == 3:
            h.db(fault=None); assert h.save().returncode == 0 and h.live()["受付-足した件"] == "足した 2\n"
        h.put(*((new, f"足した {i}\n") if on == "open_box" else (edit, paper("b", "起案", f"直した {i}\n")))); was = h.bytes()
        rows = h.db(fault={"on": on, "kind": kind})["boxes"]; p = h.gate()
        assert p.returncode != 0 and ("オーナー" in p.err) == (kind == "権限") and ("届かない" in p.err) == (kind != "権限") and h.bytes() == was and h.db()["boxes"] == rows, f"{on}・{kind}: {p.err}"
    h.db(fault=None); p = h.save(); assert p.returncode == 0 and h.live()["2000-01-02-b"].endswith("直した 11\n"), p.err


def 端の字と長い証跡(t):
    """社が落とす字（U+FEFF）で終わる欄の紙は、その 1 件だけ紙に残る（全部を止めない）。絵文字だけの長い箱も閉じられる（社の字数は絵文字を 2 と数える）"""
    h = Hon(t); name = "2000-05-01-長い"
    h.put("08プロジェクト/2000-05-02-端/status.md", paper("端").replace("next: ", "next: 続き\ufeff")); long = paper("長い", body="🔬" * 15000 + "\n"); h.put(f"08プロジェクト/{name}/status.md", long)
    assert h.save().returncode == 0; before = h.bytes(); p = h.tool("boxes-move")
    assert p.returncode == 0 and "一致 5 件・違い 0 件・紙に残した 1 件" in p.out and _stage(h, "2000-05-02-端") == ["紙のまま"], p.out
    after = h.bytes(); after.pop(os.path.join("08プロジェクト", ".本文は社の表.json")); assert after == before
    os.makedirs(h.path("09アーカイブ/案件")); os.replace(h.path(f"08プロジェクト/{name}"), h.path(f"09アーカイブ/案件/{name}")); p = h.save()
    b = next(b for b in h.db()["boxes"] if b["slug"] == name); assert p.returncode == 0 and b["state"] == "完了" and len(b["evidence"]) > 9000, p.err


def 戻した後にパソコンを失くしても取り出せる(t):
    """紙へ戻した後に PC を失くした人が、会社に残っている分を新しい PC へ紙で書き出せる。正本は紙のままで、会社の側は 1 字も変わらない"""
    a = Hon(t); assert a.tool("boxes-move").returncode == 0; a.works(); shelf = a.mark["棚"]; assert a.tool("boxes-back").returncode == 0; old = a.papers()
    box = lambda h: ({k: v for k, v in h.db()["shelves"].items()}, h.db()["boxes"]); was = box(a)
    n = Hon(t, "新", bare=True); mine = {"00朝廷/新しく書いた.md": "新しい PC で書いた\n", "09アーカイブ/裁定/新しい件.md": "同じ名の別の紙\n"}
    for k, v in mine.items():
        n.put(k, v)
    assert n.save().returncode == 0
    n.agree(); p = n.tool("after-refresh", default="自動"); assert "boxes-receive" in p.out and n.mark is None and box(n) == was, p.out      # 黙って 2 つ目の棚を作らない
    # 1 つだけでも、名と戻した日を見せて選んでもらう。前のパソコンの方が新しいかもしれない事を言う
    p = n.tool("boxes-receive"); assert p.returncode == 1 and shelf in p.out and "パソコンに戻した日 2000-02-02 09:00" in p.out and "戻した日より後の直しは入っていません" in p.out and n.mark is None, p.out
    # 途中で切れたら元のまま
    before = n.bytes(); n.db(fault={"on": "list_boxes", "kind": "届かない", "skip": 1}); assert n.tool("boxes-receive", shelf).returncode == 1 and n.bytes() == before and n.mark is None; n.db(fault=None)
    # 名前が同じで文の違う紙が在れば、1 字も変えずに止まって名前を出す
    n.put("00朝廷/2000.md", "別の文\n"); p = n.tool("boxes-receive", shelf); assert p.returncode == 1 and "00朝廷/2000.md" in p.out and n.get("00朝廷/2000.md") == "別の文\n" and n.mark is None and len(n.papers()) == 2, p.out
    os.unlink(n.path("00朝廷/2000.md")); p = n.tool("boxes-receive", shelf); assert p.returncode == 0 and "このパソコンに書き出しました" in p.out and "会社の中に残っています" in p.out and ASK not in p.out, p.out
    key = os.path.join("00朝廷", "新しく書いた.md"); got = n.papers(); assert got.pop(key) == hashlib.sha256(mine["00朝廷/新しく書いた.md"].encode()).hexdigest() and got == old, (sorted(set(got) ^ set(old)), [k for k in got if got[k] != old.get(k)])
    assert n.get("09アーカイブ/裁定/新しい件.md") == "同じ名の別の紙\n" and n.get("09アーカイブ/裁定/新しい件（会社の中の分）.md") == "件\n" and "終えた" in n.get("09アーカイブ/案件/2000-02-01-新しい件/status.md")
    assert n.git("status", "--porcelain").out == "" and box(n) == was and n.mark["棚"] == shelf and n.mark["選び"] != "移す", n.mark
    # この先は紙だけで続けられ、会社の中の分も消せる。見せてもらっている棚は選べない
    calls = len(n.db()["calls"]); n.put("08プロジェクト/2000-01-02-b/status.md", paper("b", body="紙で続ける\n")); assert n.save().returncode == 0 and len(n.db()["calls"]) == calls and box(n) == was
    d = n.db(); d["shelves"]["honjin-" + "a" * 16] = {"state": "紙へ戻した", "other": True, "viewers": [d["who"]]}; n.db(**d)
    m = Hon(t, "ほか", bare=True); p = m.tool("boxes-receive"); assert "a" * 16 not in p.out and m.tool("boxes-receive", "honjin-" + "a" * 16).returncode == 1 and m.papers() == {}, p.out
    p = n.tool("boxes-erase"); assert ASK in p.out, p.out
    assert n.tool("boxes-erase", WORD(p)).returncode == 0 and n.db()["boxes"] == []


def 門を通らない保存の文を控えに残す(t):
    """会社へ書いた事の無い文を、最新の写しで置き換える時は、置き換える前の紙を控えに置いて道を言う"""
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; r = "08プロジェクト/2000-01-01-が/status.md"; text = paper("が", body="門を通らずに保存した\n")
    h.put(r, text); h.git("add", "--", "08プロジェクト"); h.git("commit", "-q", "--no-verify", "-m", "x"); p = h.tool("pull-boxes")
    kept = re.findall(r"置き換える前の紙を残した: (.+)", p.out); assert p.returncode == 0 and len(kept) == 1 and "写す前-" in kept[0] and h.get(r) == paper("濁点の箱 🔬"), p.out
    with open(kept[0].strip(), encoding="utf-8", newline="") as f:
        assert f.read().replace("\r\n", "\n") == text
    assert "11一時ファイル" not in h.git("status", "--porcelain").out
    # 会社へ書いてある文を新しくするだけの時は、控えも 1 行も出さない
    b = Hon(t, "b", bare=True); assert b.tool("boxes-receive").returncode == 0; b.put(r, paper("が", body="2 台目で直した\n")); assert b.save().returncode == 0
    h.git("add", "--", "08プロジェクト"); h.git("commit", "-q", "--no-verify", "-m", "y"); p = h.tool("pull-boxes"); assert p.returncode == 0 and "残した" not in p.out and h.get(r).endswith("2 台目で直した\n"), p.out


def _片付ける(h, name, text=None, desk=False, to=None):
    """箱か受付を（書き終えて）片付ける所へ動かす。まだ保存しない"""
    old, new = (f"00朝廷/{name}.md", f"09アーカイブ/裁定/{to or name}.md") if desk else (f"08プロジェクト/{name}", f"09アーカイブ/案件/{to or name}")
    if text is not None:
        h.put(old if desk else old + "/status.md", text)
    os.makedirs(os.path.dirname(h.path(new)), exist_ok=True); os.replace(h.path(old), h.path(new))


def _行(h, slug): return next(b for b in h.db()["boxes"] if b["slug"] == slug)


def 書き終えと閉じるを一度に保存する(t):
    """終わりの文が会社の本文に在る＝終えた PC が無くなっても、別の PC に終わりの文が書き出される"""
    a = Hon(t); assert a.tool("boxes-move").returncode == 0; b = Hon(t, "b", bare=True); assert b.tool("boxes-receive").returncode == 0
    end = {"2000-01-01-が": paper("が 改", "完了", "字" * 30000 + "終わりの文\n").replace("next: ", "next: 後の手").replace("手番: ", "手番: 席｜続き｜🔬 見た"), "2000-01-02-b": paper("b", "完了", "b の終わり\n")}
    for name, text in end.items():
        _片付ける(a, name, text)
    _片付ける(a, "2000", "件の終わり\n", desk=True); p = a.save(); assert p.returncode == 0, p.err
    row = _行(a, "2000-01-01-が"); assert row["state"] == "完了" and row["content"]["now_text"].endswith("終わりの文\n") and (row["title"], row["next"], row["teban"]) == ("が 改", "後の手", None), row["title"]
    assert _行(a, "2000-01-02-b")["content"]["now_text"].endswith("b の終わり\n") and _行(a, "受付-%32000")["content"]["requirements"] == "件の終わり\n"
    # 2 台目: 開いたままの紙が在る間は、移し直しを勧めない。案内のとおり紙を片付けると、終わりの文が書き出されて消せる
    p = b.tool("boxes-back"); assert p.returncode == 0 and ASK not in p.out and "終わっている分は" in p.out and "09アーカイブ へ片付けて（同じ名前が在れば別の名前で）" in p.out and "もう一度 boxes-move" not in p.out, p.out
    for name in end:
        _片付ける(b, name, to=name + "（前の紙）")
    _片付ける(b, "2000", desk=True, to="2000（前の紙）"); assert b.save().returncode == 0; n = len(b.db()["boxes"]); p = b.tool("boxes-back"); assert p.returncode == 0 and ASK in p.out and len(b.db()["boxes"]) == n, p.out
    for name, text in end.items():
        assert any(open(os.path.join(d, "status.md"), encoding="utf-8", newline="").read().replace("\r\n", "\n") == text.replace("席｜続き｜🔬 見た", "") for d, _, fs in os.walk(b.path("09アーカイブ")) if "status.md" in fs), name
    assert b.tool("boxes-erase", WORD(p)).returncode == 0 and b.db()["boxes"] == []


def 終わりの文を書けなければ閉じない(t):
    """書く・閉じる のどこで切れても、開いたまま残り、次の保存が続きから済ませる。別の PC が先に直していれば、ぶつかりとして止まる"""
    def one(i, on, kind, desk):
        h = Hon(os.path.join(t, str(i))); name, slug = ("2000", "受付-%32000") if desk else ("2000-01-02-b", "2000-01-02-b")
        assert h.tool("boxes-move").returncode == 0; was = _行(h, slug)["content"]; part = "requirements" if desk else "now_text"
        _片付ける(h, name, "終わり\n" if desk else paper("b", "完了", "終わり\n"), desk); h.db(fault={"on": on, "kind": kind}); p = h.save(); row = _行(h, slug)
        assert p.returncode != 0 and "書けていない" in p.err and (on == "close_box" and kind != "届かない" or row["state"] in ("起案", "実行中")), f"{on} {kind}: {p.err}"
        assert (row["content"] == was) == (on == "write_box" and kind != "返事だけ消える"), f"{on} {kind}"
        h.db(fault=None)
        if on == "close_box" and kind == "届かない":      # 閉じる手だけが切れた後に、片付けた紙をもう 1 度直した
            rel = "09アーカイブ/裁定/2000.md" if desk else f"09アーカイブ/案件/{name}/status.md"; h.put(rel, h.get(rel) + "直し\n")
        p = h.save(); row = _行(h, slug); assert p.returncode == 0 and row["state"] == "完了", f"{on} {kind} {desk}: {p.err}"
        assert row["content"][part].endswith("終わり\n直し\n" if on == "close_box" and kind == "届かない" else "終わり\n"), f"{on} {kind} {desk}: {p.err}"
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        for f in [ex.submit(one, i, *x) for i, x in enumerate((w, k, d) for w, k in (("write_box", "届かない"), ("write_box", "返事だけ消える"), ("write_box", "権限"), ("close_box", "届かない"), ("close_box", "返事だけ消える")) for d in (False, True))]:
            f.result()
    a = Hon(os.path.join(t, "x")); assert a.tool("boxes-move").returncode == 0; b = Hon(os.path.join(t, "x"), "b", clone=a); r = "08プロジェクト/2000-01-02-b/status.md"
    b.put(r, paper("b", body="別の PC が先\n")); assert b.save().returncode == 0; rows = a.db()["boxes"]
    _片付ける(a, "2000-01-02-b", paper("b", "完了", "終わり\n")); p = a.save(); assert p.returncode != 0 and "会社の表の方が新しい" in p.err and a.db()["boxes"] == rows, p.err


def 似た名前を一緒に閉じる(t):
    """閉じる箱の文は、同じ名の紙からだけ拾う（似た名の箱・箱の中の別の紙・同じ語を名に持つ受付・墓標を混ぜない）"""
    h = Hon(t); names = ["2000-01-01-件", "2000-01-01-件-続き", "2000-01-01-件-続き-2", "01-件", "2000-01-01-案内", "2000-01-01-墓標", "2000-01-01-消す"]
    for n in names:
        h.put(f"08プロジェクト/{n}/status.md", paper(n, body="始め\n"))
    h.put("08プロジェクト/2000-01-01-案内/README.md", "別の紙\n"); h.put("08プロジェクト/2000-01-01-案内/2000-01-01-件/README.md", "別の紙\n"); h.put("00朝廷/件.md", "始め\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
    for n in names[:5]:
        _片付ける(h, n, paper(n, "完了", f"{n} の終わり\n"))
    _片付ける(h, "件", "受付の終わり\n", desk=True); h.put("09アーカイブ/案件/件.md", "別の箱の墓標\n")
    shutil.rmtree(h.path("08プロジェクト/2000-01-01-墓標")); h.put("09アーカイブ/案件/2000-01-01-墓標.md", "墓標の文\n"); shutil.rmtree(h.path("08プロジェクト/2000-01-01-消す"))
    p = h.save(); assert p.returncode == 0, p.err
    for n in names:
        b = _行(h, n); end = f"{n} の終わり\n" if n in names[:5] else "始め\n"; assert b["state"] == "完了" and b["content"]["now_text"].endswith("\n---\n" + end), (n, b["content"]["now_text"][-60:])
    assert _行(h, "受付-件")["content"]["requirements"] == "受付の終わり\n" and _行(h, "2000-01-01-墓標")["evidence"] == "墓標の文"
    # 同じ名の紙が 2 つ: 文が違えば 1 件も書かずに止まり、道を並べる。同じ文なら閉じる
    end = paper("が", "完了", "終わり\n"); _片付ける(h, "2000-01-01-が", end); two = "09アーカイブ/外した/2000-01-01-が/status.md"; h.put(two, paper("が", "完了", "別の終わり\n")); h.put("00朝廷/足す.md", "足す\n")
    rows = h.db()["boxes"]; p = h.save(); assert p.returncode != 0 and "文の違う紙が 2 つ" in p.err and two in p.err and "09アーカイブ/案件/2000-01-01-が/status.md" in p.err and h.db()["boxes"] == rows, p.err
    h.put(two, end); p = h.save(); assert p.returncode == 0 and _行(h, "2000-01-01-が")["content"]["now_text"].endswith("\n終わり\n"), p.err


def 切り替えの返事だけ消える(t):
    h = Hon(t); before = h.bytes()
    h.db(fault={"on": "manage_shelf:switch", "kind": "返事だけ消える"})
    assert h.tool("boxes-move").returncode == 1 and h.mark is None and h.bytes() == before
    h.db(fault=None); h.works()
    h.put("08プロジェクト/2000-01-02-b/status.md", paper("b", "実行中", "紙で進めた\n")); assert h.save().returncode == 0
    p = h.tool("after-refresh", default="選んだ時だけ")
    assert h.mark and h.live()["2000-01-02-b"].endswith("紙で進めた\n") and len(h.live()) == 4, p.out


def 名前の守り(t):
    # 表の中身で本陣の外へ書かない・名前は往復で変わらない
    import honjin_boxes as b
    for n in ("a b", "12", "*", "50%", "件%2F", "再#2", "x：y", "a:b"):
        for s in ("紙", "箱"):
            for gen in (1, 3):
                assert b.Table.name(s, b.Table.slug(s, n, gen)) == n, n
    for bad in ("..", "%2E%2E", "a%2Fb", "..%2F..%2Fx", "a%5Cb", "a%0Ab"):
        try:
            b.Table.name("箱", bad)
        except b.Stop:
            continue
        raise AssertionError(f"道にできない名前が通った: {bad}")


def 直せない紙だけ紙に残る(t):
    """1 件ずつ理由の違う紙を混ぜる: ほかは全部移る・残した紙は今までどおり保存できる・直せば次の保存で移る・戻しても 1 バイトも変わらない"""
    h = Hon(t); long = "長" * 70                         # 日本語 70 字＝名前に直すと 190 字を超えないが、ファイル名の上限には収まる
    deep = " ".join("あ" * 50)                           # 空白が多い名前は %20 に直すと伸びて 190 字を超える（どの機体のファイル名の上限にも収まる長さ）
    bad = {"00朝廷/化けた.md": b"\x82\xa0\xff\n", "08プロジェクト/2000-04-01-大きい/status.md": paper("大きい", body="大" * 500001).encode(),
           f"00朝廷/{deep}.md": "名前が長い\n".encode(), "08プロジェクト/2000-04-02-題/status.md": paper("題" * 301).encode(),
           "00朝廷/社が断る.md": "断られる語\n".encode()}
    for rel, raw in bad.items():
        h.put(rel, raw)
    h.put(f"00朝廷/{long}.md", "長いが収まる\n"); h.put("本体.md", "別名の先\n"); link = 1
    try:
        os.symlink(os.path.join("..", "本体.md"), h.path("00朝廷/別名.md"))
    except OSError:                                       # Windows は権限が無いと別名を作れない＝その 1 件だけ外す
        link = 0
    p = h.save(); assert p.returncode == 0, p.err
    h.db(refuse="断られる語"); before = h.bytes()
    # 予行: 件数と理由だけ・名前も中身も出さない・何も書かない・口を撃たない
    gitdir = lambda: sorted(os.path.join(d, f) for d, _, fs in os.walk(h.path(".git")) for f in fs)
    was = gitdir(); p = h.tool("boxes-check")
    assert p.returncode == 0 and f"移せる 6 件・紙に残る {4 + link} 件" in p.out and p.out.count(": 1 件") == 4 + link, p.out
    assert not any(w in p.out for w in ("化けた", "大きい", "別名", "題題", "2000-")) and h.db()["calls"] == [] and gitdir() == was and h.bytes() == before, p.out
    p = h.tool("boxes-move"); assert p.returncode == 0 and f"一致 5 件・違い 0 件・紙に残した {5 + link} 件" in p.out and "化けた.md（文字の符号" in p.out, p.out
    after = h.bytes(); after.pop(os.path.join("08プロジェクト", ".本文は社の表.json")); assert after == before
    stay = [b for b in h.db()["boxes"] if b["state"] != "完了" and b["content"]["stage"] == "紙のまま"]
    assert len(stay) == 5 + link and all(b["content"]["requirements"] + b["content"]["now_text"] == "" and b["title"] == "（紙のまま）" and len(b["slug"]) <= 200 for b in stay), stay
    rows = len(h.db()["boxes"])
    # 残した紙も直して保存できる（表へは中身を書かない）
    h.put("00朝廷/化けた.md", b"\x82\xa0\xfe\n"); h.put(f"00朝廷/{deep}.md", "書き足した\n"); p = h.save()
    assert p.returncode == 0 and "紙に残した" not in p.err and len(h.db()["boxes"]) == rows and "書き足した\n" not in h.live().values(), p.err
    assert h.tool("pull-boxes").returncode == 0 and h.get(f"00朝廷/{deep}.md") == "書き足した\n"
    # 直れば次の保存で移る・社の決まりが変わっても移る
    h.put("00朝廷/化けた.md", "直した\n"); h.put("08プロジェクト/2000-04-01-大きい/status.md", paper("大きい", body="縮めた\n")); h.db(refuse=None)
    h.put("00朝廷/社が断る.md", "断られる語 2\n"); p = h.save(); live = h.live()
    assert p.returncode == 0 and live["受付-化けた"] == "直した\n" and live["2000-04-01-大きい"].endswith("縮めた\n") and live["受付-社が断る"] == "断られる語 2\n", p.err
    assert len(h.db()["boxes"]) == rows, "直した紙が別の行になった"
    # 移した紙が移せない形に変わったら、その 1 件だけ紙へ・片づければ表も閉じる
    h.put("08プロジェクト/2000-01-02-b/status.md", paper("題" * 301)); p = h.save(); assert p.returncode == 0 and "紙に残した" in p.err and h.live()["2000-01-02-b"] == "", p.err
    os.makedirs(h.path("09アーカイブ/案件")); os.replace(h.path("08プロジェクト/2000-01-02-b"), h.path("09アーカイブ/案件/2000-01-02-b"))
    if link:
        os.unlink(h.path("00朝廷/別名.md"))
    p = h.save(); assert p.returncode == 0 and not [k for k in h.live() if "別名" in k or "2000-01-02-b" in k], p.err
    before = h.bytes(); p = h.tool("boxes-back"); after = h.bytes()
    for x in (before, after):
        x.pop(os.path.join("08プロジェクト", ".本文は社の表.json"))
    assert p.returncode == 0 and after == before, p.out


BLANKS = {"空": "", "改行": "\n", "全角": " \u3000\n", "印": "\ufeff\n"}
_stage = lambda h, slug: [b["content"]["stage"] for b in h.db()["boxes"] if b["slug"] == slug and b["state"] != "完了"]


def 空の受付でも保存が止まらない(t):
    """中身が空白だけの受付は、その 1 件だけ紙に残る: 足す・直して空にする・後から書く・箱へ変える のどれでも、保存は通り、紙は 1 字も変わらない"""
    h = Hon(t); kept = lambda n: _stage(h, f"受付-{n}") == ["紙のまま"]
    for n, x in BLANKS.items():                           # 移す前から在る空の紙（取り込み）
        h.put(f"00朝廷/前の{n}.md", x)
    h.put("00朝廷/見えない字.md", "\x1c\x85\n"); assert h.save().returncode == 0      # 社は空白と数えない字
    was = h.papers(); p = h.tool("boxes-move"); assert p.returncode == 0 and h.papers() == was and "中身が空" in p.out, p.out
    assert all(kept(f"前の{n}") for n in BLANKS) and _stage(h, "受付-見えない字") == ["紙"], h.db()["boxes"]

    def ok(what):
        was = h.papers(); p = h.save(); assert p.returncode == 0 and h.papers() == was and h.git("status", "--porcelain").out == "", f"{what}: {p.err}"
        return p.err
    def all_put(x=None):
        for n, blank in BLANKS.items():
            h.put(f"00朝廷/後の{n}.md", blank if x is None else x)
    h.put("00朝廷/前の改行.md", "\n\n"); ok("取り込んだ空を空のまま直す"); assert kept("前の改行")
    h.put("00朝廷/前の改行.md", "書いた\n"); ok("取り込んだ空に書く"); assert h.live()["受付-前の改行"] == "書いた\n"
    all_put(); err = ok("足す"); assert all(kept(f"後の{n}") for n in BLANKS) and err.count("中身が空") == 4, err
    all_put("中身\n"); ok("後から書く"); assert all(h.live()[f"受付-後の{n}"] == "中身\n" for n in BLANKS)
    all_put(); ok("直して空にする"); assert all(kept(f"後の{n}") for n in BLANKS) and "+中身" in h.git("log", "-p", "--", "00朝廷/後の空.md").out
    all_put("もう一度\n"); ok("もう一度書く"); assert all(h.live()[f"受付-後の{n}"] == "もう一度\n" for n in BLANKS)
    h.put("00朝廷/手番だけ.md", "---\n手番: 孔明｜裁く｜🔬 読んだ\n---\n"); ok("頭だけの受付"); assert _stage(h, "受付-手番だけ") == ["紙"]
    # 空の受付 → 中身の在る箱・空の紙を片づける・戻す
    os.makedirs(h.path("08プロジェクト/2000-03-05-甲")); os.replace(h.path("00朝廷/前の空.md"), h.path("08プロジェクト/2000-03-05-甲/status.md"))
    h.put("08プロジェクト/2000-03-05-甲/status.md", paper("甲")); os.unlink(h.path("00朝廷/前の全角.md")); ok("箱へ変える・消す")
    assert not _stage(h, "受付-前の空") and not _stage(h, "受付-前の全角") and h.live()["2000-03-05-甲"] == paper("甲")
    was = h.papers(); p = h.tool("boxes-back"); assert p.returncode == 0 and h.papers() == was, p.out


def 空の箱でも表の門が止めない(t):
    """中身が空白だけの status.md は、前から在る語彙の門が先に止める。会員がその門を持たない・外している時も、表の門は止めない"""
    h = Hon(t); rel, slug = (lambda n: f"08プロジェクト/2000-03-01-{n}/status.md"), (lambda n: f"2000-03-01-{n}")
    h.put(rel("前の空"), ""); h.put(rel("前の頭だけ"), "---\n\n---\n"); was = h.papers(); p = h.tool("boxes-move"); assert p.returncode == 0 and h.papers() == was, p.out
    assert all(_stage(h, slug(n)) == ["紙のまま"] for n in ("前の空", "前の頭だけ")), h.db()["boxes"]

    def step(want, x=None):
        for n, b in BLANKS.items():
            h.put(rel(n), b if x is None else x)
        h.put(rel("前の空"), "\n" if x is None else x); was = h.papers(); p = h.gate(); assert p.returncode == 0 and h.papers() == was, p.err
        assert all(_stage(h, slug(n)) == [want] for n in [*BLANKS, "前の空"]) and (want == "紙のまま" or h.live()[slug("空")] == x), h.db()["boxes"]
    step("紙のまま"); step("箱", paper("件")); step("紙のまま"); step("箱", paper("件", body="もう一度\n"))
    for x in ("---\ntitle: \nstate: \n---\n", "---\ntitle: \nstate: 起案\n---\n", paper("")):      # 見出しの行だけ・題が空＝表では名前が題になり、組み直すと紙と違う＝紙に残る
        step("紙のまま", x)
    step("箱", "---\ntitle: 題だけ\nstate: 起案\n---\n")      # 本文が無くても見出しに値が在れば移る（社は空と数えない）
    # 中身の在る受付 → 空の箱（受付は閉じ、箱は紙に残る）
    h.put("00朝廷/乙.md", "---\n手番: 孔明｜裁く｜🔬 読んだ\n---\n乙\n"); assert h.gate().returncode == 0 and _stage(h, "受付-乙") == ["紙"]; h.git("commit", "-q", "--no-verify", "-m", "検体")
    os.makedirs(h.path("09アーカイブ/裁定")); os.replace(h.path("00朝廷/乙.md"), h.path("09アーカイブ/裁定/乙.md")); h.git("add", "09アーカイブ"); h.put(rel("乙"), "\n")
    p = h.gate(); assert p.returncode == 0 and not _stage(h, "受付-乙") and _stage(h, slug("乙")) == ["紙のまま"] and h.get(rel("乙")) == "\n", p.err


def 受付の片付けが途中で切れても続けられる(t):
    """受付は席を付けると表では箱の姿（now_text は空のまま）になる。片付けのどの口で切れても、次の保存が残りを片付ける"""
    def one(i, on, kind):
        h = Hon(os.path.join(t, str(i))); desk = "00朝廷/手番つき.md"; h.put(desk, "---\n手番: 孔明｜裁く｜🔬 読んだ\n---\n本文\n"); assert h.save().returncode == 0
        assert h.tool("boxes-move").returncode == 0
        os.makedirs(h.path("09アーカイブ/裁定")); os.replace(h.path(desk), h.path("09アーカイブ/裁定/手番つき.md"))
        h.db(fault={"on": on, "kind": kind}); p = h.save(); assert p.returncode != 0 and "書けていない" in p.err, p.err
        row = next(b for b in h.db()["boxes"] if b["slug"] == "受付-手番つき")
        if on == "close_box" and kind == "届かない":
            assert row["content"]["stage"] == "箱" and row["content"]["now_text"] == "" and row["state"] == "実行中", row
        h.db(fault=None); was = h.papers(); p = h.save(); assert p.returncode == 0 and h.papers() == was, f"{on} {kind}: {p.err}"
        assert "受付-手番つき" not in h.live() and h.git("status", "--porcelain").out == ""
        h.put("00朝廷/次の件.md", "次\n"); p = h.save(); assert p.returncode == 0, p.err
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        for f in [ex.submit(one, i, w, k) for i, (w, k) in enumerate((w, k) for w in ("write_box", "hand_off", "close_box") for k in ("届かない", "返事だけ消える"))]:
            f.result()


def 直せない紙が在って途中で切れる(t):
    h = Hon(t); h.put("00朝廷/化けた.md", b"\xff\n"); h.put("00朝廷/社が断る.md", "断られる語\n"); assert h.save().returncode == 0
    before = h.bytes(); h.db(refuse="断られる語", fault={"on": "open_box", "kind": "届かない", "skip": 3})
    assert h.tool("boxes-move").returncode == 1 and h.mark is None and h.bytes() == before
    h.db(fault=None); h.put("00朝廷/化けた.md", "直した\n"); p = h.tool("boxes-move")
    assert p.returncode == 0 and "一致 5 件・違い 0 件・紙に残した 1 件" in p.out and len(h.live()) == 6, p.out
    n = len(h.db()["boxes"]); assert n == 6, "撃ち直しで行が増えた"


def 門が無ければ移さない(t):
    h = Hon(t); hook = os.path.join(h.os, "scripts", "git-hooks", "pre-commit")
    with open(hook, "w") as f:
        f.write("#!/bin/sh\nexit 0\n")
    p = h.tool("boxes-move")
    assert p.returncode == 1 and "保存の門" in p.out and h.db()["calls"] == [], p.out


def 移してから一巡して戻す(t):
    h = Hon(t); before = h.bytes()
    p = h.tool("boxes-move"); assert p.returncode == 0, p.out
    after = h.bytes(); after.pop(os.path.join("08プロジェクト", ".本文は社の表.json")); assert after == before, "移すときに紙が変わった"
    assert set(h.live()) == {"受付-問い合わせ%20の件", "受付-%32000", "2000-01-01-が", "2000-01-02-b"}, h.live().keys()
    assert h.git("status", "--porcelain").out == "", "印の紙が保存されていない"
    n = len(h.db()["boxes"]); assert h.tool("boxes-move").returncode == 0 and len(h.db()["boxes"]) == n
    h.works()
    closed = [b["slug"] for b in h.db()["boxes"] if b["state"] == "完了"]
    assert closed == ["受付-新しい件", "2000-02-01-新しい件"], closed
    assert "終えた" in h.db()["boxes"][-1]["evidence"]
    # 閉じた箱の再開（箱ごと戻す）→ また直せる → また閉じられる
    box, arc = "08プロジェクト/2000-02-01-新しい件", "09アーカイブ/案件/2000-02-01-新しい件"
    os.replace(h.path(arc), h.path(box)); h.put(box + "/status.md", paper("新しい件", "実行中", "再開\n")); p = h.save(); assert p.returncode == 0, p.err
    h.put(box + "/status.md", paper("新しい件", "実行中", "再開の続き\n")); p = h.save(); assert p.returncode == 0, p.err
    assert h.live()["2000-02-01-新しい件%232"].endswith("再開の続き\n")
    # 紙と表が 1 件も違わない
    papers = {k: v.decode() for k, v in h.bytes().items() if k.endswith("status.md") or k.startswith("00朝廷")}
    assert sorted(papers.values()) == sorted(h.live().values())
    p = h.tool("boxes-back"); assert p.returncode == 0, p.out
    assert h.mark["選び"] == "断る" and {k: v.decode() for k, v in h.bytes().items() if k in papers} == papers
    assert len(h.live()) == 5 and h.git("status", "--porcelain").out == "", "戻した後に表の行が消えたか、保存が残った"
    calls = len(h.db()["calls"]); h.put(box + "/status.md", paper("新しい件", "実行中", "紙だけ\n")); assert h.save().returncode == 0
    assert h.tool("after-refresh", default="自動").out == "" and len(h.db()["calls"]) == calls
    assert h.tool("boxes-move").returncode == 0 and h.live()["2000-02-01-新しい件%232"].endswith("紙だけ\n"), "戻した後にもう一度移せない"


def 会社の中の分を消す(t):
    ask, left, done = "も消しますか", "会社の中に残っています", "消しました"
    word = lambda p: re.search(r"boxes-erase <本陣> ([0-9a-f]{8})", p.out).group(1)
    def fresh(name, env=None):
        h = Hon(os.path.join(t, name)); assert h.tool("boxes-move").returncode == 0; h.works()
        d = h.db(); (shelf,) = d["shelves"]; d["shelves"][shelf]["viewers"] = ["v1", "v2"]; h.db(**d)
        p = h.tool("boxes-erase"); assert p.returncode == 1 and h.db()["shelves"], p.out                          # 正本が会社の間は消せない
        p = h.tool("boxes-back", env=env); assert p.returncode == 0, p.out
        return h, p, shelf
    # 戻した直後に 1 回だけ聞く。件数・見せている相手・ほかのパソコンを必ず伝える
    h, p, shelf = fresh("a"); other = "honjin-" + "d" * 16; d = h.db(); d["shelves"][other] = {"state": "表", "other": True}
    theirs = [{**b, "id": "他" + b["id"], "shelf": other} for b in d["boxes"]]; d["boxes"] += theirs; h.db(**d); rows = len(d["boxes"])
    assert p.out.count(ask) == 1 and "開いている分 4 件と、終わった分 2 件を消します。消すと元に戻せません" in p.out and "この 6 件を 2 人の方（検体 一郎 さん・お名前を引けない方）" in p.out and "ほかのパソコンで同じ記録を使っているなら" in p.out and left in p.out, p.out
    w = word(p); state = lambda: (h.bytes(), h.git("rev-parse", "HEAD").out, h.git("status", "--porcelain").out, h.git("log", "--format=%H %T").out)
    # 画面なしの席は、語を知っていても消せない。語なし・違う語・聞いた後に相手が変わった、も消えない
    n = len(h.db()["calls"]); p = h.tool("boxes-erase", w, env=h.HEADLESS); assert p.returncode == 1 and len(h.db()["calls"]) == n, p.out
    p = h.tool("boxes-erase"); assert p.returncode == 0 and word(p) == w and done not in p.out
    p = h.tool("boxes-erase", "0" * 8); assert p.returncode == 1 and done not in p.out
    d = h.db(); d["shelves"][shelf]["viewers"].append("v3"); h.db(**d); p = h.tool("boxes-erase", w); assert p.returncode == 1 and "3 人" in p.out and done not in p.out, p.out
    assert len(h.db()["boxes"]) == rows; w = word(p)
    # 口に届かない・読み戻せない間は「消しました」と言わない
    h.db(fault={"on": "manage_shelf:erase", "kind": "届かない"}); p = h.tool("boxes-erase", w); assert p.returncode == 1 and "消えていない" in p.out and done not in p.out, p.out
    # 戻した後に紙を直して保存していても消せる（戻した時の文は保存の中に在る）・紙と保存は 1 字も変わらない
    h.db(fault=None); h.put("08プロジェクト/2000-01-01-が/status.md", paper("が", body="戻した後に直した\n")); assert h.save().returncode == 0
    was = state(); p = h.tool("boxes-erase", w); assert p.returncode == 0 and done in p.out and "およそ 1 か月残ったあと、自動で消えます" in p.out and state() == was, p.out
    assert list(h.db()["shelves"]) == [other] and h.db()["boxes"] == theirs, "ほかの人の棚か箱が変わった"
    # 消した後は、会社へ読みに行かない（一巡・更新・もう一度消す）
    n = len(h.db()["calls"]); h.works("2000-02-05-別の件"); h.tool("after-refresh", default="自動"); p = h.tool("boxes-erase"); assert p.returncode == 0 and len(h.db()["calls"]) == n, p.out
    # もう一度移せて、もう一度消せる
    assert h.tool("boxes-move").returncode == 0 and len(h.live()) == 4; p = h.tool("boxes-back"); assert h.tool("boxes-erase", word(p)).returncode == 0 and h.db()["boxes"] == theirs
    # 画面なしで戻したら聞かない。後からの頼みで消せる・返事だけ消えても、読み戻して在り無しを決める
    h, p, shelf = fresh("b", Hon.HEADLESS); assert ask not in p.out and left in p.out, p.out
    w = word(h.tool("boxes-erase")); h.db(fault={"on": "manage_shelf:erase", "kind": "返事だけ消える"}); p = h.tool("boxes-erase", w); assert p.returncode == 0 and done in p.out, p.out
    # 消した後の読み戻しだけが届かない＝消したとは言わない
    h, p, shelf = fresh("c"); w = word(p); h.db(fault={"on": "manage_shelf:status", "kind": "届かない", "skip": 1}); p = h.tool("boxes-erase", w)
    assert p.returncode == 1 and "確かめられない" in p.out and done not in p.out and h.db()["boxes"] == [], p.out
    h.db(fault=None); p = h.tool("boxes-erase"); assert p.returncode == 1 and "見分けられない" in p.out and done not in p.out, p.out
    # 移す途中で切れて、移さないと決めた本陣の写しかけも消せる
    h = Hon(os.path.join(t, "e")); h.db(fault={"on": "open_box", "kind": "届かない", "skip": 2}); assert h.tool("boxes-move").returncode == 1
    h.db(fault=None); assert h.tool("boxes-stay").returncode == 0 and h.db()["boxes"]
    p = h.tool("boxes-erase", word(h.tool("boxes-erase"))); assert p.returncode == 0 and done in p.out and h.db()["boxes"] == [] and h.db()["shelves"] == {}, p.out
    # 違いが在れば、聞かず・消さず、件数と名前を見せて止まる（文が違う・別の PC で終えた）
    h, p, shelf = fresh("d"); w = word(p); d = h.db()
    next(b for b in d["boxes"] if b["slug"] == "2000-01-01-が")["content"]["now_text"] += "会社の中にだけ在る\n"; next(b for b in d["boxes"] if b["slug"] == "2000-01-02-b")["state"] = "完了"; h.db(**d)
    for a in ((), (w,)):
        p = h.tool("boxes-erase", *a); assert p.returncode == 1 and "違いが 1 件" in p.out and "2000-01-02-b" in p.out and ask not in p.out and h.db()["shelves"] and "会社の中にだけ在る" in h.get("09アーカイブ/案件/2000-01-01-が（会社の中の分）/status.md"), p.out


ASK, WORD = "も消しますか", lambda p: re.search(r"boxes-erase <本陣> ([0-9a-f]{8})", p.out).group(1)


def 終わった分も確かめてから消す(t):
    """会社の中の終わった分の全部が、この PC の紙か保存に在る時だけ消える。無い文は先に紙へ書き出し、聞き直す"""
    def kept(h, *a, say=(), env=None):
        """撃っても、社の口は 1 回も「消す」を受けず、1 行も減らない"""
        rows = h.db()["boxes"]; p = h.tool("boxes-erase", *a, env=env)
        d = h.db(); assert p.returncode == 1 and "manage_shelf:erase" not in d["calls"] and d["boxes"] == rows and "消しました" not in p.out, p.out
        assert all(x in p.out for x in say), p.out
        return p
    def edit(h, slug, f):
        d = h.db(); b = next(b for b in d["boxes"] if b["slug"] == slug); f(b); b["version"] += 1; h.db(**d)
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; h.works()
    # 手番の在る箱・配車の前の箱・受付を閉じる（閉じる手は、会社の側の 手番 と state を替える）
    os.makedirs(h.path("09アーカイブ/案件"), exist_ok=True); os.replace(h.path("08プロジェクト/2000-01-02-b"), h.path("09アーカイブ/案件/2000-01-02-b"))
    h.put("08プロジェクト/2000-01-01-が/status.md", paper("が").replace("手番: ", "手番: 席｜続き｜🔬 見た").replace("next: ", "next: 次の手").replace("owner:", "返事の場所: 無し（続き）\nowner:")); assert h.save().returncode == 0
    os.replace(h.path("08プロジェクト/2000-01-01-が"), h.path("09アーカイブ/案件/2000-01-01-が")); assert h.save().returncode == 0
    p = h.tool("boxes-back"); assert p.returncode == 0 and "開いている分 2 件と、終わった分 4 件を消します。消すと元に戻せません" in p.out, p.out
    w, good = WORD(p), h.db()["boxes"]
    # 人が見ていない席は、正しい語でも消せず、口も撃たない
    n = len(h.db()["calls"])
    for e in unattended(h):
        kept(h, w, env=e, say=["人と話している席からだけ消せる"])
    assert len(h.db()["calls"]) == n
    # 本文・題・次の 1 手・返事の場所のどれか 1 つでも、会社の中にだけ在れば、前の語では消えず、紙へ書き出してから聞き直す
    def body(b): b["content"]["now_text"] += "会社の中にだけ在る\n"
    for slug, f in (("2000-01-01-が", body), ("2000-01-01-が", lambda b: b.update(next="別の手")), ("2000-01-01-が", lambda b: b.update(reply_place="別の所")),
                    ("2000-01-02-b", lambda b: b.update(title="別の題")), ("受付-新しい件", lambda b: b["content"].update(requirements="別の受付\n"))):
        edit(h, slug, f)
        kept(h, w, say=["聞いた時から", "このパソコンに無かった文 1 件を、先に紙へ書き出しました（09アーカイブ/", ASK])
        p = h.tool("boxes-erase"); assert p.returncode == 0 and ASK in p.out and "書き出し" not in p.out and "manage_shelf:erase" not in h.db()["calls"], p.out
        h.db(boxes=good)
    # 別の PC で終えて、この PC が 1 度も見ていない箱
    h.db(boxes=good + [{**good[-1], "id": "別", "slug": "2000-03-01-別", "title": "別の PC の件", "content": {**good[-1]["content"], "now_text": "---\nstate:\n---\n別の PC の文\n"}}])
    kept(h, w, say=["聞いた時から", "09アーカイブ/案件/2000-03-01-別/status.md", ASK]); assert "別の PC の文" in h.get("09アーカイブ/案件/2000-03-01-別/status.md"); h.db(boxes=good)
    # 聞いた後に、終わった分が増えた・変わった（文はこの PC に在る）＝語が合わず、もう一度聞く
    again = {**next(b for b in good if b["slug"] == "2000-01-02-b"), "id": "増", "slug": "2000-01-02-b%232"}
    h.db(boxes=good + [again]); p = kept(h, w, say=["聞いた時から", "終わった分 5 件", ASK]); assert WORD(p) != w; h.db(boxes=good)
    edit(h, "2000-01-02-b", lambda b: b.update(version=b["version"] + 1)); w2 = WORD(kept(h, w, say=["聞いた時から", ASK])); assert w2 != w
    # 終わった分の一覧が読めない間は消えない
    h.db(fault={"on": "list_boxes", "kind": "届かない", "skip": 1}); kept(h, w2); h.db(fault=None)
    # 全部在れば消える。紙と保存は 1 字も変わらない
    was = h.bytes(), h.git("rev-parse", "HEAD").out
    p = h.tool("boxes-erase", w2); assert p.returncode == 0 and "消しました" in p.out and h.db()["boxes"] == [] and (h.bytes(), h.git("rev-parse", "HEAD").out) == was, p.out


def 終わった分の数を数え切る(t):
    # 0 件
    h = Hon(os.path.join(t, "0")); assert h.tool("boxes-move").returncode == 0; p = h.tool("boxes-back"); assert "終わった分 0 件" in p.out, p.out
    assert h.tool("boxes-erase", WORD(p)).returncode == 0 and h.db()["boxes"] == []
    # 頁（20 件）をまたぐ。最後の頁の 1 件だけがこの PC に無くても見つける
    h = Hon(os.path.join(t, "n")); assert h.tool("boxes-move").returncode == 0; d = h.db(); (shelf,) = d["shelves"]; names = [f"2000-04-{i:02d}-件" for i in range(45)]
    for i, name in enumerate(names):
        text = paper(name, body=f"{i} の文\n"); r = Table.split("箱", "名", text)
        d["boxes"].append({"id": str(uuid.UUID(int=i)), "shelf": shelf, "slug": name, "title": name, "version": 3, "state": "吸収済" if i % 2 else "完了", "seat_id": None, "content": r["content"],
                           "teban": None, "next": None, "reply_place": None, "dispatched_at": None, "updated_at": "2000-02-02T00:00:00.000Z"})
        if i != 44:
            h.put(f"09アーカイブ/案件/{name}/status.md", text)
    h.db(**d); assert h.save().returncode == 0
    assert h.tool("boxes-back", env=h.HEADLESS).returncode == 0; os.unlink(h.path(f"09アーカイブ/案件/{names[44]}/status.md")); h.git("reset", "-q", "--hard", "HEAD~1")   # 書き出した紙と、その保存を無かった事にする
    p = h.tool("boxes-erase"); assert p.returncode == 0 and ASK in p.out and f"無かった文 1 件を、先に紙へ書き出しました（09アーカイブ/案件/{names[44]}/status.md）" in p.out and "終わった分 45 件" in p.out and "44 の文" in h.get(f"09アーカイブ/案件/{names[44]}/status.md"), p.out
    p = h.tool("boxes-erase"); assert p.returncode == 0 and "開いている分 4 件と、終わった分 45 件" in p.out, p.out
    assert h.tool("boxes-erase", WORD(p)).returncode == 0 and h.db()["boxes"] == []


def パソコンを失くしても終わった分を書き出せる(t):
    """終わった分の文が、失くした PC と会社の中にだけ在る人: 新しい PC で受け取る → 戻す（終わった分が紙に出る）→ 消せる"""
    a = Hon(t); a.put("00朝廷/化けた.md", b"\x82\xa0\xff\n"); a.git("add", "--", "00朝廷"); a.git("commit", "-q", "--no-verify", "-m", "化けた")
    assert a.tool("boxes-move").returncode == 0; a.works()
    os.replace(a.path("08プロジェクト/2000-01-02-b"), a.path("09アーカイブ/案件/2000-01-02-b")); os.unlink(a.path("00朝廷/化けた.md")); p = a.save(); assert p.returncode == 0, p.err
    a.put("08プロジェクト/2000-01-02-b/status.md", paper("b", "実行中", "再開して終えた\n")); assert a.save().returncode == 0
    shutil.rmtree(a.path("08プロジェクト/2000-01-02-b")); p = a.save(); assert p.returncode == 0, p.err      # 同じ名の代 2 も終えた
    done = [b for b in a.db()["boxes"] if b["state"] == "完了"]; assert len(done) == 5 and any(b["content"]["stage"] == "紙のまま" for b in done), done
    b = Hon(t, "b", bare=True); assert b.tool("boxes-receive").returncode == 0
    mine = {"09アーカイブ/案件/2000-02-01-新しい件/status.md": "同じ名の別の紙\n", "09アーカイブ/裁定/前から在る.md": "前から\n"}
    for k, v in mine.items():
        b.put(k, v)
    assert b.save().returncode == 0
    archive = lambda: {os.path.relpath(os.path.join(d, f), b.hj).replace(os.sep, "/"): open(os.path.join(d, f), encoding="utf-8", newline="").read().replace("\r\n", "\n") for d, _, fs in os.walk(b.path("09アーカイブ")) for f in fs}
    p = b.tool("boxes-back"); assert p.returncode == 0 and "このパソコンに無かった 4 件も、会社の中から書き出しました" in p.out and "終わった分 5 件を消します" in p.out, p.out
    got = archive(); norm = lambda d: {unicodedata.normalize("NFC", k): v for k, v in d.items()}; got = norm(got)
    assert {k: got[k] for k in mine} == mine and len(got) == 6, got.keys()                          # 既に在る紙は 1 字も変わらない・「紙のまま」は書かない
    assert got["09アーカイブ/裁定/新しい件.md"] == "件\n" and got["09アーカイブ/案件/2000-02-01-新しい件（会社の中の分）/status.md"] == paper("新しい件", "完了", "終えた\n"), got
    assert got["09アーカイブ/案件/2000-01-02-b/status.md"] == paper("b", "完了") and got["09アーカイブ/案件/2000-01-02-b（会社の中の分）/status.md"] == paper("b", "完了", "再開して終えた\n"), got
    assert b.git("status", "--porcelain").out == "", "書き出した紙が保存されていない"
    # もう 1 度撃っても増えず、開いている紙（戻した後に直した物）にも触らない。画面なしの席でも同じ
    b.put("08プロジェクト/2000-01-01-が/status.md", paper("が", body="戻した後に直した\n")); was = b.bytes()
    for env in (None, b.HEADLESS):
        p = b.tool("boxes-back", env=env); assert p.returncode == 0 and "もうパソコンに戻してあります" in p.out and "書き出しました" not in p.out and norm(archive()) == got and b.bytes() == was, p.out
    # 前の版で戻し終えた人（終わった分が紙に無い）も、もう 1 度撃てば書き出される
    b.git("reset", "-q", "--hard", "HEAD~1"); assert len(norm(archive())) == 2
    p = b.tool("boxes-back"); assert p.returncode == 0 and "4 件も、会社の中から" in p.out and norm(archive()) == got, p.out
    b.git("reset", "-q", "--hard", "HEAD~1"); assert len(norm(archive())) == 2; p = b.tool("boxes-erase"); assert p.returncode == 0 and "4 件も、会社の中から" in p.out and ASK in p.out and norm(archive()) == got, p.out      # 消す手から先に撃っても同じ
    p = b.tool("boxes-erase", WORD(p)); assert p.returncode == 0 and "消しました" in p.out and b.db()["boxes"] == [] and norm(archive()) == got, p.out
    p = b.tool("boxes-back"); assert p.returncode == 1 and "もう消してある" in p.out and norm(archive()) == got, p.out


def 紙のままの行を返さない社では移らない(t):
    """社の一覧が「紙のまま」の行を返さない版でも、数が合わないまま切り替えたり消したりしない"""
    h = Hon(t); h.put("00朝廷/化けた.md", b"\x82\xa0\xff\n"); h.git("add", "--", "00朝廷"); h.git("commit", "-q", "--no-verify", "-m", "化けた")
    state = lambda: (h.bytes(), h.git("rev-parse", "HEAD").out, h.git("status", "--porcelain").out)
    was = state(); h.db(**{"紙のままを返さない": True})
    p = h.tool("boxes-move"); d = h.db(); assert p.returncode == 1 and "紙に残す分の数が合わない" in p.out and h.mark is None and state() == was, p.out
    assert [x["state"] for x in d["shelves"].values()] == ["止まった"] and "manage_shelf:switch" not in d["calls"], d["shelves"]
    # 返す版になれば、同じ本陣がそのまま移る。戻した後にまた返さなくなっても、数が合わないので 1 件も消えない
    h.db(**{"紙のままを返さない": False}); p = h.tool("boxes-move"); assert p.returncode == 0 and "化けた" in p.out and h.mark["選び"] == "移す", p.out
    assert h.tool("boxes-back").returncode == 0; h.db(**{"紙のままを返さない": True}); rows = h.db()["boxes"]
    p = h.tool("boxes-erase", WORD(h.tool("boxes-erase"))); assert p.returncode == 1 and "消しました" not in p.out and h.db()["boxes"] == rows, p.out


LEFT = "途中まで会社の中に写した分が、残っていることがあります"
CUT = {"on": "open_box", "kind": "届かない", "skip": 2}


def _写しかけ(h, unsaved=True, n=2):
    """n 件だけ写して切れた形。unsaved＝保存していない文が写り、その後で紙を直した（写しかけの文は、もう紙にも保存にも無い）"""
    if unsaved:
        for k in [k for k in h.papers() if "証跡" not in k]:
            k = k.replace(os.sep, "/"); h.put(k, h.get(k) + "書きかけ\n")
    h.db(fault={**CUT, "skip": n}); p = h.tool("boxes-move"); h.db(fault=None); assert p.returncode == 1 and len([b for b in h.db()["boxes"] if b["state"] != "完了"]) >= 2, p.out
    if unsaved:
        for k in h.papers():
            k = k.replace(os.sep, "/"); h.put(k, h.get(k).replace("書きかけ\n", "書き直した\n"))
        assert h.save().returncode == 0
    return p


def _書き出して聞く(h, stay=True):
    """このパソコンに無い文を、先に紙へ書き出し、その名を言ってから 1 回だけ聞く。まだ 1 件も消さない・今ある紙は 1 字も変わらない・もう 1 度聞いても増えない"""
    assert not stay or h.tool("boxes-stay").returncode == 0
    was, old = h.db()["boxes"], h.bytes(); p = h.tool("boxes-erase"); m = re.search(r"先に紙へ書き出しました（(.*\.md)）。消さない場合も", p.out)
    assert p.returncode == 0 and p.out.count(ASK) == 1 and m and h.bytes() == old and h.db()["boxes"] == was, p.out
    q = h.tool("boxes-erase"); assert ASK in q.out and "書き出し" not in q.out and WORD(q) == WORD(p) and "manage_shelf:erase" not in h.db()["calls"], q.out
    return m[1].split("・")


def 写しかけは残っていると言い本人がその場で消せる(t):
    for unsaved in (False, True):
        h = Hon(os.path.join(t, str(unsaved))); p = _写しかけ(h, unsaved); assert LEFT in p.out and "紙はそのまま" in p.out and "何も変えていない" not in p.out, p.out
        p = h.tool("boxes-erase"); assert p.returncode == 1 and "記録は無い" not in p.out and "残っていることがある" in p.out and "boxes-stay" in p.out and len(h.db()["boxes"]) == 2, p.out
        p = h.tool("boxes-stay"); assert p.returncode == 0 and LEFT in p.out and "「会社の中の分を消して」と頼めば消せます" in p.out and "boxes-erase <本陣>" in p.out, p.out
        was = (h.bytes(), h.git("rev-parse", "HEAD").out); p = h.tool("boxes-erase"); assert p.returncode == 0 and "開いている分 2 件" in p.out, p.out
        p = h.tool("boxes-erase", WORD(p)); assert p.returncode == 0 and h.db()["boxes"] == [] and h.db()["shelves"] == {} and (h.bytes(), h.git("rev-parse", "HEAD").out) == was, p.out
        assert LEFT not in h.tool("boxes-stay").out       # 消した後は、残っていると言わない
    # 書き始める前に止まった・写していない人には、残っていると言わない
    h = Hon(os.path.join(t, "前")); h.db(fault={"on": "manage_shelf:status", "kind": "届かない"}); p = h.tool("boxes-move"); h.db(fault=None); assert "何も変えていない" in p.out and LEFT not in p.out, p.out
    assert LEFT not in h.tool("boxes-stay").out and "会社へ移した記録は無い" not in h.tool("boxes-erase").out
    h = Hon(os.path.join(t, "無い")); assert LEFT not in h.tool("boxes-stay").out and "会社へ移した記録は無い" in h.tool("boxes-erase").out


def 会社の側にだけ在る文は写しかけでも紙に書き出してから聞く(t):
    # ① 写しかけの後に、別の PC が同じ棚で取り込みを始めた（紙と保存で比べる今までの道へ戻る）
    h = Hon(os.path.join(t, "別のPC")); _写しかけ(h); d = h.db(); s = next(iter(d["shelves"].values())); s.update(state="取り込み中", reason=None); s["回"] += 1; h.db(**d); _書き出して聞く(h)
    # ② 1 度正本になってから戻し、移し直しの途中で切れた。この PC が置いた文でも、紙にも保存にも無ければ消さない
    h = Hon(os.path.join(t, "正本だった")); assert h.tool("boxes-move").returncode == 0 and h.tool("boxes-back").returncode == 0; _写しかけ(h)
    import honjin_boxes as b
    assert b.load(b.shared_path(h.hj)).get("importing") and next(iter(h.db()["shelves"].values()))["at"]; _書き出して聞く(h)


MORE = "会社の中での書き足し"
FIELDS = [(stage, f) for stage in ("箱", "紙") for f in ("requirements", "now_text", "next", "reply_place", "title")]


def _書き足す(d, stage, field, state):
    """社の口の決まりのまま、名指しした段の 1 行の 1 つの欄へ書き足す（棚が書ける形の間に書かれ、その後で state の形になった）"""
    s = next(iter(d["shelves"].values())); b = next(b for b in d["boxes"] if b["content"]["stage"] == stage and b["state"] in OPEN)
    s["state"] = "表"
    box_rules(d, "write_box", {"box": b["id"], "expect_version": b["version"], "seat": b["seat_id"] or "0" * 8,
                               **({"content": {**b["content"], field: b["content"][field] + MORE + "\n"}} if field in b["content"] else {field: MORE})})
    s["state"] = state
    return d


def _どの欄でも書き出してから聞く(h):
    """箱と受付の、書き足せる欄を 1 つずつ。無ければ、いつもどおり聞く"""
    was = h.db(); state = next(iter(was["shelves"].values()))["state"]; p = h.tool("boxes-erase"); assert ASK in p.out and "書き出し" not in p.out, p.out
    for stage, field in FIELDS:
        h.db(**_書き足す(json.loads(json.dumps(was)), stage, field, state))
        try:
            names = _書き出して聞く(h, stay=False); assert len(names) == 1 and MORE in h.get(names[0]), names
        except AssertionError as e:
            raise AssertionError(f"{stage} の {field}: {e}")


def 会社の中で書き足した分は写しかけでも紙に書き出してから聞く(t):
    h = Hon(t); _写しかけ(h, False, 3); d = h.db(); s = next(iter(d["shelves"].values())); b = d["boxes"][0]; assert s["state"] == "止まった" and h.tool("boxes-stay").returncode == 0
    try:                                                  # 止まった棚には、社が誰にも書かせない。止まった印を社に残せず 取り込み中 のままなら書ける
        box_rules(d, "write_box", {"box": b["id"], "expect_version": b["version"], "seat": b["seat_id"] or "0" * 8, "next": MORE}); raise AssertionError("止まった棚に書けた")
    except No as e:
        assert "OPS_BOX_NOT_YOURS" in str(e.args), e.args
    s.update(state="取り込み中", reason=None); h.db(**d); _どの欄でも書き出してから聞く(h)


def 会社の中で書き足した分はふつうの消す手でも紙に書き出してから聞く(t):
    """1 度正本になった棚を、紙へ戻した後"""
    h = Hon(t); assert h.tool("boxes-move").returncode == 0 and h.tool("boxes-back").returncode == 0; _どの欄でも書き出してから聞く(h)


def 会社の中で書き足した分は受付の紙を直した保存でも残る(t):
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; d = h.db()
    for f in ("now_text", "next", "reply_place", "title"):
        _書き足す(d, "紙", f, "表")
    h.db(**d); import honjin_boxes as b
    x = next(x for x in d["boxes"] if x["content"]["now_text"].endswith(MORE + "\n") and x["content"]["stage"] == "紙"); rel = b.rel_of("紙", b.Table.name("紙", x["slug"]))
    now = lambda: next(y for y in h.db()["boxes"] if y["id"] == x["id"])
    h.put(rel, "はじめに足した行\n" + h.get(rel)); p = h.save(); assert p.returncode == 1 and "pull-boxes" in p.err and now() == x, p.err      # 箱と同じ: 会社の方が新しければ、写してから
    p = h.tool("pull-boxes"); assert p.returncode == 0 and MORE in h.get(rel) and "はじめに足した行" in h.get(rel), p.out; p = h.save(); assert p.returncode == 0, p.err
    y = now(); assert "はじめに足した行" in y["content"]["requirements"] and y["content"]["now_text"] == x["content"]["now_text"] and all(y[k] == x[k] == MORE for k in ("next", "reply_place", "title")), y
    h.put(rel, h.get(rel).replace("次の 1 手: " + MORE, "次の 1 手: 会員が替えた")); assert h.save().returncode == 0 and now()["next"] == "会員が替えた"      # 節の中を直す・節ごと消す は、そのまま会社へ届く
    h.put(rel, "---\ntitle: 紙で替えた題\n---\n本文\n"); p = h.save(); y = now(); assert p.returncode == 0 and y["title"] == "紙で替えた題" and not y["next"] and y["content"]["now_text"] == "", (p.err, y)


# ---- 会社の中で書き足した分を、紙の終わりの節に持つ形（2026-12-24 の決め）。上の 2 本（…消す手でも消さない）は「紙に書き出して消せる」へ替える
def _受付に書き足す(h, state=None, only=None):
    """開いている受付の全部の、紙が持てない 4 欄（only なら 1 つ）へ書き足す → {受付の名: [足した字]}"""
    d = h.db(); s = next(iter(d["shelves"].values())); was, s["state"], out = s["state"], "表", {}
    for b in d["boxes"]:
        if b["content"]["stage"] != "紙" or b["state"] not in OPEN:
            continue
        add = {f: f"{MORE}-{f}-{b['slug'][3:]}" for f in ("now_text", "next", "reply_place", "title") if only in (None, f)}; out[b["slug"][3:]] = list(add.values())
        box_rules(d, "write_box", {"box": b["id"], "expect_version": b["version"], "seat": b["seat_id"] or "0" * 8,
                                   **({"content": {**b["content"], "now_text": add.pop("now_text") + "\n"}} if "now_text" in add else {}), **add})
    s["state"] = state or was; h.db(**d); assert out
    return out


def _画面の手だけで消せる(h, adds, back=True):
    """戻す → 消す（1 回聞く）だけで消せる。足した字は 1 つ残らず手元の紙に在り、もう 1 度撃っても紙は増えない・変わらない"""
    seen = []
    for _ in range(2):
        if back:
            p = h.tool("boxes-back"); assert p.returncode == 0, p.out
        p = h.tool("boxes-erase"); assert p.returncode == 0 and ASK in p.out, p.out
        seen.append({os.path.join(d, r): open(os.path.join(d, r), "rb").read() for top in ("00朝廷", "08プロジェクト", "09アーカイブ") for d, _, fs in os.walk(h.path(top)) for r in fs if r.endswith(".md")})
    assert seen[0] == seen[1], "もう 1 度撃つと、紙が増えるか変わる"
    p = h.tool("boxes-erase", WORD(p)); assert p.returncode == 0 and h.db()["shelves"] == {}, p.out
    text = b"".join(seen[0].values()).decode("utf-8"); lost = [x for v in adds.values() for x in v if x not in text]; assert not lost, lost


def 書き足した分の節は1字も変えずに読み戻せる(t):
    import honjin_boxes as b, itertools
    T = b.Table; top, end = T.ADD_TOP, T.ADD_END
    for req in ("a", "a\n", "---\ntitle: x\n---\n本文\n\n", top + "題: 会員が書いた\n", "あ" + top + "題: 甲\n" + end, "---\r\ntitle: x\r\n---\r\n本文\r\n"):
        for v in itertools.product((None, "字", "改\\n行\n次", "今の様子:", "題: x"), repeat=4):
            cols, now = {k: x for k, x in zip(("title", "next", "reply_place"), v) if x}, v[3] or ""; text = T.add_on(req, cols, now)
            assert T.add_out(text) == ((req, cols, now) if cols or now else T.add_out(req)) and T.join({"state": "起案", **T.split("紙", "名", text)}) == text, (req, cols, now)
    # 会員が書いた似た行・後ろに書き足した・一部を消した・改行が替わった: 節と数えず、本文として 1 字も捨てない
    one = "本文" + top + "題: 甲\n" + end
    for text in (one + "後ろに書き足し\n", one[:-len(end)], one.replace("\n", "\r\n"), one.replace("（書き足す時は、この節より上に書く）", ""), one.replace("題: 甲", "知らない行"), one.replace("題: 甲", "題: "), "## 会社の中で書き足した分\n題: 甲\n", "<!-- 会社の中で書き足した分 -->\n"):
        assert T.add_out(text) == (text, {}, ""), text


def 書き足しの在る開いた受付は戻して消せる(t):
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; _画面の手だけで消せる(h, _受付に書き足す(h))


def 書き足しの在る終わった受付は戻して消せる(t):
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; adds = _受付に書き足す(h); os.makedirs(h.path("09アーカイブ/裁定"), exist_ok=True)
    assert h.tool("pull-boxes").returncode == 0 and h.save().returncode == 0      # 会社で直された箱と同じ: 最新を写してから片付ける
    for r in [r.replace(os.sep, "/") for r in h.papers() if r.startswith("00朝廷")]:
        os.replace(h.path(r), h.path("09アーカイブ/裁定/" + r.split("/")[-1]))
    p = h.save(); assert p.returncode == 0, p.err
    _画面の手だけで消せる(h, adds)


def 書き足しの在る写しかけは消せる(t):
    h = Hon(t); _写しかけ(h, False, 3); assert h.tool("boxes-stay").returncode == 0; _画面の手だけで消せる(h, _受付に書き足す(h, "取り込み中"), back=False)


def 会社の中で書き足した分は移し直しでも残る(t):
    """戻す → 受付の紙を直す → 移し直す。紙が持てない欄が、会社の側から消えない（欄を 1 つずつ）"""
    for f in ("now_text", "next", "reply_place", "title"):
        h = Hon(os.path.join(t, f)); assert h.tool("boxes-move").returncode == 0; adds = _受付に書き足す(h, only=f); assert h.tool("boxes-back").returncode == 0
        rel = next(r.replace(os.sep, "/") for r in h.papers() if r.startswith("00朝廷")); h.put(rel, h.get(rel).replace("\n", "\n紙の直し\n", 1)); assert h.save().returncode == 0
        p = h.tool("boxes-move"); assert p.returncode == 0, p.out
        now = json.dumps(h.db()["boxes"], ensure_ascii=False); lost = [x for v in adds.values() for x in v if x not in now]; assert "紙の直し" in now and not lost, (f, lost)


def 書き出せない文が在れば消す手へ進まない(t):
    """片付ける所に紙を書けない時は、聞かずに 1 行で断る。前の語を渡しても消えない。直れば消せる"""
    h = Hon(t); assert h.tool("boxes-move").returncode == 0 and h.tool("boxes-back").returncode == 0; w = WORD(h.tool("boxes-erase")); adds = _受付に書き足す(h, "紙へ戻した"); rows = h.db()["boxes"]
    os.makedirs(h.path("09アーカイブ"), exist_ok=True); open(h.path("09アーカイブ/裁定"), "w").close()      # フォルダを作れない（どの OS でも同じに落ちる）
    for a in ((), (w,)):
        p = h.tool("boxes-erase", *a); assert p.returncode == 1 and ASK not in p.out and "書き出せない" in p.out and "書き出せなかった文が在る" in p.out and "manage_shelf:erase" not in h.db()["calls"] and h.db()["boxes"] == rows, p.out
    os.unlink(h.path("09アーカイブ/裁定")); _画面の手だけで消せる(h, adds, back=False)


def 書き足した分は受付を箱に上げても残る(t):
    """写す → 保存 → 受付の紙の文をそのまま箱へ。節の中身は、会社の箱の文に 1 字も落ちずに在る"""
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; adds = _受付に書き足す(h); assert h.tool("pull-boxes").returncode == 0 and h.save().returncode == 0
    rel, new = "00朝廷/問い合わせ の件.md", "2000-03-01-上げた件"; body = h.get(rel); os.unlink(h.path(rel)); h.put(f"08プロジェクト/{new}/status.md", paper("上げた件", body=body)); p = h.save(); assert p.returncode == 0, p.err
    b = next(b for b in h.db()["boxes"] if b["slug"] == new); assert body in b["content"]["now_text"] and all(x in body for x in adds["問い合わせ%20の件"]), b
    _画面の手だけで消せる(h, adds)


def 本文の題だけ替わった受付も消せる(t):
    h = Hon(t); h.put("00朝廷/甲.md", "---\ntitle: 甲\n---\n本文\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0; d = h.db(); b = next(b for b in d["boxes"] if b["slug"] == "受付-甲")
    box_rules(d, "write_box", {"box": b["id"], "expect_version": b["version"], "seat": "0" * 8, "content": {**b["content"], "requirements": "---\ntitle: 甲の新しい題\n---\n会社で直した\n"}}); h.db(**d)
    assert h.tool("pull-boxes").returncode == 0 and "会社で直した" in h.get("00朝廷/甲.md") and h.save().returncode == 0; h.put("00朝廷/甲.md", h.get("00朝廷/甲.md") + "もう 1 行\n"); assert h.save().returncode == 0
    _画面の手だけで消せる(h, {"甲": ["もう 1 行"]})


def 題の両端の見えない字では断らない(t):
    h = Hon(t)
    for i, x in enumerate("\ufeff\u00a0\u3000\u2028"):
        h.put(f"00朝廷/見えない{i}.md", f"---\ntitle: {x}題{i}{x}\n---\n本文\n")
    assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0; _画面の手だけで消せる(h, {})


def 会社の中で書き足した分は紙のままに変わっても残る(t):
    """紙のまま の行は何も持てない。書き足しは、先に紙へ写っていなければ行を替えずに止まり、写っていれば紙に残る（保存で長くなった・移し直しで社に断られた）"""
    import honjin_boxes as b
    for name in ("長い", "断られる"):
        h = Hon(os.path.join(t, name)); assert h.tool("boxes-move").returncode == 0; adds = _受付に書き足す(h); h.db(refuse="社だけが断る字"); was = h.db()["boxes"]
        slug, words = next(iter(adds.items())); rel = b.rel_of("紙", b.Table.name("紙", "受付-" + slug)); more = LONG if name == "長い" else "社だけが断る字\n"
        grow = lambda: h.put(rel, h.get(rel).replace("\n", "\n" + more, 1))
        if name == "長い":                                 # まだ写していない紙では、行を替えない
            old = h.get(rel); grow(); p = h.save(); assert p.returncode and "会社の表の方が新しい: " + rel in p.err and h.db()["boxes"] == was, p.err
            h.put(rel, old); h.git("add", "--", rel); p = h.tool("pull-boxes"); assert p.returncode == 0, p.out
        else:
            assert h.tool("boxes-back").returncode == 0
        grow(); p = h.save(); assert p.returncode == 0, p.err
        if name == "断られる":
            p = h.tool("boxes-move"); assert p.returncode == 0, p.out
        live = [x for x in h.db()["boxes"] if x["state"] in OPEN and x["slug"].startswith("受付-" + slug)]
        assert [x["content"]["stage"] for x in live] == ["紙のまま"] and all(w in h.get(rel) for w in words) and h.git("status", "--porcelain", "--", rel).out == "", (live, h.get(rel)[-600:])


def 二台の片方で消す(t):
    """同じ会員の 2 台（HOME も機体の名も別・片方は写し、片方は受け取った本陣）。1 台で消した後、もう 1 台は紙の形に戻って続けられる"""
    say = "会社の中の分は消されました。このパソコンの記録はそのままです"; r1 = "08プロジェクト/2000-01-01-が/status.md"
    word = lambda p: re.search(r"boxes-erase <本陣> ([0-9a-f]{8})", p.out).group(1)
    for i, how in enumerate(("写し", "受け取った")):
        d = os.path.join(t, str(i)); a = Hon(d); assert a.tool("boxes-move").returncode == 0
        if how == "写し":
            b = Hon(d, "b", clone=a); home = os.path.join(d, "b", "home"); os.makedirs(home); b.env.update(HOME=home, USERPROFILE=home, HOSTNAME="b", COMPUTERNAME="b")
        else:
            b = Hon(d, "b", bare=True); assert b.tool("boxes-receive").returncode == 0
        b.put(r1, paper("が", body="2 台目で直した\n")); p = b.save(); assert p.returncode == 0, p.err
        # 1 台目で戻す（2 台目の直しも受け取る）→ 消す
        p = a.tool("boxes-back"); assert p.returncode == 0 and a.get(r1).endswith("2 台目で直した\n"), p.out
        b.put("00朝廷/戻した後.md", "x\n"); p = b.save(); assert p.returncode != 0 and "別の PC で紙へ戻してある" in p.err, p.err
        assert a.tool("boxes-erase", word(p2 := a.tool("boxes-erase"))).returncode == 0 and a.db()["shelves"] == {}, p2.out
        # 別の会社・別の人の口座からは「消された」と言わない（保存も止まる）
        q = subprocess.run(["sh", "scripts/git-hooks/pre-commit-box-table.sh"], cwd=b.hj, env={**b.env, "FAKE_WHO": "別の会社"}, capture_output=True); assert q.returncode != 0 and say not in q.stderr.decode()
        # 2 台目: 保存は通り、1 回だけ知らせる。紙は 1 字も変わらず、会社へは 1 件も上がらない
        was = b.bytes(); p = b.save(); assert p.returncode == 0 and p.err.count(say) == 1 and b.bytes() == was, p.err
        n = len(b.db()["calls"]); b.put(r1, paper("が", body="紙だけで続ける\n")); p = b.save(); assert p.returncode == 0 and say not in p.err, p.err
        b.works(); assert b.tool("after-refresh", default="自動").returncode == 0 and b.tool("boxes-erase").returncode == 0
        assert len(b.db()["calls"]) == n and b.db()["shelves"] == {} and b.db()["boxes"] == [], "消した後に会社へ上げ直した"
        # 自分で選べば、また移せる（古い「消された」は新しい印に効かない）
        p = b.tool("boxes-move"); assert p.returncode == 0 and b.mark["選び"] == "移す", p.out
        b.put(r1, paper("が", body="移し直した後\n")); assert b.save().returncode == 0 and b.live()["2000-01-01-が"].endswith("移し直した後\n")
    # 2 台目が保存でなく、最新の写し・紙へ戻す から気付いても同じ
    for i, cmd in enumerate(("pull-boxes", "boxes-back", "boxes-erase")):
        d = os.path.join(t, "口" + str(i)); a = Hon(d); assert a.tool("boxes-move").returncode == 0; b = Hon(d, "b", clone=a)
        assert a.tool("boxes-erase", word(a.tool("boxes-back"))).returncode == 0
        was = b.bytes(); p = b.tool(cmd); assert p.returncode == 0 and say in p.out and b.bytes() == was, p.out


def 別のPCが移す途中で消しても相手は紙のまま続けられる(t):
    """2 台目が移し直す途中で切れている間に、1 台目で消す。2 台目の文は 1 台目の紙に残り、2 台目は紙が 1 字も変わらず、保存も更新も通り、黙って上げ直さない"""
    r1 = "08プロジェクト/2000-01-01-が/status.md"
    for state in ("止まった", "取り込み中"):              # 切れたと社へ言えた・言えずに落ちた
        d = os.path.join(t, state); a = Hon(d); assert a.tool("boxes-move").returncode == 0 and a.tool("boxes-back").returncode == 0; b = Hon(d, "b", clone=a)
        home = os.path.join(d, "b", "home"); os.makedirs(home); b.env.update(HOME=home, USERPROFILE=home, HOSTNAME="b", COMPUTERNAME="b")
        b.put(r1, paper("が", body="2 台目だけの文\n")); b.put("00朝廷/2 台目の件.md", "件\n"); b.put("00朝廷/2 台目の件 2.md", "件\n"); assert b.save().returncode == 0
        b.db(fault={**CUT, "skip": 1, "先に着く": "2 台目だけの文"}); assert b.tool("boxes-move").returncode == 1; x = b.db(); next(iter(x["shelves"].values()))["state"] = state; b.db(**{**x, "fault": None}); assert "2 台目だけの文" in str(x["boxes"])
        old = a.bytes(); p = a.tool("boxes-erase"); assert p.returncode == 0 and ASK in p.out and "件を、先に紙へ" in p.out and a.bytes() == old and "2 台目だけの文" in a.get("09アーカイブ/案件/2000-01-01-が（会社の中の分）/status.md"), p.out
        p = a.tool("boxes-erase", WORD(p)); assert p.returncode == 0 and a.db()["shelves"] == {}, p.out
        was = b.bytes()
        for _ in range(2):
            p = b.tool("after-refresh", default="自動"); assert p.returncode == 0 and b.bytes() == was and b.db()["shelves"] == {} and b.db()["boxes"] == [], p.out
        b.put(r1, paper("が", body="2 台目の続き\n")); p = b.save(); assert p.returncode == 0 and b.db()["boxes"] == [], p.err
        p = b.tool("boxes-move"); assert p.returncode == 0 and b.mark["選び"] == "移す" and b.live()["2000-01-01-が"].endswith("2 台目の続き\n"), p.out


def 書けなければ保存を止める(t):
    h = Hon(t); assert h.tool("boxes-move").returncode == 0
    rel, head = "08プロジェクト/2000-01-01-が/status.md", h.git("rev-parse", "HEAD").out
    for tool in ("manage_shelf:status", "write_box"):
        h.db(fault={"on": tool, "kind": "届かない"}); h.put(rel, paper("が", body=f"{tool} で落ちる\n"))
        p = h.save(); assert p.returncode != 0 and "書けていない" in p.err and h.git("rev-parse", "HEAD").out == head, p.err
    h.db(fault={"on": "write_box", "kind": "返事だけ消える"}); p = h.save(); assert p.returncode != 0
    h.db(fault=None); p = h.save(); assert p.returncode == 0, p.err     # 書けていたのに返事だけ消えた＝もう一度保存すれば通る
    assert h.live()["2000-01-01-が"] == h.get(rel)
    # 受付を片づける途中で切れても、もう一度保存すれば表に開いたまま残らない
    h.db(fault={"on": "close_box", "kind": "届かない"}); desk = "00朝廷/問い合わせ の件.md"
    os.makedirs(h.path("09アーカイブ/裁定")); os.replace(h.path(desk), h.path("09アーカイブ/裁定/問い合わせ の件.md"))
    p = h.save(); assert p.returncode != 0 and "受付-問い合わせ%20の件" in h.live(), p.err
    h.db(fault=None); p = h.save(); assert p.returncode == 0 and "受付-問い合わせ%20の件" not in h.live(), p.err
    # ほかの門で落ちる紙は表へ出さない（会員の門 1 本を足して落とす）
    local = os.path.join(h.os, "scripts", "local", "git-hooks"); os.makedirs(local)
    with open(os.path.join(local, "x.sh"), "w") as f:
        f.write("exit 1\n")
    n = len(h.db()["calls"]); h.put(rel, paper("が", body="出してはいけない\n")); assert h.save().returncode != 0 and len(h.db()["calls"]) == n
    os.unlink(os.path.join(local, "x.sh"))
    # 印の紙だけ消えた写しでは、黙って紙だけに残さない
    os.unlink(h.path("08プロジェクト/.本文は社の表.json"))
    p = h.save(); assert p.returncode != 0 and "印の紙" in p.err, p.err
    # 箱に触れない保存は口を撃たずに通る
    h.git("checkout", "HEAD", "--", "08プロジェクト"); h.put(".gitignore", h.get(".gitignore") + "x\n")
    n = len(h.db()["calls"]); assert h.save().returncode == 0 and len(h.db()["calls"]) == n


def 二台の本陣(t):
    a = Hon(t); assert a.tool("boxes-move").returncode == 0
    b = Hon(t, "b", clone=a)
    r1, r2 = "08プロジェクト/2000-01-01-が/status.md", "08プロジェクト/2000-01-02-b/status.md"
    lines = "".join(f"行{i}\n" for i in range(9))
    a.put(r1, paper("が", body=lines)); a.put(r2, paper("b", "起案", "a が直した\n")); p = a.save(); assert p.returncode == 0, p.err
    # 古い写しからの上書きは 1 件も書かずに止まる
    live = a.live(); b.put(r1, paper("が", body="古い写しから\n")); b.put("00朝廷/b の件.md", "b\n")
    p = b.save(); assert p.returncode != 0 and "pull-boxes" in p.err and b.live() == live, p.err
    b.git("reset", "-q"); b.git("checkout", "--", r1)
    p = b.tool("pull-boxes"); assert p.returncode == 0 and b.get(r1) == a.get(r1) and b.get(r2) == a.get(r2) and "boxes-move" not in p.out, p.out
    assert os.path.exists(b.path("00朝廷/b の件.md")), "表に無い手元の紙を消した"
    p = b.save(); assert p.returncode == 0, p.err
    # 離れた行の直しは混ざり、同じ行の直しは印が付いて、直すまで保存できない
    a.put(r1, a.get(r1).replace("行0", "a の行")); p = a.save(); assert p.returncode == 0, p.err
    b.put(r1, b.get(r1).replace("行8", "b の行")); assert b.tool("pull-boxes").returncode == 0
    assert "a の行" in b.get(r1) and "b の行" in b.get(r1); assert b.save().returncode == 0 and "b の行" in b.live()["2000-01-01-が"]
    a.put(r1, a.get(r1).replace("行8", "a も直した")); p = a.save(); assert p.returncode != 0
    a.git("reset", "-q"); p = a.tool("pull-boxes"); assert p.returncode == 1 and "<<<<<<<" in a.get(r1) and "boxes-move" not in p.out, p.out
    p = a.save(); assert p.returncode != 0 and "ぶつかった所" in p.err, p.err
    a.put(r1, b.get(r1).replace("b の行", "2 人で決めた行")); p = a.save(); assert p.returncode == 0, p.err
    # 印を受け取っていない別の写しは、移し直して上書きしない
    c = Hon(t, "c", clone=a); c.git("rm", "-q", "--cached", "08プロジェクト/.本文は社の表.json"); os.unlink(c.path("08プロジェクト/.本文は社の表.json"))
    c.put(r1, paper("が", body="とても古い\n")); live = c.live()
    p = c.tool("boxes-move"); assert p.returncode == 1 and "別の PC で、もう会社の表へ移してある" in p.out and LATER not in p.out and c.live() == live and c.mark is None, p.out


def 改行がCRLFの本陣(t):
    h = Hon(t); h.git("config", "core.autocrlf", "true")
    rel = "08プロジェクト/2000-01-01-が/status.md"
    crlf = h.get(rel).replace("\n", "\r\n"); h.put(rel, crlf)
    assert h.tool("boxes-move").returncode == 0 and h.get(rel) == crlf and "\r" not in h.live()["2000-01-01-が"]
    h.put(rel, crlf + "続き\r\n"); p = h.save(); assert p.returncode == 0, p.err
    d = h.db(); next(b for b in d["boxes"] if b["slug"] == "2000-01-01-が")["content"]["now_text"] += "表で足した\n"; h.db(**d)
    assert h.tool("pull-boxes").returncode == 0 and h.get(rel) == crlf + "続き\r\n表で足した\r\n", h.get(rel)


B2, N2 = "08プロジェクト/2000-01-02-b/status.md", "08プロジェクト/2000-01-09-n/status.md"      # 2 台で直す箱・2 台目だけの箱
BODY = lambda x, y: paper("b", "起案", x + "\n" + "間\n" * 9 + y + "\n")
開いた文 = lambda h: {b["slug"]: b["content"]["now_text"] for b in h.db()["boxes"] if b["state"] != "完了"}


def _二台(t):
    """表へ移した 2 台。どちらも箱 b の同じ文を持つ"""
    a = Hon(t); a.put(B2, BODY("上の行", "下の行")); a.save(); assert a.tool("boxes-move").returncode == 0
    b = Hon(t, "b", clone=a); assert b.tool("pull-boxes").returncode == 0; return a, b


def 書きかけの紙が在れば戻さずに止まる(t):
    """紙に出せない文を残したまま「戻した」と言わない。案内のとおりに揃えて戻し、移し直しても、2 台目の文が会社に残る"""
    a, b = _二台(t); a.put(B2, ""); b.put(B2, BODY("上の行", "二台目の文")); assert b.save().returncode == 0
    shelf, mark = next(iter(a.db()["shelves"])), a.mark; p = a.tool("boxes-back")
    assert p.returncode == 1 and "何も変えていない" in p.out and B2 in p.out and "戻しました" not in p.out and a.mark == mark and a.get(B2) == "" and a.db()["shelves"][shelf]["state"] == "表", p.out
    a.put(B2, BODY("一台目の文", "下の行")); assert a.tool("pull-boxes").returncode == 0 and a.save().returncode == 0; p = a.tool("boxes-back"); assert p.returncode == 0 and "も消しますか" in p.out, p.out
    p = a.tool("boxes-move"); assert p.returncode == 0 and 開いた文(a)["2000-01-02-b"].endswith(BODY("一台目の文", "二台目の文").split("---\n", 2)[2]), p.out


def 別のPCが紙に残した物は戻す時に名を言う(t):
    a, b = _二台(t); b.put(B2, paper("b", body="長" * 500_100)); assert b.save().returncode == 0
    p = a.tool("boxes-back"); assert p.returncode == 0 and "1 件は、別のパソコンの紙だけに在る記録" in p.out and B2 in p.out, p.out
    c = Hon(os.path.join(t, "1 台")); c.put(B2, paper("b", body="長" * 500_100)); c.save(); assert c.tool("boxes-move").returncode == 0      # 対照: 自分で残した分は言わない
    p = c.tool("boxes-back"); assert p.returncode == 0 and "別のパソコンの紙だけ" not in p.out, p.out


def ぶつかった時に会社の文を1枚残す(t):
    a, b = _二台(t); b.put(B2, BODY("二台目の文", "下の行")); assert b.save().returncode == 0
    a.put(B2, BODY("一台目の文", "下の行")); p = a.tool("pull-boxes"); assert p.returncode == 1 and "会社の表の文を 1 枚残した: " in p.out, p.out
    with open(re.search(r"1 枚残した: (.+)", p.out).group(1).strip(), encoding="utf-8", newline="") as f:
        assert f.read() == BODY("二台目の文", "下の行")
    b.put(B2, BODY("二台目の文", "また直す")); assert b.save().returncode == 0; a.git("checkout", "--", B2); p = a.tool("pull-boxes"); assert p.returncode == 0 and "1 枚残した" not in p.out, p.out      # 対照: ぶつからなければ残さない


def 別のPCで閉じた箱を開き直したら言う(t):
    a, b = _二台(t); os.makedirs(b.path("09アーカイブ/案件"), exist_ok=True); os.replace(b.path(os.path.dirname(B2)), b.path("09アーカイブ/案件/2000-01-02-b")); assert b.save().returncode == 0
    a.put(B2, BODY("一台目の文", "下の行")); p = a.save(); assert p.returncode == 0 and p.err.count("別の PC で閉じた箱を開き直した") == 1 and B2 in p.err, p.err
    a.put(B2, BODY("一台目の文", "続き")); a.put(N2, paper("n", "起案")); p = a.save(); assert p.returncode == 0 and "開き直した" not in p.err, p.err      # 対照: 2 度目と、新しい箱


def 移し直しはまだ見ていない文を上書きしない(t):
    """2 台とも戻す → 2 台目だけが直して移し、また戻す → 1 台目が古い紙で移す。止まって、取り込めば移せる（行き止まりにならない）"""
    a, b = _二台(t); assert a.tool("boxes-back").returncode == b.tool("boxes-back").returncode == 0
    a.put(B2, BODY("一台目の文", "下の行")); assert a.save().returncode == 0
    b.put(B2, BODY("上の行", "二台目の文")); b.put(N2, paper("n", "起案", "二台目だけの箱\n")); assert b.save().returncode == 0 and b.tool("boxes-move").returncode == 0 and b.tool("boxes-back").returncode == 0
    was, papers, mark = 開いた文(a), a.papers(), a.mark
    for _ in range(2):                                    # 2 回撃っても同じ
        p = a.tool("boxes-move"); assert p.returncode == 1 and "まだ見ていない文が 2 件" in p.out and B2 in p.out and N2 in p.out and "pull-boxes" in p.out and LATER not in p.out and a.note()["want"] and 開いた文(a) == was and a.papers() == papers, p.out
    p = a.tool("pull-boxes"); assert p.returncode == 0 and a.get(B2) == BODY("一台目の文", "二台目の文") and a.get(N2) == b.get(N2) and a.mark == mark and not a.note().get("on") and p.out.strip().endswith(NEXT), p.out
    assert a.save().returncode == 0; p = a.tool("boxes-move"); assert p.returncode == 0 and a.mark["選び"] == "移す", p.out
    now = 開いた文(a); assert "一台目の文" in now["2000-01-02-b"] and "二台目の文" in now["2000-01-02-b"] and "二台目だけの箱" in now["2000-01-09-n"] and len(now) == len(was), now


def 戻したままの人の取り込みでは移す手を言わない(t):
    """「移して」と頼まれて止まった間だけ言う。もう一度「戻して」と頼まれたら、また言わない"""
    a, b = _二台(t); assert a.tool("boxes-back").returncode == b.tool("boxes-back").returncode == 0
    def 二台目(w): b.put(B2, BODY(w, "下の行")); assert b.save().returncode == 0 and b.tool("boxes-move").returncode == 0 and b.tool("boxes-back").returncode == 0
    p = a.tool("pull-boxes"); assert p.returncode == 0 and "変わった紙 0 件" in p.out and "boxes-move" not in p.out, p.out
    二台目("一つ目"); p = a.tool("pull-boxes"); assert p.returncode == 0 and "変わった紙 1 件" in p.out and "boxes-move" not in p.out and "一つ目" in a.get(B2) and a.save().returncode == 0, p.out
    二台目("二つ目"); assert a.tool("boxes-move").returncode == 1; p = a.tool("pull-boxes"); assert p.returncode == 0 and p.out.strip().endswith(NEXT) and a.save().returncode == 0, p.out
    assert a.tool("boxes-back").returncode == 0; p = a.tool("pull-boxes"); assert p.returncode == 0 and "boxes-move" not in p.out, p.out
    二台目("三つ目"); assert a.tool("boxes-move").returncode == 1 and a.tool("boxes-stay").returncode == 0; p = a.tool("pull-boxes"); assert p.returncode == 0 and "三つ目" in a.get(B2) and "boxes-move" not in p.out, p.out


def ぶつかった所が残る紙は名を全部言って移さない(t):
    a, b = _二台(t); a.put(N2, paper("n", "起案", "元の文\n")); assert a.save().returncode == 0 and b.tool("pull-boxes").returncode == 0 and b.save().returncode == 0
    assert a.tool("boxes-back").returncode == b.tool("boxes-back").returncode == 0
    for h, w in ((a, "一台目"), (b, "二台目")):
        h.put(B2, BODY(w, "下の行")); h.put(N2, paper("n", "起案", w + "\n")); assert h.save().returncode == 0
    assert b.tool("boxes-move").returncode == 0 and b.tool("boxes-back").returncode == 0; was = a.db()["boxes"]
    assert a.tool("boxes-move").returncode == 1; p = a.tool("pull-boxes"); assert p.returncode == 1 and all("<<<<<<<" in a.get(x) for x in (B2, N2)) and p.out.strip().endswith(NEXT), p.out
    p = a.tool("boxes-move"); assert p.returncode == 1 and "ぶつかった所" in p.out and "2 件" in p.out and B2 in p.out and N2 in p.out and LATER not in p.out and a.note()["want"] and a.db()["boxes"] == was, p.out
    a.put(B2, BODY("2 台で決めた文", "下の行")); a.put(N2, paper("n", "起案", "2 台で決めた文\n")); assert a.save().returncode == 0
    p = a.tool("boxes-move"); now = 開いた文(a); assert p.returncode == 0 and all("2 台で決めた文" in now[x] for x in ("2000-01-02-b", "2000-01-09-n")), p.out


def 取り込みの続きでも別のPCの文は上書きしない(t):
    """途中で切れる → 別の PC が 1 件を直し 1 件を足す → 撃ち直しは止まる。別の PC が触らなければ通る"""
    lost = lambda h, i: (h.db(fault={"on": "open_box", "kind": "返事だけ消える" if i else "届かない", "skip": i}), h.tool("boxes-move"), h.db(fault=None))[1].returncode
    for other in (False, True):
        a, b = _二台(os.path.join(t, str(other))); assert a.tool("boxes-back").returncode == b.tool("boxes-back").returncode == 0 and "importing" not in a.note()
        a.put(B2, BODY("一台目の文", "下の行")); a.save(); assert lost(a, 0) == 1 and a.note()["importing"]
        if not other:
            p = a.tool("boxes-move"); assert p.returncode == 0 and "一台目の文" in 開いた文(a)["2000-01-02-b"] and "importing" not in a.note(), p.out; continue
        b.put(B2, BODY("上の行", "二台目の文")); b.put(N2, paper("n", "起案", "二台目だけの箱\n")); b.save(); assert lost(b, 1) == 1      # 2 件とも置いた所で切れた
        was = 開いた文(a); assert "二台目の文" in was["2000-01-02-b"] and "二台目だけの箱" in was["2000-01-09-n"], was
        p = a.tool("boxes-move"); assert p.returncode == 1 and "まだ見ていない文が 2 件" in p.out and B2 in p.out and N2 in p.out and 開いた文(a) == was, p.out
        assert a.tool("pull-boxes").returncode == 0 and a.save().returncode == 0; p = a.tool("boxes-move"); now = 開いた文(a); assert p.returncode == 0 and "一台目の文" in now["2000-01-02-b"] and "二台目の文" in now["2000-01-02-b"] and "2000-01-09-n" in now, p.out


def 戻した後の取り込みは新しい紙を古い文に戻さない(t):
    a = Hon(t); assert a.tool("boxes-move").returncode == 0 and a.tool("boxes-back").returncode == 0; a.put(B2, paper("b", "起案", "戻した後に直した\n")); assert a.save().returncode == 0
    was = a.papers(); p = a.tool("pull-boxes"); assert p.returncode == 0 and a.papers() == was and a.mark["選び"] == "断る", p.out
    n = Hon(os.path.join(t, "移していない")); p = n.tool("pull-boxes"); assert p.returncode == 1 and "紙が正本" in p.out, p.out      # 対照: 移した事が無い本陣では、今までどおり断る


def _移せる(h, *words):
    p = h.tool("boxes-move"); now = 開いた文(h)["2000-01-02-b"] or ""; assert p.returncode == 0 and all(w in now for w in words), p.out


def 移し直しは1台なら止めない(t):
    """戻した後に直す・片付ける・足す。自分で紙に残した分を短くする"""
    a = Hon(os.path.join(t, "1 台")); assert a.tool("boxes-move").returncode == 0 and a.tool("boxes-back").returncode == 0      # 直す・片付ける・足す
    for w in ("一", "二"):
        a.put(B2, paper("b", "起案", f"戻した後に直した {w}\n")); assert a.save().returncode == 0
    os.makedirs(a.path("09アーカイブ/案件"), exist_ok=True); os.replace(a.path("08プロジェクト/2000-01-01-が"), a.path("09アーカイブ/案件/2000-01-01-が")); a.put(N2, paper("n", "起案")); assert a.save().returncode == 0
    _移せる(a, "戻した後に直した 二"); assert "2000-01-01-が" not in 開いた文(a) and "2000-01-09-n" in 開いた文(a)
    a = Hon(os.path.join(t, "紙のまま")); a.put(B2, paper("b", body="長" * 500_100)); a.save(); assert a.tool("boxes-move").returncode == 0 and a.tool("boxes-back").returncode == 0
    a.put(B2, paper("b", "起案", "短くした\n")); assert a.save().returncode == 0; _移せる(a, "短くした")


def 移し直しは混ぜた後と受け取ったPCでも止めない(t):
    a, b = _二台(os.path.join(t, "混ぜる")); b.put(B2, BODY("上の行", "二台目の文")); assert b.save().returncode == 0      # 未保存の直しを混ぜて戻す
    a.put(B2, BODY("一台目の文", "下の行")); p = a.tool("boxes-back"); assert p.returncode == 0 and a.get(B2) == BODY("一台目の文", "二台目の文"), p.out
    a.put(B2, a.get(B2) + "さらに\n"); a.save(); _移せる(a, "一台目の文", "二台目の文", "さらに")
    a = Hon(os.path.join(t, "受け取り")); assert a.tool("boxes-move").returncode == 0 and a.tool("boxes-back").returncode == 0; c = Hon(os.path.join(t, "受け取り"), "c", bare=True)
    p = c.tool("boxes-receive", a.mark["棚"]); assert p.returncode == 0, p.out; c.put(B2, paper("b", "起案", "受け取って直した\n")); c.save(); _移せる(c, "受け取って直した")


def 移し直しは置く途中で切れた後でも止めない(t):
    for i in (0, 1, 3):                                   # 置く途中で切れ、保存していない紙をさらに直してから撃ち直す
        a = Hon(os.path.join(t, f"切れる{i}")); assert a.tool("boxes-move").returncode == 0 and a.tool("boxes-back").returncode == 0
        for n in range(6):
            a.put(f"08プロジェクト/2000-03-0{n + 1}-x/status.md", paper(f"x{n}", "起案"))
        a.put(B2, paper("b", "起案", "切れる前\n")); a.db(fault={"on": "open_box", "kind": "返事だけ消える", "skip": i}); assert a.tool("boxes-move").returncode == 1; a.db(fault=None)
        for n in range(6):
            a.put(f"08プロジェクト/2000-03-0{n + 1}-x/status.md", paper(f"x{n}", "起案", "切れた後\n"))
        a.put(B2, paper("b", "起案", "切れた後\n")); _移せる(a, "切れた後")


def 別のPCの紙が正本の記録は移し直しで止まる(t):
    a, b = _二台(t); b.put(B2, paper("b", body="長" * 500_100)); assert b.save().returncode == 0 and a.tool("boxes-back").returncode == 0
    p = a.tool("boxes-move"); assert p.returncode == 1 and "別の PC の紙が正本" in p.out and B2 in p.out and "取り込んでから移す" in p.out and LATER not in p.out and a.note()["want"] and [x["content"]["stage"] for x in a.db()["boxes"] if x["slug"].startswith("2000-01-02-b") and x["state"] != "完了"] == ["紙のまま"], p.out
    b.put(B2, paper("b", "起案", "二台目が短くした\n")); b.git("reset", "-q", "--soft", "HEAD"); a.git("fetch", "-q", b.hj); a.git("checkout", "FETCH_HEAD", "--", B2); a.git("commit", "-q", "--no-verify", "-m", "2 台目の紙を取り込んだ")
    p = a.tool("boxes-move"); assert p.returncode == 0, p.out      # その PC の保存を取り込んだ後は通る


LONG, AWAY = "長" * 500_100, "正本は別の PC の紙"


def _片付け(h, rel):
    os.makedirs(h.path("09アーカイブ/案件"), exist_ok=True); d = os.path.dirname(rel); os.replace(h.path(d), h.path("09アーカイブ/案件/" + d.split("/")[1])); return h.save()


def 別のPCの紙が正本の箱を古い紙で上書きしない(t):
    """1 台目で 紙のまま に変わった箱を、2 台目が 直す・片付ける・同じ名で新しく作る。git で写しただけの PC も、前に取り込んだ PC も止まる"""
    手 = {"直す": lambda b: (b.put(B2, BODY("二台目の文", "下の行")), b.save())[1], "片付ける": lambda b: _片付け(b, B2), "作る": lambda b: (b.put(N2, paper("n", "起案", "二台目が作った\n")), b.save())[1]}
    for i, (seen, (how, do)) in enumerate((x, y) for x in (False, True) for y in 手.items()):
        d = os.path.join(t, str(i)); rel = N2 if how == "作る" else B2
        if seen:
            a, b = _二台(d)
        else:
            a = Hon(d); a.put(B2, BODY("上の行", "下の行")); a.save(); assert a.tool("boxes-move").returncode == 0; b = Hon(d, "b", clone=a)
        a.put(rel, paper("x", body=LONG)); assert a.save().returncode == 0; was = a.db()["boxes"]
        p = b.tool("pull-boxes") if seen else None; assert not p or p.returncode == 0 and p.out.count(AWAY) == 1 and f"{AWAY}: {rel}" in p.out, p.out
        p = do(b); assert p.returncode and AWAY in p.err and rel in p.err and b.db()["boxes"] == was, (seen, how, p.err)
        # 1 台目が縮めて保存すると、2 台目でふつうに使える
        a.put(rel, paper("x", "起案", "一台目が短くした\n")); p = a.save(); assert p.returncode == 0, p.err
        b.git("reset", "-q", "--hard", "HEAD")
        if how == "作る" and os.path.exists(b.path(rel)):
            os.unlink(b.path(rel))
        p = b.tool("pull-boxes"); assert p.returncode == 0 and AWAY not in p.out and "一台目が短くした" in b.get(rel), p.out
        b.put(rel, paper("x", "起案", "二台目が続けた\n")); p = b.save(); assert p.returncode == 0 and "二台目が続けた" in 開いた文(b)[rel.split("/")[1]], p.err


def 長い紙をgitで取り込んだPCは止めない(t):
    """取り込んだ後に 1 台目がもう 1 度直していても、どの手でも 1 台目の文は 1 台目の紙に残る"""
    for how in ("縮める", "長いまま", "片付ける"):
        a, b = _二台(os.path.join(t, how)); a.put(B2, paper("b", body=LONG)); assert a.save().returncode == 0
        b.git("fetch", "-q", a.hj, "HEAD"); b.git("reset", "-q", "--hard", "FETCH_HEAD"); p = b.tool("pull-boxes"); assert p.returncode == 0 and AWAY not in p.out, p.out
        a.put(B2, paper("b", body=LONG + "一台目の続き\n")); assert a.save().returncode == 0; mine, was = a.get(B2), a.db()["boxes"]
        if how != "片付ける":
            b.put(B2, paper("b", body="二台目の文\n" if how == "縮める" else LONG + "二台目の続き\n"))
        p = b.save() if how != "片付ける" else _片付け(b, B2); assert p.returncode == 0 and AWAY not in p.err, p.err
        a.put(B2, paper("b", "実行中", "一台目が短くした\n") if how == "片付ける" else mine + "さらに\n"); p = a.save()
        if how == "縮める":
            assert p.returncode and "会社の表の方が新しい" in p.err and "二台目の文" in 開いた文(a)["2000-01-02-b"] and a.get(B2) == mine + "さらに\n", p.err
        elif how == "長いまま":
            assert p.returncode == 0 and a.db()["boxes"] == was and a.get(B2) == mine + "さらに\n" and "二台目の続き" in b.get(B2), p.err
        else:
            assert p.returncode == 0 and "一台目が短くした" in 開いた文(a)["2000-01-02-b%232"], p.err


def 紙に残したPCは何度でも直せる(t):
    """長い紙・社だけが断る紙・移す前から長く、まだ保存していない紙。どれも同じ PC なら、直す・また長くする・縮める・片付ける が止まらない"""
    for i, bad in enumerate((LONG, "社だけが断る字\n")):
        a = Hon(os.path.join(t, str(i))); a.db(refuse="社だけが断る字")
        if i:                                             # 移す時にもう断られる
            a.put(B2, paper("b", "起案", bad)); a.save()
        assert a.tool("boxes-move").returncode == 0
        for n in range(3):
            a.put(B2, paper("b", "起案", bad + f"{n}\n")); p = a.save(); assert p.returncode == 0 and AWAY not in p.err, p.err
            p = a.tool("pull-boxes"); assert p.returncode == 0 and AWAY not in p.out, p.out
            if n != 1:                                    # 2 度目は縮めずに、もう一度直す
                a.put(B2, paper("b", "起案", f"短くした {n}\n")); p = a.save(); assert p.returncode == 0 and f"短くした {n}" in 開いた文(a)["2000-01-02-b"], p.err
        a.put(B2, paper("b", "起案", bad)); assert a.save().returncode == 0; p = _片付け(a, B2); assert p.returncode == 0 and "2000-01-02-b" not in 開いた文(a), p.err
    a = Hon(os.path.join(t, "未保存")); a.put(B2, paper("b", "起案", LONG)); p = a.tool("boxes-move"); assert p.returncode == 0, p.out
    a.put(B2, paper("b", "起案", "短くした\n")); p = a.save(); assert p.returncode == 0 and "短くした" in 開いた文(a)["2000-01-02-b"], p.err


def 紙のままにしたPCがもう無い時に続けられる(t):
    """止めた文のとおりに、戻す → 名前を変えて保存 → 移し直す"""
    a, b = _二台(t); a.put(B2, paper("b", body=LONG)); assert a.save().returncode == 0
    b.put(B2, BODY("二台目の文", "下の行")); assert b.save().returncode; p = b.tool("boxes-back"); assert p.returncode == 0, p.out
    os.replace(b.path(os.path.dirname(B2)), b.path("08プロジェクト/2000-01-02-b2")); assert b.save().returncode == 0; p = b.tool("boxes-move")
    now = 開いた文(b); assert p.returncode == 0 and "二台目の文" in now["2000-01-02-b2"] and "2000-01-02-b" not in now, p.out
    b.put(B2.replace("-b/", "-b2/"), paper("b", "起案", "続けた\n")); p = b.save(); assert p.returncode == 0, p.err


def 同じ文をそれぞれ保存して合流しても移し直せる(t):
    """2 台が同じ文をそれぞれ取り込んで保存し、git で合流すると、同じ文が保存に 2 度出る"""
    a, b = _二台(t); a.put(B2, BODY("会社の 1", "下の行")); assert a.save().returncode == 0 and b.tool("pull-boxes").returncode == 0 and b.save().returncode == 0
    a.put(B2, BODY("会社の 2", "下の行")); assert a.save().returncode == 0 and a.tool("boxes-back").returncode == 0; a.put(B2, BODY("戻した後の文", "下の行")); assert a.save().returncode == 0
    b.git("fetch", "-q", a.hj, "HEAD"); p = b.git("merge", "-q", "--no-edit", "FETCH_HEAD", check=False)
    if p.returncode:                                      # 同じ所の直しは git でもぶつかる: 1 台目の紙を採る
        b.git("checkout", "--theirs", "--", B2); b.git("add", "--", B2); b.git("commit", "-q", "--no-edit")
    assert b.get(B2) == a.get(B2) and "会社の 2" in 開いた文(b)["2000-01-02-b"]; _移せる(b, "戻した後の文")


def 間に別のPCが始めた取り込みは続きと数えない(t):
    """2 台が同時に移し、2 台目が途中で切れる。間に 1 台目が置いた文を、2 台目が自分の続きとして上書きしない"""
    a, b = _二台(t); assert a.tool("boxes-back").returncode == b.tool("boxes-back").returncode == 0
    a.put(B2, BODY("一台目の文", "下の行")); a.save(); b.put(B2, BODY("上の行", "二台目の文")); b.save()
    b.db(fault={"on": "open_box", "kind": "間に始める", "skip": 0}); p = b.tool("boxes-move"); b.db(fault=None); assert p.returncode == 1, p.out
    d = b.db(); row = next(x for x in d["boxes"] if x["slug"] == "2000-01-02-b"); row["content"] = Table.split("箱", "2000-01-02-b", a.get(B2))["content"] | {"evidence_at": None}; row["version"] += 1; b.db(**d)
    was = b.db()["boxes"]; p = b.tool("boxes-move"); assert p.returncode == 1 and "まだ見ていない文が 1 件" in p.out and B2 in p.out and b.db()["boxes"] == was, p.out


def 移し終えた印を受け取ったら移す頼みを下ろす(t):
    a, b = _二台(t); assert a.tool("boxes-back").returncode == b.tool("boxes-back").returncode == 0
    b.put(B2, BODY("上の行", "二台目の文")); b.save(); assert b.tool("boxes-move").returncode == 0; mark = b.get("08プロジェクト/.本文は社の表.json")
    assert a.tool("boxes-move").returncode == 1 and a.note()["want"]
    a.put("08プロジェクト/.本文は社の表.json", mark); p = a.gate(); assert p.returncode == 0 and a.note()["on"] and "want" not in a.note(), p.err


def _数(h, *a, save=False):
    """道具（か保存）を 1 回撃つ間に、本文を引いた箱の数と、一覧の引き方 → (結果, 数, 引き方)"""
    h.db(**{"本文を引いた": 0, "読んだ": []}); p = h.save() if save else h.tool(*a); d = h.db(); return p, d["本文を引いた"], d["読んだ"]


def _箱を足す(h, n):
    for i in range(n):
        h.put(f"08プロジェクト/2000-06-0{i + 1}-x/status.md", paper(f"x{i}", "起案", f"本文 {i}\n"))
    assert h.save().returncode == 0


CASH = ".git/honjin-boxes-copied.json"


def 変わっていない本文は取り込みで引かない(t):
    a, b = _二台(t); _箱を足す(a, 5); assert b.tool("pull-boxes").returncode == 0; was = b.papers()
    p, n, how = _数(b, "pull-boxes"); assert p.returncode == 0 and n == 0 and how == ["軽い"] and b.papers() == was and "変わった紙 0 件" in p.out, (n, how, p.out)
    a.put(B2, BODY("一台目の文", "下の行")); a.save(); p, n, how = _数(b, "pull-boxes"); assert p.returncode == 0 and n == 1 and how == ["軽い", "名指し"] and b.get(B2) == a.get(B2) and b.save().returncode == 0, (n, how, p.out)
    # 手元で直した紙は、会社の行が同じでも引いて比べる（直しは残る）。混ぜる・ぶつかる・手元に無い・閉じた も今までどおり
    b.put(B2, BODY("二台目の文", "下の行")); p, n, _ = _数(b, "pull-boxes"); assert p.returncode == 0 and n == 1 and b.get(B2) == BODY("二台目の文", "下の行"), p.out
    a.put(B2, BODY("一台目の文", "一台目の次")); a.save(); assert b.tool("pull-boxes").returncode == 0 and b.get(B2) == BODY("二台目の文", "一台目の次") and b.save().returncode == 0
    r = "08プロジェクト/2000-06-01-x/status.md"; b.git("checkout", "-q", "--", "08プロジェクト/2000-06-03-x"); text = b.get(r); os.unlink(b.path(r)); p, n, _ = _数(b, "pull-boxes"); assert p.returncode == 0 and n >= 1, p.out
    b.put(r, text); assert _片付け(a, "08プロジェクト/2000-06-02-x/status.md").returncode == 0; p = b.tool("pull-boxes"); assert "表では閉じている（紙は触らない）: 08プロジェクト/2000-06-02-x/status.md" in p.out, p.out


def 控えが1つでも違えば本文を引く(t):
    """行の id・版・時刻・本文の指紋・紙の指紋・道具の指紋・控えが無い・壊れている"""
    a, b = _二台(t); key = "箱\t2000-01-02-b"; whole = len(a.live())
    with open(b.path(CASH), encoding="utf-8") as f:
        good = json.load(f)
    assert len(good["行"][key]) == 5 and _数(b, "pull-boxes")[1] == 0
    def 引く(text, n):
        with open(b.path(CASH), "w", encoding="utf-8") as f:
            f.write(text)
        p, got, _ = _数(b, "pull-boxes"); assert p.returncode == 0 and got == n, (text[:80], got, n, p.out); assert _数(b, "pull-boxes")[1] == 0      # 引いた後は、また引かない
    for i in range(5):
        d = json.loads(json.dumps(good)); d["行"][key][i] = 99 if i == 1 else "違う"; 引く(json.dumps(d), 1)
    引く(json.dumps({**good, "器": "違う"}), whole); 引く("{", whole); 引く("[]", whole); os.unlink(b.path(CASH)); assert _数(b, "pull-boxes")[1] == whole
    # 版が動かずに本文だけが変わっても見つける
    d = b.db(); next(x for x in d["boxes"] if x["slug"] == "2000-01-02-b")["content"]["now_text"] += "版の動かない直し\n"; b.db(**d); assert b.tool("pull-boxes").returncode == 0 and "版の動かない直し" in b.get(B2)


def 軽い一覧の無い社では全部を引く(t):
    a, b = _二台(t); a.put(B2, BODY("一台目の文", "下の行")); a.save(); b.db(**{"古い社": True})
    p, n, how = _数(b, "pull-boxes"); assert p.returncode == 0 and how == ["全部"] and n == len(a.live()) and b.get(B2) == a.get(B2), (how, p.out)
    c = Hon(t, "c", bare=True); assert c.tool("boxes-receive").returncode == 0 and c.get(B2) == a.get(B2)
    p = b.tool("boxes-back"); assert p.returncode == 0, p.out
    a, b = _二台(os.path.join(t, "断り")); was = b.papers()      # 対照: 権限の断りと不通では、全部読みに替えず止まる
    for kind in ("権限", "届かない"):
        b.db(fault={"on": "list_boxes", "kind": kind}); p, n, how = _数(b, "pull-boxes"); assert p.returncode == 1 and how == [] and b.papers() == was and b.db()["calls"][-1] == "list_boxes", p.out


def 受け取った直後の保存は1件ずつ引き直さない(t):
    a = Hon(t); _箱を足す(a, 6); assert a.tool("boxes-move").returncode == 0; n = len(a.live())
    c = Hon(t, "c", bare=True); p, got, how = _数(c, "boxes-receive"); assert p.returncode == 0 and got == n and how == ["全部", "軽い"] and c.git("status", "--porcelain").out.strip() == "", (got, n, how, p.out)
    # 写した紙をまとめて保存する時も同じ。1 件だけ会社が先に進んでいれば止まる
    d = Hon(t, "d", clone=c); d.git("rm", "-q", "--cached", "-r", "08プロジェクト"); d.git("commit", "-q", "--no-verify", "-m", "載せていない形"); assert d.tool("pull-boxes").returncode == 0
    a.put(B2, BODY("一台目の文", "下の行")); assert a.save().returncode == 0; live = a.live(); p, got, how = _数(d, save=True)
    assert p.returncode and "会社の表の方が新しい: " + B2 in p.err and got == 1 and how == ["軽い"] and d.live() == live, (got, how, p.err)


def 写した直後に紙のままへ変わった箱は保存の門を素通りしない(t):
    """軽い一覧の段が 紙のまま の行には鍵が無い＝控えと比べず、その 1 件を引いて止める"""
    a, b = _二台(t); _箱を足す(a, 5); b.git("rm", "-q", "--cached", "-r", "08プロジェクト"); b.git("commit", "-q", "--no-verify", "-m", "載せていない形"); assert b.tool("pull-boxes").returncode == 0
    a.put(B2, paper("x", body=LONG)); assert a.save().returncode == 0; was = b.db()["boxes"]
    p, got, how = _数(b, save=True); assert p.returncode and AWAY in p.err and B2 in p.err and got == 1 and how == ["軽い"] and b.db()["boxes"] == was, (got, how, p.err)


def 引く間に会社が動いても古い文を写さない(t):
    """軽い一覧の後、本文を引くまでの間に、書き替えられた・閉じられた"""
    a, b = _二台(t); key = lambda d: next(x for x in d["boxes"] if x["slug"] == "2000-01-02-b")
    for how in ("書き替え", "閉じる"):
        a.put(B2, BODY("一台目 " + how, "下の行")); assert a.save().returncode == 0; b.db(間=how); p = b.tool("pull-boxes"); assert p.returncode == 0 and "間" not in b.db(), p.out
        assert ("間の直し" in b.get(B2)) if how == "書き替え" else f"表では閉じている（紙は触らない）: {B2}" in p.out, p.out
        a.tool("pull-boxes")


def 戻す間に会社が動いたら戻さない(t):
    a, b = _二台(t); p, n, how = _数(a, "boxes-back"); assert p.returncode == 0 and how == ["全部", "軽い", "全部"], how
    a, b = _二台(os.path.join(t, "動く")); a.db(間="書き替え"); p = a.tool("boxes-back"); assert p.returncode == 1 and "紙か表が変わった" in p.out and a.mark["選び"] == "移す", p.out


def _窓(h, *a):
    """名前の規則だけを Windows の物にして撃つ"""
    sc = os.path.join(h.os, "scripts")
    p = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {sc!r}); import honjin_boxes as b; b.writable = lambda s, n: not b.NG_NAME.search(n); sys.exit(b.main([{a[0]!r}, {h.hj!r}, *{list(a[1:])!r}]))"], env=h.env, capture_output=True)
    p.out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace"); return p


def _使えない名の行(h):
    """別の PC で動いている、Windows では使えない名の箱を会社に 1 つ置く（文は箱 b と同じ＝この PC の保存の中に在る）→ その道"""
    import honjin_boxes as b
    boxes = h.db()["boxes"]; row = json.loads(json.dumps(next(x for x in boxes if x["slug"] == "2000-01-02-b"))); row.update(slug=b.Table.slug("箱", "2000-05-05-a:b"), id=row["id"][:-4] + "ffff")
    h.db(boxes=boxes + [row]); return "08プロジェクト/2000-05-05-a:b/status.md"


def 切り替えの返事が消えた後も別のPCの題を戻さない(t):
    a = Hon(t); a.put(B2, BODY("上の行", "下の行")); a.save(); a.db(fault={"on": "manage_shelf:switch", "kind": "返事だけ消える"}); assert a.tool("boxes-move").returncode == 1 and a.mark is None; a.db(fault=None)
    shelf = next(iter(a.db()["shelves"])); b = Hon(t, "b", bare=True); assert b.tool("boxes-receive", shelf).returncode == 0
    b.put(B2, b.get(B2).replace("title: b\n", "title: 二台目の題\n")); assert b.save().returncode == 0
    p = a.tool("boxes-move"); assert p.returncode == 1 and "まだ見ていない文が 1 件" in p.out and B2 in p.out and "title: 二台目の題\n" in a.live()["2000-01-02-b"], p.out
    a.put(B2, BODY("一台目の文", "下の行")); a.save(); p = a.tool("pull-boxes"); assert p.returncode == 0 and a.save().returncode == 0, p.out      # 行き止まりにならない
    p = a.tool("boxes-move"); now = a.live()["2000-01-02-b"]; assert p.returncode == 0 and "title: 二台目の題\n" in now and "一台目の文" in now, p.out


def 保存をgitで写した先からも移し直せる(t):
    """戻した後に直して保存し、それを git で写した PC。前からの 2 台目（控えは古い）は黙って通り、まっさらな写し（控えが無い）は置き換えた名を言う"""
    for new in (False, True):
        a, b = _二台(os.path.join(t, str(new))); a.put(B2, BODY("会社の文", "下の行")); assert a.save().returncode == 0 and a.tool("boxes-back").returncode == 0
        a.put(B2, BODY("戻した後の文", "下の行")); a.save()
        if new:
            b = Hon(os.path.join(t, str(new)), "c", clone=a)
        else:
            b.git("fetch", "-q", a.hj, "HEAD"); b.git("reset", "-q", "--hard", "FETCH_HEAD")
        p = b.tool("pull-boxes"); assert p.returncode == 0 and b.get(B2) == a.get(B2), p.out
        if new:
            b = Hon(os.path.join(t, str(new)), "d", clone=a)
        p = b.tool("boxes-move"); assert p.returncode == 0 and "戻した後の文" in 開いた文(b)["2000-01-02-b"] and (f"会社の文を置き換えた: {B2}" in p.out) == new, p.out


def わざと前の文へ戻した物を移し直しで消さない(t):
    """1 台目の控えの文が、保存に在る形と、無い形（混ぜて戻した＝会社の文そのものは保存に無い）"""
    for saved in (True, False):
        a, b = _二台(os.path.join(t, str(saved))); w = a if saved else b
        w.put(B2, BODY("新しい文", "下の行")); assert w.save().returncode == 0
        if not saved:
            a.put(B2, BODY("上の行", "一台目の書きかけ"))
        p = a.tool("boxes-back"); a.save(); assert p.returncode == 0 and b.tool("boxes-back").returncode == 0 and "新しい文" in b.get(B2)
        b.put(B2, BODY("上の行", "下の行")); b.save(); assert b.tool("boxes-move").returncode == 0 and b.tool("boxes-back").returncode == 0
        a.put(B2, BODY("新しい文", "一台目の次の文")); a.save(); was = 開いた文(a); p = a.tool("boxes-move")
        assert p.returncode == 1 and "まだ見ていない文が 1 件" in p.out and B2 in p.out and 開いた文(a) == was and "新しい文" not in was["2000-01-02-b"], p.out


def 移し直しで開き直した箱の名を言う(t):
    a, b = _二台(t); os.makedirs(b.path("09アーカイブ/案件"), exist_ok=True); os.replace(b.path(os.path.dirname(B2)), b.path("09アーカイブ/案件/2000-01-02-b")); assert b.save().returncode == 0
    assert a.tool("boxes-back").returncode == 0; a.put(N2, paper("n", "起案")); a.save(); p = a.tool("boxes-move")
    assert p.returncode == 0 and p.out.count("別の PC で閉じた箱を開き直した") == 1 and f"開き直した: {B2}" in p.out, p.out      # 新しい箱は言わない


def 出せていない箱を戻す時に言う(t):
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; bad = _使えない名の行(h)
    p = _窓(h, "boxes-back"); assert p.returncode == 0 and f"1 件は、このパソコンに出せていない: {bad}（会社の中には在る" in p.out and p.out.index("戻しました") < p.out.index("出せていない"), p.out


def 出せていない箱が在れば会社の分を消さない(t):
    """文がこの PC の保存の中に在っても、紙に出せていない物は消さない"""
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; bad = _使えない名の行(h); p = _窓(h, "boxes-back"); assert p.returncode == 0 and "も消しますか" not in p.out, p.out
    was = h.db()["boxes"]
    for a in ((), ("0" * 8,)):
        p = _窓(h, "boxes-erase", *a); assert p.returncode == 1 and bad in p.out and "消していません" in p.out and "も消しますか" not in p.out and "pull-boxes" not in p.out and h.db()["boxes"] == was, p.out


def 使えない名前の箱が会社に在れば移し直さない(t):
    """Windows で紙にできない名前の箱（別の PC で動いている）を、残りの掃除で閉じない。途中で切れた続きでも同じ"""
    for cut in (False, True):
        h = Hon(os.path.join(t, str(cut))); assert h.tool("boxes-move").returncode == 0 and h.tool("boxes-back").returncode == 0
        if cut:
            h.put(N2, paper("n", "起案")); h.db(fault={"on": "open_box", "kind": "届かない"}); assert h.tool("boxes-move").returncode == 1 and h.note()["importing"]; h.db(fault=None)
        bad = _使えない名の行(h); was = h.db()["boxes"]; p = _窓(h, "boxes-move"); out = p.out
        assert p.returncode == 1 and bad in out and "使えない字が名前に在る" in out and "pull-boxes" not in out and LATER not in out and h.note()["want"] and h.db()["boxes"] == was, out


def 別のPCの紙だけに在る印は名を言って閉じる(t):
    """この PC に紙が無い 紙のまま の行。閉じても、その PC の紙はそのまま使え、次の保存で会社に載る"""
    a, b = _二台(t); b.put(N2, paper("n", body="長" * 500_100)); assert b.save().returncode == 0 and a.tool("boxes-back").returncode == 0
    p = a.tool("boxes-move"); assert p.returncode == 0 and "印を閉じた: 2000-01-09-n（その PC の紙はそのまま使える）" in p.out and "2000-01-09-n" not in 開いた文(a), p.out
    was = b.get(N2); assert b.tool("pull-boxes").returncode == 0 and b.get(N2) == was
    b.put(N2, paper("n", "起案", "二台目が短くした\n")); p = b.save(); assert p.returncode == 0 and "開き直した" in p.err and N2 in p.err and "二台目が短くした" in b.get(N2) and [k for k, x in 開いた文(a).items() if "二台目が短くした" in (x or "")] == ["2000-01-09-n%232"], p.err + str(list(開いた文(a)))
    c = Hon(os.path.join(t, "1 台")); c.put(N2, paper("n", body="長" * 500_100)); c.save(); assert c.tool("boxes-move").returncode == 0 and c.tool("boxes-back").returncode == 0      # 対照: 自分の物を片付けた時は言わない
    os.makedirs(c.path("09アーカイブ/案件"), exist_ok=True); os.replace(c.path(os.path.dirname(N2)), c.path("09アーカイブ/案件/2000-01-09-n")); c.save(); p = c.tool("boxes-move"); assert p.returncode == 0 and "印を閉じた" not in p.out, p.out


def 書きかけの時に取り込んでも別のPCの文を上書きしない(t):
    """表へ書けない書きかけの紙は、取り込みが触らず、名を最後に言う。直して保存したら止まり、もう一度取り込めば 2 台の文が両方残る"""
    rel, body = "08プロジェクト/2000-01-02-b/status.md", "上の行\n" + "間\n" * 9 + "下の行\n"; one = lambda x, y: paper("b", "起案", body.replace(x, y))
    for i, bad in enumerate(("", "長" * 500_100, "読めない符号".encode("cp932"))):
        d = os.path.join(t, str(i)); a = Hon(d); a.put(rel, paper("b", "起案", body)); a.save(); assert a.tool("boxes-move").returncode == 0
        text = lambda: next(b for b in a.db()["boxes"] if b["slug"] == "2000-01-02-b")["content"]["now_text"]
        b = Hon(d, "b", clone=a); a.put(rel, bad); b.put(rel, one("下の行", "二台目の文")); assert b.save().returncode == 0
        p = a.tool("pull-boxes"); last = p.out.strip().splitlines()[-1]
        with open(a.path(rel), "rb") as f:
            assert f.read() == (bad if isinstance(bad, bytes) else bad.encode("utf-8"))      # 書きかけは 1 字も触らない
        a.put(rel, one("上の行", "一台目の文")); q = a.save(); assert q.returncode and "会社の表の方が新しい" in q.err and "二台目の文" in text() and "一台目の文" not in text(), "上書きした: " + q.err[-300:]
        assert p.returncode == 0 and "触らなかった紙が 1 件" in last and rel in last and "もう一度取り込む" in last, p.out[-400:]
        p = a.tool("pull-boxes"); assert p.returncode == 0 and all(w in a.get(rel) for w in ("一台目の文", "二台目の文")) and "触らなかった紙" not in p.out, p.out[-300:]
        assert a.save().returncode == 0 and b.tool("pull-boxes").returncode == 0 and b.get(rel) == a.get(rel) and all(w in text() for w in ("一台目の文", "二台目の文"))
    # 同じ行を直していたら、ぶつかりの印で両方が見える
    a.put(rel, ""); b.put(rel, b.get(rel).replace("一台目の文", "二台目が直した")); assert b.save().returncode == 0; a.tool("pull-boxes"); a.put(rel, one("上の行", "一台目が直した")); assert a.save().returncode
    p = a.tool("pull-boxes"); assert p.returncode == 1 and all(w in a.get(rel) for w in ("<<<<<<<", "一台目が直した", "二台目が直した")), p.out[-300:]


def 書きかけでない紙の取り込みと保存は変わらない(t):
    rel = "08プロジェクト/2000-01-02-b/status.md"; a = Hon(t); assert a.tool("boxes-move").returncode == 0; b = Hon(t, "b", clone=a)
    p = a.tool("pull-boxes"); assert p.returncode == 0 and "触らな" not in p.out and p.out.strip().splitlines()[-1].startswith("✅ 会社の表の最新を紙へ写した（変わった紙 0 件"), p.out
    a.put(rel, paper("b", "起案", "一台で直す\n")); assert a.save().returncode == 0
    p = b.tool("pull-boxes"); assert p.returncode == 0 and "触らな" not in p.out and b.get(rel) == a.get(rel), p.out
    b.put(rel, paper("b", "起案", "取り込んだ後に直す\n")); assert b.save().returncode == 0
    p = a.tool("pull-boxes"); assert p.returncode == 0 and a.get(rel) == b.get(rel); a.save()
    a.put(rel, paper("b", "起案", "")); assert a.save().returncode == 0
    # 自分だけの書きかけ（表は進んでいない）は、取り込みをはさんでも、直してそのまま保存できる
    a.put(rel, ""); a.tool("pull-boxes"); a.put(rel, paper("b", "起案", "続きを書いた\n")); p = a.save(); assert p.returncode == 0, p.err


def 更新の最後につながる(t):
    h = Hon(t); kit = os.path.join(t, "kit"); h.put(".claude/rules/主君.md", "# 主君 — 検体\n")
    shutil.copytree(os.path.join(h.os, "scripts"), os.path.join(kit, "scripts"))
    p = subprocess.run([sys.executable, os.path.join(h.os, "scripts", "honjin.py"), "refresh", h.hj, kit], env=h.env, capture_output=True)
    out = p.stdout.decode("utf-8", "replace")
    assert p.returncode == 0 and out.count("「移さない」と答えて") == 1 and "boxes-told" in out, out + p.stderr.decode("utf-8", "replace")


def 実物に在った手番の形(t):
    """本物の本陣の紙に在った形を 1 件ずつ: 移せる → 移した後に手番を直して保存できる → 戻すと元の紙とバイトで一致する"""
    forms = {"長い次の手": ("", "次の手" * 5300), "長い実測": ("主君｜決める: 値｜🔬 " + "測" * 1400, ""),
             "主君-印なし": ("主君｜やる: 画面で 1 回押す｜🔬 席では押せない事を確かめた", ""), "主君-判断": ("主君｜決める: 色（判断）｜🔬 2 案を並べた", ""),
             "先方-返事の場所なし": ("先方｜見積もりの返事（期待日 2000-02-01）｜🔬 送った", ""), "開発へ渡した": ("CTO｜直しが入るのを待つ｜🔬 頼みを出した", ""),
             "他の箱-番号なし": ("他の箱｜08プロジェクト/2000-01-02-b が終わるのを待つ｜🔬 確かめた", ""), "実測の欄なし": ("孔明｜裁く", ""),
             "空白なし": (None, ""), "次の行へ続く": ("", "1 行目\n  2 行目の続き")}
    h, papers = Hon(t), {}
    for name, (teban, nxt) in forms.items():
        s = paper(name).replace("手番: \n", "手番:席｜続きをする｜🔬 見た\n" if teban is None else f"手番: {teban}\n").replace("next: \n", f"next: {nxt}\n")
        papers[f"08プロジェクト/2000-03-01-{name}/status.md"] = s
        if teban:
            papers[f"00朝廷/{name}.md"] = f"---\ntitle: {name}\n手番: {teban}\n---\n受付の本文\n"
    for rel, s in papers.items():
        h.put(rel, s)
    # 器の門が止める形も実物には在る（門より前に書かれた紙）＝検体は門を通さずに置く
    h.git("add", "--", "00朝廷", "08プロジェクト"); h.git("commit", "-q", "--no-verify", "-m", "検体"); before = h.bytes()
    p = h.tool("boxes-move"); assert p.returncode == 0 and len(h.live()) == 4 + len(papers), p.out
    p = h.tool("pull-boxes"); after = h.bytes(); after.pop(os.path.join("08プロジェクト", ".本文は社の表.json"))
    assert p.returncode == 0 and after == before, "移して読み戻すと紙が変わった"
    # 手番を直した保存が表まで届く（語彙の門が受ける形だけ。空にしてから元の手番へ戻す＝手番を新しく書く保存）
    for rel, s in papers.items():
        h.put(rel, re.sub(r"^手番:.*$", "手番: ", s, count=1, flags=re.M))
    p = h.gate(); assert p.returncode == 0, p.err
    h.git("commit", "-q", "--no-verify", "-m", "空にした")
    for rel, s in papers.items():
        h.put(rel, s)
    p = h.gate(); assert p.returncode == 0, p.err
    h.git("commit", "-q", "--no-verify", "-m", "戻した")
    p = h.tool("boxes-back"); after = h.bytes(); after.pop(os.path.join("08プロジェクト", ".本文は社の表.json"))
    assert p.returncode == 0 and after == before, p.out


def 列が正本(t):
    """5 つの欄は列だけが持つ・state だけは本文の行に在ればそれが勝つ（在る／無い × 列の 2 つの状態）"""
    h = Hon(t); rel = "08プロジェクト/2000-01-01-が/status.md"; assert h.tool("boxes-move").returncode == 0
    row = lambda slug="2000-01-01-が": next(b for b in h.db()["boxes"] if b["slug"] == slug and b["state"] != "完了")
    def put(state, teban="", nxt="", title="が", place=None):
        s = paper(title, state, "x\n").replace("手番: ", f"手番: {teban}").replace("next: ", f"next: {nxt}")
        h.put(rel, s.replace("owner:", f"返事の場所: {place}\nowner:") if place else s); p = h.gate(); assert p.returncode == 0, p.err
        h.git("commit", "-q", "--no-verify", "-m", "x"); b = row(); assert h.live()["2000-01-01-が"] == h.get(rel) and "続き" not in b["content"]["now_text"], b
        return b, re.search(r"^state:(.*)$", b["content"]["now_text"], re.M).group(1).strip()
    b, line = put("実行中", "席｜続きをする｜🔬 見た", "続きの 1 手", "新しい題", "無し（続き）")
    assert (b["title"], b["next"], b["teban"]["what"], b["reply_place"], b["state"], line) == ("新しい題", "続きの 1 手", "続きをする", "無し（続き）", "実行中", ""), b
    b, line = put("実行中"); assert (b["title"], b["next"], b["teban"], b["reply_place"], line) == ("が", None, None, None, ""), b      # 空に戻せる
    b, line = put("起案"); assert (b["state"], line) == ("実行中", "起案")        # 表は 起案 へ戻せない＝本文の行が勝つ
    b, line = put("完了"); assert (b["state"], line) == ("実行中", "完了")
    b, line = put("実行中"); assert (b["state"], line) == ("実行中", "")          # 列で言えるようになれば本文の行は消える
    # 読む側: 列と本文の行の 4 つの並び
    now = "---\ntitle:\nstate:%s\n---\n"
    for col in ("起案", "実行中"):
        for line in ("", " 起案", " 完了"):
            t2 = Table.join({"stage": "箱", "slug": "名", "state": col, "cols": {"title": None}, "content": {"requirements": "", "now_text": now % line}})
            assert t2 == now % (line or col), (col, line, t2)
    # 起案 の箱は列だけ → 実行中 へ進める手の途中で切れても、もう一度保存すれば続きから書ける
    rel = "08プロジェクト/2000-01-02-b/status.md"; assert row("2000-01-02-b")["state"] == "起案"
    h.db(fault={"on": "hand_off", "kind": "届かない"}); h.put(rel, paper("b", "実行中", "進めた\n").replace("手番: ", "手番: 席｜続きをする｜🔬 見た")); p = h.save(); assert p.returncode != 0
    h.db(fault=None); p = h.save(); assert p.returncode == 0 and row("2000-01-02-b")["state"] == "実行中" and h.live()["2000-01-02-b"] == h.get(rel), p.err
    # 手番の在る箱を片づける途中で切れても、もう一度保存すれば閉じる
    h.db(fault={"on": "close_box", "kind": "届かない"}); os.makedirs(h.path("09アーカイブ/案件")); os.replace(h.path("08プロジェクト/2000-01-02-b"), h.path("09アーカイブ/案件/2000-01-02-b"))
    p = h.save(); assert p.returncode != 0 and "2000-01-02-b" in h.live()
    h.db(fault=None); p = h.save(); assert p.returncode == 0 and "2000-01-02-b" not in h.live(), p.err


def 口の回数は箱の数に比例しない(t):
    got = []
    for n in (20, 240):
        h = Hon(os.path.join(t, str(n)))
        for i in range(n):
            h.put(f"08プロジェクト/2000-06-01-{i:03}/status.md", paper(f"箱{i}"))
        assert h.save().returncode == 0
        d = h.db(); shelf = "honjin-" + "c" * 16              # 移すところは別の試しが見る＝表は紙から直に作る
        d["shelves"][shelf] = {"state": "表"}
        for k, text in ((f"2000-06-01-{i:03}", paper(f"箱{i}")) for i in range(n)):
            s = Table.split("箱", "名", text)
            d["boxes"].append({"id": "x" + k, "shelf": shelf, "slug": k, "title": s["cols"]["title"], "version": 1, "state": "実行中", "seat_id": "c" * 8, "content": {**s["content"], "evidence_at": None},
                               "teban": None, "next": None, "reply_place": None, "dispatched_at": None, "updated_at": "2000-02-02T00:00:00.000Z"})
        h.db(**d); h.put("08プロジェクト/.本文は社の表.json", json.dumps({"選び": "移す", "棚": shelf}))
        assert h.save().returncode == 0 and h.db()["calls"] == []
        h.put("08プロジェクト/2000-06-01-007/status.md", paper("箱7", body="直した\n")); p = h.save(); assert p.returncode == 0, p.err
        got.append(h.db()["calls"]); assert h.live()["2000-06-01-007"].endswith("直した\n")
        m = len(h.db()["calls"]); h.tool("after-refresh", default="自動"); assert len(h.db()["calls"]) == m
    assert got[0] == got[1] and len(got[0]) == 3, got


def 棚の名は変わらない(t):
    h = Hon(t); r = "08プロジェクト/2000-01-01-が/status.md"
    # 切り替えの前に切れて、撃ち直しまでに履歴が作り直された
    h.db(fault={"on": "manage_shelf:switch", "kind": "届かない"}); assert h.tool("boxes-move").returncode == 1

    def rewrite():
        old = h.git("rev-list", "--max-parents=0", "HEAD").out
        h.git("checkout", "-q", "--orphan", "新"); h.git("commit", "-q", "--no-verify", "-m", "作り直し"); h.git("branch", "-D", "-q", h.branch); h.git("branch", "-m", h.branch)
        assert h.git("rev-list", "--max-parents=0", "HEAD").out != old
    h.branch = h.git("rev-parse", "--abbrev-ref", "HEAD").out.strip()
    rewrite(); h.db(fault=None); assert h.tool("boxes-move").returncode == 0
    name = h.mark["棚"]; assert list(h.db()["shelves"]) == [name]
    # 移した後に作り直しても、保存・受け取り・戻し・もう一度の移しが同じ棚に当たる
    rewrite(); h.put(r, paper("が", body="作り直しの後\n")); p = h.save(); assert p.returncode == 0, p.err
    assert h.tool("pull-boxes").returncode == 0 and h.tool("boxes-back").returncode == 0 and h.mark["棚"] == name
    rewrite(); os.unlink(os.path.join(h.hj, ".git", "honjin-boxes.json")); assert h.tool("boxes-move").returncode == 0
    assert h.mark["棚"] == name and list(h.db()["shelves"]) == [name] and len(h.live()) == 4
    # 浅い写し: 印が在れば同じ棚で動く・印が無ければ名を作らず紙のまま
    s = Hon(t, "浅い", clone=h, depth=1); assert s.git("rev-parse", "--is-shallow-repository").out.strip() == "true"
    s.put(r, paper("が", body="浅い写しから\n")); p = s.save(); assert p.returncode == 0 and s.live()["2000-01-01-が"].endswith("浅い写しから\n"), p.err
    u = Hon(os.path.join(t, "別")); u.put("00朝廷/2 つ目.md", "x\n"); assert u.save().returncode == 0
    v = Hon(os.path.join(t, "別"), "浅い", clone=u, depth=1); p = v.tool("boxes-move")
    assert p.returncode == 1 and "履歴が途中まで" in p.out and v.db()["calls"] == [], p.out


def _会社で(h, slug, tool="write_box", **k):
    """会社の側の席の手（偽の口の決まりのまま）。content は渡した欄だけを替える"""
    d = h.db(); s = next(iter(d["shelves"])); b = next((b for b in d["boxes"] if b["slug"] == slug), None); seat = b and b["seat_id"] or "0" * 8
    if tool == "open_box":
        box_rules(d, tool, {"shelf": s, "slug": slug, "title": k["title"], "next": k.get("next"), "paper_path": f"08プロジェクト/{slug}/status.md", "seat": seat, "requester": None, "content": {"stage": "箱", "requirements": "", "evidence_at": None, **k["content"]}})
    else:
        box_rules(d, tool, {"box": b["id"], "expect_version": b["version"], "seat": seat, **k, **({"content": {**b["content"], **k["content"]}} if "content" in k else {})})
    h.db(**d)


def _通る(h, *tools):
    """取り込む → 直さず保存 → もう一度取り込む の後に、紙も会社の行も 1 字も動かない"""
    p = h.tool("pull-boxes"); assert p.returncode == 0, p.out
    rows, was = h.db()["boxes"], h.papers(); p = h.gate(); assert p.returncode == 0 and h.db()["boxes"] == rows, p.err
    p = h.tool("pull-boxes"); assert p.returncode == 0 and h.papers() == was, p.out


def _戻して消せる(h):
    p = h.tool("boxes-back"); assert p.returncode == 0 and ASK in p.out, p.out
    p = h.tool("boxes-erase", WORD(p)); assert p.returncode == 0 and h.db()["boxes"] == [], p.out


def 飛ばしている間の直しは次の保存で会社へ届く(t):
    """会社の側が元の文に戻れば、直した紙をもう 1 度直さなくても、別の紙の保存と一緒に送る。取り込みで混ぜた物を保存していない間は、古い紙を送らない"""
    def one(i, how):
        h = Hon(os.path.join(t, str(i))); r = "00朝廷/甲.md"; top = "---\ntitle: 甲\n---\n"; h.put(r, top + "上\n中\n下\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
        was = _行(h, "受付-甲")["content"]; _会社で(h, "受付-甲", content={"requirements": top + "あ" * 300000 + "\n", "now_text": "あ" * 300000})
        h.put(r, top + "上 会員の直し\n中\n下\n"); p = h.save(); assert p.returncode == 0 and "会員の直し" not in _行(h, "受付-甲")["content"]["requirements"], p.err
        _会社で(h, "受付-甲", content={**was, **({} if how == "元の文" else {"requirements": top + "上\n中\n下 会社の直し\n"})})
        if how != "取り込まない":
            p = h.tool("pull-boxes"); assert p.returncode == 0 and "会員の直し" in h.get(r), p.out
        had = _行(h, "受付-甲")["version"]; h.put("00朝廷/別.md", "---\ntitle: 別\n---\n別の紙\n"); h.git("add", "--", "00朝廷/別.md"); h.git("commit", "-q", "-m", "別の紙だけ"); row = _行(h, "受付-甲"); assert _行(h, "受付-別")
        if how == "元の文":
            assert "会員の直し" in row["content"]["requirements"]; _通る(h)
        else:                                             # 会社の直しは、古い紙で消えない
            assert row["version"] == had and "会社の直し" in row["content"]["requirements"], row
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        for f in [ex.submit(one, i, x) for i, x in enumerate(("元の文", "混ぜたまま", "取り込まない"))]:
            f.result()


def 大小だけ違う名の箱が在っても戻せる(t):
    """この PC で同じ名になる物だけを飛ばして、残りを戻す。飛ばした文も、手元のどこかに在る"""
    h = Hon(t); r = "00朝廷/甲.md"; h.put(r, "---\ntitle: 甲\n---\n本文\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
    for s in ("ABC", "abc"):
        _会社で(h, s, "open_box", title=s, content={"now_text": s + " の本文\n"})
    p = h.tool("pull-boxes"); assert p.returncode == 0, p.out; h.save(); p = h.tool("boxes-back"); assert p.returncode == 0 and h.mark["選び"] != "会社の表へ移す", p.out
    if "出せていない" in p.out:                              # 大小を見分けない卷（Mac・Windows）
        assert "別の紙と同じ名前になる" in p.out, p.out
    texts = [open(os.path.join(d, f), encoding="utf-8", errors="replace").read() for d, _, fs in os.walk(h.hj) if ".git" not in d.split(os.sep) for f in fs if f.endswith(".md")]
    assert all(any(w in x for x in texts) for w in ("ABC の本文", "abc の本文")) and {"ABC", "abc"} <= {b["slug"] for b in h.db()["boxes"]}      # 出せない 1 件の文も、終わった分の置き場に出してから消すかを聞く


def 飛ばす行と同じ名でも普通の行は閉じない(t):
    """紙と行き来できない名の行（受付-甲%231）が並んでいても、受付-甲 は移し直しで開いたまま"""
    h = Hon(t); h.put("00朝廷/甲.md", "---\ntitle: 甲\n---\n本文\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
    d = h.db(); b = next(b for b in d["boxes"] if b["slug"] == "受付-甲"); d["boxes"].append({**b, "id": str(uuid.uuid4()), "slug": "受付-甲%231"}); h.db(**d)
    assert h.tool("boxes-back").returncode == 0; h.put("00朝廷/甲.md", "---\ntitle: 甲\n---\n本文 直し\n"); assert h.save().returncode == 0
    p = h.tool("boxes-move"); rows = {b["slug"]: b for b in h.db()["boxes"]}; assert p.returncode == 0 and rows["受付-甲"]["state"] == "起案" and "本文 直し" in rows["受付-甲"]["content"]["requirements"] and rows["受付-甲%231"]["state"] == "起案", p.out


def 節の題と紙の題をそろえても移せる(t):
    def one(i, how):
        h = Hon(os.path.join(t, str(i))); r = "00朝廷/甲.md"; h.put(r, "---\ntitle: 甲\n---\n本文\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
        _会社で(h, "受付-甲", title="会社の題", next="電話する"); _通る(h); assert h.save().returncode == 0; same = h.get(r).replace("title: 甲", "title: 会社の題")
        if how == "移し直す":
            assert h.tool("boxes-back").returncode == 0; h.put(r, same); assert h.save().returncode == 0; p = h.tool("boxes-move"); assert p.returncode == 0 and "紙に残した 0 件" in p.out, p.out
        elif how == "片付ける":
            _片付ける(h, "甲", same, desk=True); p = h.save(); assert p.returncode == 0 and _行(h, "受付-甲")["state"] == "完了" and "電話する" in _行(h, "受付-甲")["content"]["requirements"], p.err
        else:
            h.put(r, same); p = h.save(); assert p.returncode != 0 and "節の題の行を消す" in p.err and _行(h, "受付-甲")["next"] == "電話する", p.err      # 次の 1 手 が空になる
            same = same.replace("題: 会社の題\n", ""); h.put(r, same); p = h.save(); assert p.returncode == 0 and _行(h, "受付-甲")["next"] == "電話する", p.err
            _会社で(h, "受付-甲", next="2 度目の次"); _通る(h); assert h.get(r) == same.replace("電話する", "2 度目の次"), h.get(r)
            h.put(r, h.get(r).replace("2 度目の次", "手で直した次")); p = h.save(); assert p.returncode == 0 and _行(h, "受付-甲")["next"] == "手で直した次", p.err
        _戻して消せる(h)
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        for f in [ex.submit(one, i, x) for i, x in enumerate(("移し直す", "片付ける", "書き足す"))]:
            f.result()


def 名が受付で始まる箱は同じ名の受付と混ざらない(t):
    h = Hon(t); box, desk = "08プロジェクト/受付-窓口/status.md", "00朝廷/窓口.md"; h.put(box, paper("箱の窓口", body="箱の本文\n")); h.put(desk, "受付の本文\n"); assert h.save().returncode == 0
    p = h.tool("boxes-move"); assert p.returncode == 0 and "紙に残した 0 件" in p.out and len(h.live()) == 6, p.out
    _会社で(h, "%E5%8F%97付-窓口", content={"requirements": "会社の要件\n"}); _会社で(h, "受付-窓口", next="受付の次"); _通る(h)
    assert "会社の要件" in h.get(box) and "受付の次" not in h.get(box) and h.get(desk).startswith("受付の本文\n") and "受付の次" in h.get(desk)
    assert h.save().returncode == 0; h.put(box, h.get(box).replace("箱の本文", "箱の直し")); p = h.save(); assert p.returncode == 0 and "箱の直し" in _行(h, "%E5%8F%97付-窓口")["content"]["now_text"], p.err
    _片付ける(h, "窓口", desk=True); p = h.save(); assert p.returncode == 0 and _行(h, "受付-窓口")["state"] == "完了" and _行(h, "%E5%8F%97付-窓口")["state"] == "実行中", p.err
    _戻して消せる(h); assert "箱の直し" in h.get(box)


def 頭の無い受付に会社で手番が付いても止まらない(t):
    to = {"who": "主君", "what": "決める", "kenshou": "🔬 見た"}
    h = Hon(t); r = "00朝廷/2000.md"; h.put("00朝廷/頭.md", "---\ntitle: 頭\n---\n本文\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
    for s in ("受付-%32000", "受付-頭"):
        _会社で(h, s, "hand_off", to=to)
    _通る(h); assert h.get(r).startswith("数字だけの名前\n") and "\n手番: 主君｜決める｜🔬 見た\n" in h.get(r) and h.get("00朝廷/頭.md") == "---\ntitle: 頭\n手番: 主君｜決める｜🔬 見た\n---\n本文\n", h.get(r)
    assert h.save().returncode == 0; h.put(r, h.get(r).replace("数字だけ", "直した")); p = h.save(); row = _行(h, "受付-%32000")
    assert p.returncode == 0 and row["content"]["requirements"] == "直したの名前\n" and {k: v for k, v in row["teban"].items() if v} == {k: v for k, v in to.items() if v}, p.err
    b = Hon(t, "b", bare=True); p = b.tool("boxes-receive"); assert p.returncode == 0 and b.get(r) == h.get(r), p.out
    p = h.tool("boxes-back"); assert p.returncode == 0; p = h.tool("boxes-move"); assert p.returncode == 0, p.out
    _片付ける(h, "2000", desk=True); p = h.save(); assert p.returncode == 0 and _行(h, "受付-%32000")["state"] == "完了", p.err; _戻して消せる(h)


def 使えない字の名でも書き出す紙は1枚(t):
    """Windows の決まりに差し替えて撃つ。3 回撃っても紙は増えない"""
    h = Hon(t); was = B.writable; B.writable = lambda s, n: not B.NG_NAME.search(n + (".md" if s == "紙" else ""))
    try:
        for name in ("相談: 料金", "相談?"):
            box = {"id": "1", "slug": Table.slug("紙", name), "shelf": "honjin-" + "0" * 16, "version": 2, "state": "完了", "title": name, "next": "電話する", "updated_at": "2000-02-02T00:00:00.000Z"}
            row = Table._row(box, {"stage": "箱", "requirements": f"{name} の本文\n", "now_text": "様子\n", "evidence_at": None})
            assert [len(B.write_out(h.hj, [row])) for _ in range(3)] == [1, 0, 0] and B.missing(h.hj, [row]) == [], name
    finally:
        B.writable = was


def 組めない行が1件在っても残りは通る(t):
    """その 1 件だけを飛ばして名と訳を言う。紙も行も、増えず・減らず・変わらない"""
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; slug = "会社%の箱"; r = "08プロジェクト/2000-01-01-が/status.md"
    _会社で(h, slug, "open_box", title="会社の箱", content={"now_text": "会社の本文\n"}); odd = _行(h, slug)
    def told(p, rc=0): assert p.returncode == rc and p.out.count(f"飛ばした: {slug}") == 1 and _行(h, slug) == odd and not any("会社" in k for k in h.bytes()), p.out
    _会社で(h, "2000-01-01-が", next="会社の次"); told(h.tool("pull-boxes")); assert "next: 会社の次" in h.get(r)
    h.put(r, h.get(r) + "直し\n"); p = h.save(); assert p.returncode == 0 and "直し" in _行(h, "2000-01-01-が")["content"]["now_text"], p.err
    b = Hon(t, "b", bare=True); p = b.tool("boxes-receive"); told(p); assert b.papers() == h.papers()
    p = h.tool("boxes-back"); told(p); assert ASK not in p.out and h.mark["選び"] == B.STAY and "消していません" in p.out and "閉じる" in p.out, p.out
    n = len(h.db()["boxes"]); p = h.tool("boxes-erase"); told(p, 1); assert ASK not in p.out and len(h.db()["boxes"]) == n
    h.put(r, h.get(r) + "戻した後\n"); assert h.save().returncode == 0; p = h.tool("boxes-move"); told(p); assert len(h.db()["boxes"]) == n and "戻した後" in _行(h, "2000-01-01-が")["content"]["now_text"], p.out
    # 会社の側で閉じれば抜けられる（文は紙に書き出される）
    _会社で(h, slug, "hand_off", to=None, dispatch={"seat_id": "a" * 8}); _会社で(h, slug, "close_box", state="完了", evidence="済", formula="済", archive_path="09アーカイブ/"); assert "飛ばした" not in h.tool("pull-boxes").out
    _戻して消せる(h); assert any("会社の本文" in v.decode() for v in [open(os.path.join(d, f), "rb").read() for d, _, fs in os.walk(h.path("09アーカイブ")) for f in fs])


def 会社の席が本文をふつうの文で書いた箱も紙になる(t):
    """頭は列から組み、本文は 1 字も変えずに後ろへ。紙を直さない保存で、会社の本文は変わらない"""
    h = Hon(t); assert h.tool("boxes-move").returncode == 0; full = paper("題 1", "起案", "頭つきの本文\n"); r = lambda s: f"08プロジェクト/{s}/status.md"
    for s, title, now in (("平文", "題 0", "ただの文\n2 行目\n"), ("題つき", "題 1", full), ("別の題", "題 2", full), ("空", "題 3", "")):
        _会社で(h, s, "open_box", title=title, content={"now_text": now, "requirements": "要件\n" if s == "空" else ""})
    _会社で(h, "2000-01-01-が", content={"now_text": "書き直した平文\n"}); _通る(h)
    head = lambda x: f"---\ntitle: {x}\nstate: 起案\n手番: \nowner: 会社の席\nresume: \nnext: \nabsorb: なし\ndue: \ntmp_ttl: \nupdated: 2000-02-01\n---\n"
    assert h.get(r("平文")) == head("題 0") + "ただの文\n2 行目\n" and h.get(r("題つき")) == full and h.get(r("別の題")) == head("題 2") + full and h.get(r("2000-01-01-が")).endswith("\n---\n書き直した平文\n"), h.get(r("別の題"))
    h.put(r("平文"), h.get(r("平文")).replace("2 行目", "直した行")); p = h.gate(); assert p.returncode == 0 and _行(h, "平文")["content"]["now_text"].endswith("ただの文\n直した行\n") and h.live()["平文"] == h.get(r("平文")), p.err
    _戻して消せる(h)


def 会社の席が開いた箱の紙は1字も触らずに保存の門を通る(t):
    """頭なし・題だけ・頭が途中まで・中身なし。取り込んで、そのまま本物の門（pre-commit の全部）で保存できる。直した後も通る。会社の本文は、直すまで変わらない"""
    h = Hon(t); r = lambda s: f"08プロジェクト/{s}/status.md"
    lack = "---\ntitle: 昔の箱\nstate: 実行中\nowner: 甲\n---\n本文\n"; h.put(r("昔の箱"), lack); h.git("add", "-A"); h.git("commit", "-q", "--no-verify", "-m", "昔の箱")      # 会員の紙から移した行は、欄が欠けていても 1 字も足さない
    assert h.tool("boxes-move").returncode == 0 and h.get(r("昔の箱")) == h.live()["昔の箱"] == lack
    shapes = {"頭なし": "ただの文\n", "題だけ": "---\ntitle: 題だけ\n---\n本文\n", "途中まで": "---\ntitle: 途中まで\nowner: 甲\nnext: 次をする\n---\n本文\n", "中身なし": ""}
    for s, now in shapes.items():
        _会社で(h, s, "open_box", title=s, next="次をする" if s == "途中まで" else None, content={"now_text": now, "requirements": "" if now else "要件\n"})
    _通る(h); rows = h.db()["boxes"]; p = h.save(); assert p.returncode == 0 and h.db()["boxes"] == rows, p.err
    assert h.get(r("途中まで")) == "---\ntitle: 途中まで\nowner: 甲\nnext: 次をする\nstate: 起案\n手番: \nresume: \nabsorb: なし\ndue: \ntmp_ttl: \nupdated: 2000-02-01\n---\n本文\n", h.get(r("途中まで"))
    for s in shapes:
        h.put(r(s), h.get(r(s)).replace("due: \n", "due: 2000-03-03\n"))
    p = h.save(); live = h.live(); assert p.returncode == 0 and all(live[s] == h.get(r(s)) and "due: 2000-03-03" in live[s] for s in shapes), p.err
    _通る(h); assert h.get(r("昔の箱")) == lack
    # 会社で手番だけを替える・閉じる: 組んだ文の日付は動かず、ぶつからず、紙は増えない
    was = h.get(r("頭なし")); _会社で(h, "頭なし", "hand_off", to={"who": "席", "what": "見る", "kenshou": "🔬 見た"}); d = h.db(); next(b for b in d["boxes"] if b["slug"] == "頭なし")["updated_at"] = "2000-05-05T00:00:00.000Z"; h.db(**d)
    p = h.tool("pull-boxes"); assert p.returncode == 0 and h.get(r("頭なし")) == was.replace("手番: ", "手番: 席｜見る｜🔬 見た"), p.out
    _通る(h); p = h.save(); assert p.returncode == 0, p.err
    for s in shapes:
        os.makedirs(h.path("09アーカイブ/案件"), exist_ok=True); os.replace(h.path(f"08プロジェクト/{s}"), h.path(f"09アーカイブ/案件/{s}"))
    p = h.save(); assert p.returncode == 0 and all(_行(h, s)["state"] == "完了" for s in shapes), p.err
    had = sorted(x for x in h.git("ls-files").out.split("\n") if "09アーカイブ" in x); _戻して消せる(h)
    now = sorted(os.path.relpath(os.path.join(a, f), h.hj).replace(os.sep, "/") for a, _, fs in os.walk(h.path("09アーカイブ")) for f in fs); assert now == had, now


def 会社で受領した受付は受付の紙のまま使える(t):
    """段は 箱 に替わっても、紙は 00朝廷 から動かない。直す・片付ける・戻す・消す が通る"""
    def one(i, end):
        h = Hon(os.path.join(t, str(i))); r = "00朝廷/甲.md"; h.put(r, "---\ntitle: 甲\n---\n本文\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
        _会社で(h, "受付-甲", "hand_off", to=None, dispatch={"seat_id": "a" * 8}); _会社で(h, "受付-甲", content={"now_text": "進めた\n"})
        p = h.tool("pull-boxes"); assert p.returncode == 0 and "会社の側で受け付けて進めている: 00朝廷/甲.md" in p.out, p.out; _通る(h)
        assert h.get(r).startswith("---\ntitle: 甲\n---\n本文\n") and "進めた" in h.get(r) and not os.path.exists(h.path("08プロジェクト/受付-甲")); assert h.save().returncode == 0
        h.put(r, h.get(r).replace("本文\n", "本文 直し\n", 1)); p = h.save(); row = _行(h, "受付-甲"); assert p.returncode == 0 and (row["content"]["stage"], row["seat_id"]) == ("箱", "a" * 8) and "本文 直し" in row["content"]["requirements"], p.err
        if end:
            _片付ける(h, "甲", desk=True); p = h.save(); assert p.returncode == 0 and _行(h, "受付-甲")["state"] == "完了", p.err
        else:
            assert h.tool("boxes-back").returncode == 0; h.put(r, h.get(r) + "後\n"); assert h.save().returncode == 0; p = h.tool("boxes-move"); row = _行(h, "受付-甲"); assert p.returncode == 0 and sum("甲" in b["slug"] for b in h.db()["boxes"]) == 1, p.out
            assert (row["content"]["stage"], row["state"], row["seat_id"]) == ("箱", "実行中", "a" * 8) and row["dispatched_at"] and "後\n" in row["content"]["requirements"], row      # 受領した段と席は、移し直しても残る
        _戻して消せる(h)
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        for f in [ex.submit(one, i, x) for i, x in enumerate((True, False))]:
            f.result()


def 送った後に違った物だけ紙のままに落ちる(t):
    """社が文を替えて受けた 1 件だけを紙に残す。会社に文を残さず、途中で切れて撃ち直しても行は増えない"""
    h = Hon(t); r = "00朝廷/替わる.md"; h.put(r, "社が替える語\n"); assert h.save().returncode == 0; slug = "受付-替わる"; was = h.papers()
    h.db(**{"替える": "社が替える語", "fault": {"on": "manage_shelf:switch", "kind": "社が落ちた"}}); p = h.tool("boxes-move"); assert p.returncode == 1 and h.mark is None, p.out
    h.db(fault=None); p = h.tool("boxes-move"); assert p.returncode == 0 and "紙に残した: 00朝廷/替わる.md" in p.out and "紙に残した 1 件" in p.out and h.papers() == was, p.out
    row = _行(h, slug); assert row["content"] == {"stage": "紙のまま", "requirements": "", "now_text": "", "evidence_at": None} and "替える" not in json.dumps(row, ensure_ascii=False) and len(h.db()["boxes"]) == 5, row
    p = h.tool("boxes-back"); assert p.returncode == 0; p = h.tool("boxes-move"); assert p.returncode == 0 and len(h.db()["boxes"]) == 5 and _行(h, slug)["content"]["stage"] == "紙のまま", p.out
    # 別の席が間に書いた違いは、今までどおり全部を止める
    g = Hon(os.path.join(t, "別")); g.db(**{"間に書く": "2000-01-02-b"}); p = g.tool("boxes-move"); assert p.returncode == 1 and "写した中身が紙と違う" in p.out and g.mark is None, p.out


def 飛ばしている間に直した紙は後の取り込みで消えない(t):
    """会社の側の行が紙にできない間に紙を直して保存 → 会社の側を直してから取り込む。会員の直しも会社の直しも残り、次の保存で会社へ届く"""
    def one(i, how):
        h = Hon(os.path.join(t, str(i))); r = "00朝廷/甲.md"; top = "---\ntitle: 甲\n---\n"; body = "1 行目\n2 行目\n3 行目\n元の本文\n"; h.put(r, top + body); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
        _会社で(h, "受付-甲", content={"requirements": top + "あ" * 300000 + "\n", "now_text": "あ" * 300000}); p = h.tool("pull-boxes"); assert p.returncode == 0 and "元の本文" in h.get(r), p.out
        if how == "戻してから":
            assert h.tool("boxes-back").returncode == 0
        h.put(r, top + body.replace("1 行目", "1 行目 会員の直し")); p = h.save(); assert p.returncode == 0, p.err
        if how == "戻してから":
            p = h.tool("boxes-move"); assert p.returncode == 0, p.out
        _会社で(h, "受付-甲", content={"requirements": top + body, "now_text": "" if how == "元のまま" else "会社の様子\n"})
        for _ in (1, 2):                                  # 保存する前にもう一度取り込んでも、同じ
            p = h.tool("pull-boxes"); now = h.get(r); assert p.returncode == 0 and "会員の直し" in now and "<<<<<<<" not in now and ("会社の様子" in now) == (how != "元のまま"), p.out + now
        h.put(r, now.replace("会員の直し", "会員の直し 2")); p = h.save(); row = _行(h, "受付-甲")["content"]; assert p.returncode == 0 and "会員の直し 2" in row["requirements"] and ("会社の様子" in row["now_text"]) == (how != "元のまま"), p.err
        _通る(h)
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        for f in [ex.submit(one, i, x) for i, x in enumerate(("取り込む", "戻してから", "元のまま"))]:
            f.result()


def 終わりが区切りの手番も名の使えない終わった受付も止まらない(t):
    """手番の「｜」終わりは 1 字も変わらずに行き来する。会社の側で付いた、紙の名にできない受付も、終わっていれば別の名で書き出されて消せる"""
    h = Hon(t); r = "08プロジェクト/区切り/status.md"; mine = paper("区切り").replace("手番: ", "手番: 他の箱｜n=3 を待つ｜"); h.put(r, mine)
    h.git("add", "--", "08プロジェクト"); h.git("commit", "-q", "--no-verify", "-m", "検体")      # 語彙の門より前に書かれた紙にだけ在る形
    p = h.tool("boxes-move"); assert p.returncode == 0 and h.get(r) == h.live()["区切り"] == mine and _行(h, "区切り")["teban"]["what"] == "n=3 を待つ｜", p.out
    _会社で(h, "会社", "open_box", title="会社", content={"now_text": mine.replace("title: 区切り", "title: 会社")}); _通る(h)
    _会社で(h, "受付-a%2Fb", "open_box", title="名", content={"now_text": "名の使えない受付の文\n"}); d = h.db(); next(b for b in d["boxes"] if b["slug"] == "受付-a%2Fb")["state"] = "完了"; h.db(**d)
    p = h.save(); assert p.returncode == 0, p.err; _戻して消せる(h)
    assert any("名の使えない受付の文" in open(os.path.join(a, f), encoding="utf-8").read() for a, _, fs in os.walk(h.path("09アーカイブ")) for f in fs)


def 節が崩れて会社の欄が空になる保存は断る(t):
    """節の下に書き足した保存は断り、会社は変わらない。上へ移すと通って欄も残る。節を丸ごと消す・題だけの節の題をそろえる は通る"""
    h = Hon(t); say = "会社の中で書き足した分の節が崩れています"; R = lambda s: f"00朝廷/{s}.md"; box = "08プロジェクト/2000-01-02-b/status.md"
    for s in "甲乙丙":
        h.put(R(s), f"---\ntitle: {s}\n---\n本文\n")
    h.put(R("丁"), "頭の無い本文\n"); assert h.save().returncode == 0 and h.tool("boxes-move").returncode == 0
    _会社で(h, "受付-甲", next="電話する", reply_place="btalk:1", content={"now_text": "会社の様子\n"}); _会社で(h, "受付-乙", next="電話する"); _会社で(h, "受付-丙", title="会社の題")
    _会社で(h, "受付-丁", "hand_off", to={"who": "席", "what": "見る"}); _会社で(h, "2000-01-02-b", content={"requirements": "会社の要件\n"}); _通る(h); assert h.save().returncode == 0
    keep = lambda s: {k: v for k, v in _行(h, s).items() if k not in ("version", "updated_at", "content")}
    for rel, slug in ((R("甲"), "受付-甲"), (R("丁"), "受付-丁"), (box, "2000-01-02-b")):
        good, rows, was = h.get(rel), h.db()["boxes"], keep(slug); h.put(rel, good + "下に足した\n"); p = h.save()
        assert p.returncode != 0 and say in p.err and rel in p.err and h.db()["boxes"] == rows, p.err
        h.put(rel, good.replace("本文\n", "本文\n下に足した\n", 1)); p = h.save(); assert p.returncode == 0 and keep(slug) == was and "下に足した" in str(_行(h, slug)["content"]) and h.live() and _節(h.get(rel)) == _節(good) != "", p.err
    h.put(R("丙"), h.get(R("丙")).replace("title: 丙", "title: 会社の題")); p = h.save(); assert p.returncode == 0, p.err
    for rel in (R("乙"), box):
        h.put(rel, h.get(rel).replace(_節(h.get(rel)), "")); p = h.save(); assert p.returncode == 0, p.err
    assert _行(h, "受付-乙")["next"] is None and _行(h, "2000-01-02-b")["content"]["requirements"] == ""; _通る(h); _戻して消せる(h)


def _節(text):
    from honjin_boxes import Table
    at = text.rfind(Table.ADD_TOP); return text[at:] if at >= 0 else ""


TESTS = {f.__name__: f for f in (選ぶまで移さない, 使えない人には案内を出さない, 自動は案内を見た次の更新で移す, 返事が無ければ期限の後の更新で移る, 案内の字は知らせの文の正と同じ, 席への指示は返事を3つに分ける, 案内を1度も見ていない人は何日たっても移らない, 期限の前に断った人は何日たっても移らない, 案内を下げたら数え直す, 時計が戻った時と日付が壊れている時は移さない, 画面なしの更新では移らない, 古い器からの更新でも案内が先, まっさらな別のPCで受け取る, 断ったら移さない, 差で落ちる, 途中で切れる, 社へ届かない, 権限なし, 待っても進まない止まり方は次の更新と言わない, 次の更新で試すと言うのは本当に試す本陣だけ, まだ開いていない, 権限と不調を言い分ける, 端の字と長い証跡, 戻した後にパソコンを失くしても取り出せる, 門を通らない保存の文を控えに残す, 書き終えと閉じるを一度に保存する, 終わりの文を書けなければ閉じない, 似た名前を一緒に閉じる, 切り替えの返事だけ消える,
                                 名前の守り, 直せない紙だけ紙に残る, 空の受付でも保存が止まらない, 空の箱でも表の門が止めない, 受付の片付けが途中で切れても続けられる, 直せない紙が在って途中で切れる, 門が無ければ移さない, 移してから一巡して戻す, 会社の中の分を消す, 写しかけは残っていると言い本人がその場で消せる, 会社の側にだけ在る文は写しかけでも紙に書き出してから聞く, 会社の中で書き足した分は写しかけでも紙に書き出してから聞く, 会社の中で書き足した分はふつうの消す手でも紙に書き出してから聞く, 会社の中で書き足した分は受付の紙を直した保存でも残る, 書き足した分の節は1字も変えずに読み戻せる, 書き足しの在る開いた受付は戻して消せる, 書き足しの在る終わった受付は戻して消せる, 書き足しの在る写しかけは消せる, 会社の中で書き足した分は移し直しでも残る, 書き出せない文が在れば消す手へ進まない, 書き足した分は受付を箱に上げても残る, 本文の題だけ替わった受付も消せる, 題の両端の見えない字では断らない, 終わった分も確かめてから消す, 終わった分の数を数え切る, パソコンを失くしても終わった分を書き出せる, 紙のままの行を返さない社では移らない, 二台の片方で消す, 別のPCが移す途中で消しても相手は紙のまま続けられる, 書けなければ保存を止める, 二台の本陣, 改行がCRLFの本陣, 実物に在った手番の形, 列が正本, 口の回数は箱の数に比例しない, 棚の名は変わらない, 書きかけの紙が在れば戻さずに止まる, 別のPCが紙に残した物は戻す時に名を言う, ぶつかった時に会社の文を1枚残す, 別のPCで閉じた箱を開き直したら言う, 移し直しはまだ見ていない文を上書きしない, 戻したままの人の取り込みでは移す手を言わない, ぶつかった所が残る紙は名を全部言って移さない, 取り込みの続きでも別のPCの文は上書きしない, 戻した後の取り込みは新しい紙を古い文に戻さない, 移し直しは1台なら止めない, 移し直しは混ぜた後と受け取ったPCでも止めない, 移し直しは置く途中で切れた後でも止めない, 別のPCの紙が正本の記録は移し直しで止まる, 切り替えの返事が消えた後も別のPCの題を戻さない, 保存をgitで写した先からも移し直せる, わざと前の文へ戻した物を移し直しで消さない, 移し直しで開き直した箱の名を言う, 出せていない箱を戻す時に言う, 出せていない箱が在れば会社の分を消さない, 使えない名前の箱が会社に在れば移し直さない, 別のPCの紙だけに在る印は名を言って閉じる, 書きかけの時に取り込んでも別のPCの文を上書きしない, 書きかけでない紙の取り込みと保存は変わらない, 更新の最後につながる, 節の題と紙の題をそろえても移せる, 名が受付で始まる箱は同じ名の受付と混ざらない, 頭の無い受付に会社で手番が付いても止まらない, 使えない字の名でも書き出す紙は1枚, 組めない行が1件在っても残りは通る, 会社の席が開いた箱の紙は1字も触らずに保存の門を通る, 飛ばしている間に直した紙は後の取り込みで消えない, 終わりが区切りの手番も名の使えない終わった受付も止まらない, 節が崩れて会社の欄が空になる保存は断る, 会社の席が本文をふつうの文で書いた箱も紙になる, 会社で受領した受付は受付の紙のまま使える, 送った後に違った物だけ紙のままに落ちる)}
TESTS.update({f.__name__: f for f in (別のPCの紙が正本の箱を古い紙で上書きしない, 長い紙をgitで取り込んだPCは止めない, 紙に残したPCは何度でも直せる, 紙のままにしたPCがもう無い時に続けられる, 同じ文をそれぞれ保存して合流しても移し直せる,
                                      間に別のPCが始めた取り込みは続きと数えない, 移し終えた印を受け取ったら移す頼みを下ろす, 会社の中で書き足した分は紙のままに変わっても残る,
                                      飛ばしている間の直しは次の保存で会社へ届く, 大小だけ違う名の箱が在っても戻せる, 飛ばす行と同じ名でも普通の行は閉じない,
                                      変わっていない本文は取り込みで引かない, 控えが1つでも違えば本文を引く, 軽い一覧の無い社では全部を引く, 受け取った直後の保存は1件ずつ引き直さない, 写した直後に紙のままへ変わった箱は保存の門を素通りしない, 引く間に会社が動いても古い文を写さない, 戻す間に会社が動いたら戻さない)})


def main(names):
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    bad = 0
    t = tempfile.mkdtemp(prefix="honjin-boxes-")
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        def one(n):
            d = os.path.join(t, str(list(TESTS).index(n))); os.makedirs(d); t0 = time.time()
            try:
                TESTS[n](d); return n, None, time.time() - t0
            except Exception as e:                        # noqa: BLE001 — 1 本落ちても残りを撃つ
                here = [f.tb_lineno for f in _frames(e.__traceback__) if f.tb_frame.f_code.co_filename == __file__]
                return n, f"{type(e).__name__}（{' → '.join(map(str, here))} 行）: {str(e)[-1500:]}", time.time() - t0
        for n, err, sec in ex.map(one, names or list(TESTS)):
            bad += bool(err)
            print(f"{'❌' if err else '✅'} {n}（{sec:.0f} 秒）" + (f"\n   {err}" if err else ""), flush=True)
    shutil.rmtree(t, ignore_errors=True)
    print(f"{'🚨' if bad else '✅'} 試し {len(names or TESTS)} 本・落ちた {bad} 本")
    return 1 if bad else 0


def _frames(tb):
    while tb:
        yield tb
        tb = tb.tb_next


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
