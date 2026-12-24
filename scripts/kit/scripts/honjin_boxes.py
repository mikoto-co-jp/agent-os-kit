#!/usr/bin/env python3
"""honjin_boxes.py — 本陣の箱（08プロジェクト）と受付（00朝廷）の本文を、会社の表へ移す・表と紙を揃える・紙へ戻す。

普段は honjin.py から撃つ（ここを直に撃つのは保存の門だけ）:
  python3 scripts/honjin.py boxes-move <本陣>    会社の表へ移す（全部写す → 読み戻して照合 → 切り替え → 印の紙を置く）
  python3 scripts/honjin.py boxes-check <本陣>   予行。移せる件数・紙に残る件数・理由ごとの件数だけを出す（何も書かず、どこへも送らず、名前も中身も出さない）
  python3 scripts/honjin.py boxes-stay <本陣>    移さない（この先の更新でも移さず、案内も出さない。紙のまま今どおり動く）
  python3 scripts/honjin.py boxes-told <本陣>    人が「移してよい」と答えた記録を付ける（人と話している席だけ）。次の更新で移る。考える・あとで・質問では撃たない＝案内に書いた日を過ぎた後の更新で移る
  python3 scripts/honjin.py pull-boxes <本陣>    表の最新を紙へ写す（別の PC で書いた分を受け取る）
  python3 scripts/honjin.py boxes-receive <本陣> [棚の名]   前のパソコンの本陣が無くなった時、会社の表に在る自分の箱と受付を、新しい本陣（箱も受付も無い）で受け取って続きから使う
  python3 scripts/honjin.py boxes-back <本陣>    1 手で紙へ戻す（表の箱は消さない。人と話している席なら、会社の中の分も消すかを 1 回だけ聞く文が出る）
  python3 scripts/honjin.py boxes-erase <本陣> [確かめの語]   紙へ戻した後に、会社の中に残した分を消す。語なし＝何件が消え、誰が読めなくなるかと語を出すだけ／語つき＝消して、読み戻して確かめる

決まり:
  - 切り替わったかは印の紙 `08プロジェクト/.本文は社の表.json` だけで決まる。印が無い本陣は今までと何も変わらない
  - 移す途中のどこで落ちても、印を置かず、紙は 1 バイトも変えない＝紙のまま動く。撃ち直しても箱は増えない
  - 移せない紙（中身が空・文字の符号が読めない・長すぎる・普通のファイルでない…）は、その 1 件だけ紙に残す。表には中身の空な「紙のまま」の行を置く
    ＝正本は紙だけ。直って移せる形になったら、次の保存で表へ移る。字は切り詰めない・言い換えない
  - 切り替えた後は表が正本。席は今までどおり紙を直して保存し、保存の門（git-hooks/pre-commit-box-table.sh）が先に表へ書く。
    書けなければ保存を止めて「書けていない」と言う（黙って紙だけに残さない）
  - 題・状態・手番・次の手・返事の場所は表の列だけが持つ。例外は 1 つ: 本文の行に state が在れば、それが勝つ（Table.in_text）
  - 移し直しは、この PC がまだ見ていない文が会社に在れば止まる。見た文は控えと保存の親子で決める（unseen）
  - 2 台で同時に移さない。片方が途中で切れると、後から終えた方の文が会社に入る（切れた方の文は、その PC の紙に残っている）
  - 口を撃つのは Table の 1 か所だけ
"""
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import box_store as parts                                 # 本文 ⇔ 表の列（split／join の 4 つだけ。棚の全部を読む入口は使わない）
import _mcp      # noqa: E402
import kiroku    # noqa: E402

# 更新（refresh）のときに移すかの既定。ここ 1 か所だけで決める
AUTO, CHOSEN = "自動", "選んだ時だけ"
BOXES_MOVE_DEFAULT = AUTO
# 案内が人の画面に初めて出た日から何日後を、返事の期限にするか。期限の日の間は断れる。返事が無ければ、その次の日からの更新で移る
WAIT_DAYS = 7
BORN = dt.date(2026, 12, 1)                    # この案内が世に出るより前の日付は、時計か控えが壊れている

DESK, BOXES, ARCHIVE = "00朝廷", "08プロジェクト", "09アーカイブ"
PAPER, BOX, KEPT = "紙", "箱", "紙のまま"
MARK = f"{BOXES}/.本文は社の表.json"
OTHER_MARK = f"{BOXES}/.本文は社の表"          # 器の外の仕組みで移した本陣の印＝器は触らない
MOVE, STAY = "移す", "断る"
HOOK = "pre-commit-box-table.sh"
TMP_DIR = "11一時ファイル"
S_IMPORT, S_TABLE, S_BACK = "取り込み中", "表", "紙へ戻した"
R_DIFF, R_CUT, R_PERM, R_READ, R_NET = "差", "途中で切れた", "権限なし", "読めない紙", "社へ届かない"
# 1 件だけ紙に残す理由（予行はこの語ごとに数える）
K_SLUG, K_EMPTY, K_CODE, K_LONG, K_NAME, K_FILE, K_TWIN, K_TITLE, K_BACK, K_RULE = (
    "会社の側で付いた名前が、紙の名前にできない", "中身が空", "文字の符号が読めない", "本文が長すぎる", "名前が長すぎるか使えない字が在る", "普通のファイルでない", "同じ名前が 2 つ在る",
    "題が長すぎる", "組み直すと元の紙に一致しない", "会社の表の決まりに合わない")
SLUG_MAX = 190                                 # 口の上限 200 から、代の印の分を引いた数
BODY_MAX, TITLE_MAX = 500000, 300                              # 口の上限（UTF-16 の数）
# 空白だけの本文は社が断る。社（JavaScript の trim）が空白と数える字をそのまま並べる＝Python の strip() とは 6 字違う
BLANK = "\t\n\v\f\r \u00a0\u1680" + "".join(map(chr, range(0x2000, 0x200b))) + "\u2028\u2029\u202f\u205f\u3000\ufeff"
CONFLICT_RX = re.compile(r"^(<<<<<<< |>>>>>>> )", re.M)


class Stop(Exception):
    """続けられない。reason は社に残す語（会員の文は入れない）"""

    def __init__(self, message, reason=None):
        super().__init__(message)
        self.reason = reason


class ByHand(Stop):
    """待っても済まない。人か席の手が先に要る（権限が無い時は違う: 付けてもらえば、次の更新で移る）"""


class Gone(Stop):
    """会社の中の分は、別の PC で消されていた。この PC は紙の形に戻した＝誤りではない"""


class NotOpen(Stop):
    """社が、まだ会員に開いていない"""


class Conflict(Stop):
    """表の本文が、手元の知っている版より先に変わっている"""


def say(m):
    print(m, flush=True)


# 人へ伝える文。言葉を直すときは、ここだけを直す（「席へ:」の行は席が撃つ手＝人には見せない）
# 見せる相手を会員が自分で選べる時だけの 1 文。外す時は、この 1 行を "" にする
CAN_SHOW = "見せたい方は、ご自分で選べます。"
# 2 つの案内が同じ字で使う項
ABOUT = ("   ・移るのは、いま動いているプロジェクトと受付の、文章だけです。終わったプロジェクトの記録と、画像や資料などのファイルは、パソコンに残ります。移せなかった記録があれば、名前を画面でお知らせします。\n"
         "   ・見えるのは、ご本人だけです。社員の方にも見えません。" + CAN_SHOW + "\n"
         "   ・あとから戻せます。「パソコンに戻して」と頼んでください。戻し終わったあとに、会社の中の分も消すかどうかを 1 回お聞きします。お返事がなければ、消さずに残します。消した場合も、保守用の予備にはおよそ 1 か月残り、そのあと自動で消えます。\n"
         "   ・退会された場合は、会社の中の記録は 90 日で消えます。保守用の予備も、そのあとおよそ 1 か月で消えます。\n"
         "   ・運営について。保管と保守は当社が行います。運営が記録の文章を読むための画面や道具はありません。保守のため、技術的には保管場所に触れることができます。\n")
TEXT = {
    "先に知らせる": "📦 プロジェクトの記録を、別のパソコンからも使えるようになります\n"
                "   いま、本陣のプロジェクトと受付の記録は、お使いのパソコンの中だけにあります。これから、この記録の文章を「社」のあなたの会社の中に移します。パソコンを替えても、同じ記録の続きから使えます。\n"
                "   ・移してよければ、することはありません。{day}を過ぎたあとの更新で移ります。「移してよい」とお返事をいただければ、次の更新で移ります。\n"
                "   ・移したくない方は、{day}までに「移さない」と答えてください。今までどおり、パソコンの中だけで使えます。\n"
                + ABOUT +
                "   席へ: 上の文を今の会話で人へそのまま伝える。返事は 3 つに分ける:\n"
                "         ①「移さない」と分かる返事 → python3 scripts/honjin.py boxes-stay <本陣>\n"
                "         ②「移してよい」と分かる返事（はい・お願いします 等）→ python3 scripts/honjin.py boxes-told <本陣>（次の更新で移る）\n"
                "         ③ それ以外（考える・あとで・質問・返事が無い・人が居ない席）→ どちらも撃たない。質問には答える。{day} を過ぎたら、そのあとの更新で移る",
    "選べると知らせる": "📦 本陣のプロジェクトと受付の記録の文章を、「社」のあなたの会社の中に移せます。パソコンを替えても、同じ記録の続きから使えます。\n"
                + ABOUT +
                "   席へ: 上の文を人へ伝える。移すなら python3 scripts/honjin.py boxes-move <本陣> ／ 移さないなら boxes-stay <本陣>（この案内も止まる）",
    "まだ見せていない": "ℹ️ 箱と受付: 人が見ていない更新なので、移していない（案内は、次に人と話している席が保存か全体像の作り直しをしたときに出る）",
    "見た": "✅ 「移してよい」の返事を記録した。記録の文章は、次の更新のときに会社の中へ移る。移さないなら python3 scripts/honjin.py boxes-stay <本陣>",
    "移した": "✅ プロジェクトと受付の記録の文章 {n} 件を、「社」のあなたの会社の中に移しました。使い方は今までと同じです。終わったプロジェクトの記録と、画像や資料などのファイルは、パソコンに残っています。\n"
           "{kept}"
           "   あとから戻せます。「パソコンに戻して」と頼んでください。\n"
           "   席へ: 「パソコンに戻して」と頼まれたら python3 scripts/honjin.py boxes-back <本陣>",
    "前に移した": "   席へ: 人が見ていない更新で移った。上の文を今の会話で人へそのまま伝える（この知らせは 1 回だけ出る）",
    "移さない": "✅ プロジェクトと受付の記録は、今までどおり、パソコンの中だけで使います（この先の更新でも移しません）。\n"
            "   席へ: 後から移したくなったら python3 scripts/honjin.py boxes-move <本陣>",
    "まだ使えない": "ℹ️ 箱と受付は紙のまま動く（何も変えていない）: 会社の中へ移す働きは、まだ使えない。使えるようになった後に、もう一度頼むと移せる",
    "次は移す": "   席へ: 紙を確かめて保存してから、もう一度 boxes-move で会社へ移す（やめるなら boxes-stay）",
    "次の更新で試す": "。次の更新のときにもう一度試す",
    "あとで撃つ": "。あとで、もう一度 boxes-move を撃つ",
    "付いたら撃つ": "。権限を付けてもらった後に、もう一度 boxes-move を撃つ",
    "移せなかった": "ℹ️ 箱と受付は紙のまま動く（{left}）: {why}",
    "写しかけ": "途中まで会社の中に写した分が、残っていることがあります。",
    "写しかけを消せる": "「会社の中の分を消して」と頼めば消せます。\n"
                "   席へ: 上の文も人へそのまま伝える。頼まれたら python3 scripts/honjin.py boxes-erase <本陣>",
    "戻した": "✅ プロジェクトと受付の記録 {n} 件を、パソコンに戻しました。この先は、パソコンの中だけで使います。会社の中に在る分は消していません",
    "開き直した": "ℹ️ 別の PC で閉じた箱を開き直した: {rel}（閉じた時の文は、会社の中の終わった分に残っている）",
    "飛ばした": "  ⏭️ 飛ばした: {name}（{why}）。会社の中には在る。このパソコンの紙には触っていない",
    "節が崩れた": "会社の中で書き足した分の節が崩れています: {names}。書き足す文は、この節より上に書いてください（節の題を紙の題と同じにした時は、節の題の行を消す）。節が要らなければ、始めの印から終わりの印まで丸ごと消してください",
    "遅れて届けた": "ℹ️ 会社へまだ届いていなかった、前の保存の直しも送る: {rel}",
    "飛ばした物の抜け方": "   席へ: 飛ばした物は、会社の側（company-ops の write_box・close_box）で中身を直すか、閉じると抜けられる。もうパソコンに戻した後なら、先に boxes-move で会社へ移し直してから",
    "受領した": "  ℹ️ 会社の側で受け付けて進めている: {rel}（紙は受付のまま使える）",
    "別のPCの紙": "  ℹ️ 正本は別の PC の紙: {rel}（会社の中に文が無い。その PC で会社へ移せる形に直して保存すると、この PC でも使える）",
    "別のPCの紙で止めた": "正本は別の PC の紙: {rels}。会社の中に文が無いので、この PC の紙は古いかもしれない。会社の中には 1 件も書いていない。"
                 "その PC で会社へ移せる形（長すぎない・空でない）に直して保存すると、この PC でも、もう一度取り込んで（pull-boxes）使える。"
                 "その PC がもう無ければ、パソコンに戻し（boxes-back）、この PC の紙の名前を変えて保存してから、移し直す（boxes-move）",
    "書き出した": "   プロジェクトと受付の記録のうち、このパソコンに無かった {n} 件も、会社の中から書き出しました（09アーカイブ の中）",
    "もう戻してある": "✅ プロジェクトと受付の記録は、もうパソコンに戻してあります。いまの記録には触っていません",
    "消すか聞く": "❓ 会社の中に残っている分も消しますか。開いている分 {n} 件と、終わった分 {m} 件を消します。消すと元に戻せません。お使いのパソコンの記録は、そのまま残ります。\n"
             "{who}{added}"
             "   ・ほかのパソコンで同じ記録を使っているなら、そちらでも会社の中の分は使えなくなります（そのパソコンに在る記録は残ります）。\n"
             "   席へ: 上の文を人へそのまま伝える。人が「消す」と答えた時だけ python3 scripts/honjin.py boxes-erase <本陣> {word}\n"
             "         断られた・返事が無い時は何も撃たず、こう伝える: 「会社の中に残っています。後から『会社の中の分を消して』と頼めば消せます」",
    "足した紙": "   ・このパソコンに無かった文 {k} 件を、先に紙へ書き出しました（{names}）。消さない場合も、この紙は残ります。\n",
    "見せている相手": "   ・いま、この {n} 件を {k} 人の方（{names}）に見せています。その方たちも読めなくなります。\n",
    "別のPCで消した": "ℹ️ 会社の中の分は消されました。このパソコンの記録はそのままです。この先は、このパソコンの中だけで使います",
    "残っている": "ℹ️ 会社の中に残っています。後から『会社の中の分を消して』と頼めば消せます\n"
             "   席へ: そう頼まれたら python3 scripts/honjin.py boxes-erase <本陣>（人と話している席だけ）",
    "消せない": "⛔ 会社の中の記録と、このパソコンの記録に違いが {n} 件在るので、会社の中の分は消していません（消すと無くなる文が在るため）",
    "消した": "✅ 会社の中の分を消しました。保守用の予備には、およそ 1 か月残ったあと、自動で消えます。お使いのパソコンの記録は、そのままです",   # 予備の残り＝2026-12-23 の実測
    "受け取った": "✅ 会社の中に在ったプロジェクトと受付の記録の文章 {n} 件を、このパソコンで受け取りました。続きから使えます。\n"
             "   画像や資料などのファイルと、終わったプロジェクトの記録は、会社の中には無いので受け取れません",
    "選んでほしい": "ℹ️ 会社の中に、あなたの記録が {n} つ在ります。どれを受け取るかを選んでください（まだ何も変えていません）",
    "前の記録が在る": "ℹ️ 会社の中に、前に移したあなたの記録が在ります。自動では移しませんでした（このパソコンの記録はそのままです）。\n"
               "   席へ: 前のパソコンの続きなら python3 scripts/honjin.py boxes-receive <本陣>（箱も受付も無い本陣だけ）／前の物とは別に移すなら boxes-move <本陣>",
    "戻した物を受け取った": "✅ 会社の中に残っていたプロジェクトと受付の記録の文章 {n} 件を、このパソコンに書き出しました。この先は、このパソコンの中だけで使います。会社の中に在る分は、そのままです",
    "戻した後の記録が在る": "ℹ️ 会社の中に、前のパソコンに戻したあとも残っている、あなたの記録が在ります。戻した日より後の直しは入っていません（前のパソコンが使えるなら、そちらの方が新しい記録です）",
}


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def nfc(s):
    return unicodedata.normalize("NFC", s)


# ---------------------------------------------------------------- git（道の文字も中身もバイトで受けて UTF-8 で読む＝Windows の既定の符号に頼らない）
def git(top, *a, check=True, inp=None, env=None):
    p = subprocess.run(["git", "-c", "core.quotepath=false", *a], cwd=top, capture_output=True, input=inp, env={**os.environ, **env} if env else None)
    if check and p.returncode:
        raise Stop(f"git {a[0]} が落ちた: {p.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return p


def git_text(top, *a, **k):
    return git(top, *a, **k).stdout.decode("utf-8", "replace").strip()


def git_blob(top, spec):
    p = git(top, "cat-file", "blob", spec, check=False)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


def git_dir(top, common=False):
    return os.path.normpath(os.path.join(top, git_text(top, "rev-parse", "--git-common-dir" if common else "--git-dir")))


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError:
        raise ByHand(f"{path} が読めない（壊れている）")


def save(path, data):
    put(path, (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def put(path, raw):
    """途中で切れても半分の紙を残さない"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".書きかけ-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# 手元の控え 2 つ（git の置き場の中＝保存に載らない）
#   共有: この PC の全部の作業木で 1 つ。{"on": 切り替え済み, "want": 移すと選んだ, "notice": 人に見せる案内が在る, "shown": 案内を出した日, "first": 案内が人の画面に初めて出た日, "moved": 人が見ていない更新で移した時の、まだ伝えていない知らせ, "seen": 人が「移してよい」と答えた日, "sent": 切り替えに出した指紋, "erased": 会社の中の分が消えた印の紙の指紋, "shelf": 棚の名}
#   見た版: 作業木ごと。{"箱\t名前": この作業木が最後に表と揃えた本文の sha}
def shared_path(top):
    return os.path.join(git_dir(top, common=True), "honjin-boxes.json")


def seen_path(top):
    return os.path.join(git_dir(top), "honjin-boxes-seen.json")


#   前に写した版: 作業木ごと。{"器": 紙を組み立てる道具の指紋, "行": {"箱\t名前": [行の id, 版, 時刻, 会社の本文の指紋, 紙の文の指紋]}}。同じ本文を引き直さないためだけの物＝無くても、壊れていても、全部を引くだけ
def copied_path(top):
    return os.path.join(git_dir(top), "honjin-boxes-copied.json")


def maker():
    """紙を組み立てる道具の指紋。道具が替わると、同じ行からでも紙の文が変わりうる＝控えを使わない"""
    out = hashlib.sha256()
    for p in (__file__, parts.__file__):
        with open(os.path.realpath(p), "rb") as f:
            out.update(f.read())
    return out.hexdigest()


def copied(top):
    try:
        d = load(copied_path(top))
        return d["行"] if d["器"] == maker() and isinstance(d["行"], dict) else {}
    except (Stop, KeyError, TypeError):
        return {}


def copied_set(top, live, papers):
    """live の行のうち、紙が会社の文と 1 字も違わない物だけを控える"""
    save(copied_path(top), {"器": maker(), "行": {"\t".join(k): [*stamp(r), sha(r["text"])] for k, r in live.items() if papers.get(k) == r["text"]}})


def stamp(r):
    """行が変わったかを見る 4 つ。版は書く口が上げる値で、本文そのものではない＝本文の指紋も一緒に比べる"""
    return [r["id"], r["version"], r["at"], r.get("body_sha") or sha(r["content"]["requirements"] + r["content"]["now_text"])]


def shared_set(top, **k):
    d = load(shared_path(top)); d.update(k)
    save(shared_path(top), {a: b for a, b in d.items() if b not in (None, False)})


STEP = "\t途中"                                           # 口を 2 回以上撃つ手の間に表に立つ文の sha（終われば消す）


SKIP = "\t飛ばした"                                         # 会社の行を飛ばしたので、この紙の保存が会社へ届いていない印（次に表と揃えた時に消える）
OWN = "\t自分で紙に残した"                                 # 表の行を 紙のまま にしたのがこの PC だという印。値＝その行の [id, 版]（切り替わる前と、前の器が書いた分は True）


def own_set(top, rows):
    """rows＝{鍵: 紙のまま にした行の [id, 版]。まだ分からなければ True}"""
    d = load(seen_path(top)); d.update({"\t".join(k) + OWN: v for k, v in rows.items()})
    save(seen_path(top), d)


def step_set(top, key, text):
    steps_set(top, [(key, text)])


def steps_set(top, items):
    d = load(seen_path(top))
    for key, text in items:
        k = "\t".join(key) + STEP
        d[k] = [*(x for x in d.get(k, []) if x != sha(text)), sha(text)]
    save(seen_path(top), d)


def seen_set(top, items):
    d = load(seen_path(top))
    for (stage, name), text in items:
        k = f"{stage}\t{name}"
        d.pop(k + STEP, None); d.pop(k + OWN, None); d.pop(k + SKIP, None)
        if text is None:
            d.pop(k, None)
        else:
            d[k] = sha(text)
    save(seen_path(top), d)


def skip_set(top, rows):
    """会社の行を飛ばしたので、この紙の保存は会社へ届いていない（次に表と揃えた時に消える）。保存に在る文を、会社に在った文と読まないため。
    rows＝{鍵: True（最後に揃えた文から直した紙）か、取り込みで混ぜた文の指紋}"""
    if rows:
        save(seen_path(top), {**load(seen_path(top)), **{"\t".join(k) + SKIP: v for k, v in rows.items()}})


def late(top, table, want):
    """飛ばしている間に保存されて、会社へ届いていない紙のうち、いま送ってよい物 → {鍵: (行, 紙の文)}。
    会社の行が最後に揃えた文のままで、保存に在る紙が、その文から直したか・取り込みで混ぜた物だと言える時だけ（混ぜた物を捨てて前の紙に戻した時は送らない）"""
    out = {}
    for key, v in load(seen_path(top)).items():
        k = tuple(key[:-len(SKIP)].split("\t")) if key.endswith(SKIP) else None
        got = git(top, "ls-files", "-s", "-z", "--", rel_of(*k)).stdout.split(b"\0")[:-1] if k and k not in want else []
        if len(got) != 1 or not got[0].startswith(b"100"):
            continue
        text = judge(k, git(top, "cat-file", "blob", got[0].split()[1].decode()).stdout)[0]
        if text is None or CONFLICT_RX.search(text) or v not in (True, sha(text)):
            continue
        row = table.find(*k)
        if row and "text" in row and row["text"] != text and sha(row["text"]) == load(seen_path(top)).get("\t".join(k)) and not torn(k, row, text):
            out[k] = row, text
    return out


# ---------------------------------------------------------------- 紙
def judge(key, raw, regular=True, twin=False):
    """紙 1 件 → (表へ移せる本文, None) か (None, 紙に残す理由)"""
    stage, name = key
    if twin:
        return None, K_TWIN
    if not regular:
        return None, K_FILE
    try:
        t = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, K_CODE
    if "\0" in t:
        return None, K_CODE
    if not t.strip(BLANK):
        return None, K_EMPTY
    if len(t.encode("utf-16-le")) // 2 > BODY_MAX:
        return None, K_LONG
    if not Table.fits(stage, name):
        return None, K_NAME
    if len(Table._head(stage, name, t)[0].encode("utf-16-le")) // 2 > TITLE_MAX:
        return None, K_TITLE
    try:
        row = Table.split(stage, name, t)
        row["cols"]["title"] = row["cols"].get("title") or Table._head(stage, name, t)[0]      # 会社へ送る形と同じ。題の無い箱は、表では名前が題になる＝組み直すと紙と違う
        back = Table.join({"state": row["cols"].get("state") or "起案", **row, "cols": {k: v.strip(BLANK) or None if isinstance(v, str) else v for k, v in row["cols"].items()}})   # 社は値の前後の空白を落とす
    except ValueError:
        back = None
    if back != t:
        return None, K_BACK
    return t, None


def rel_of(stage, name):
    return f"{DESK}/{name}.md" if stage == PAPER else f"{BOXES}/{name}/status.md"


def key_of(rel):
    """本陣からの道 → (段, 名前)。箱と受付の本文でなければ None"""
    p = nfc(rel).split("/")
    if len(p) == 2 and p[0] == DESK and p[1].endswith(".md") and not p[1].startswith("."):
        return PAPER, p[1][:-3]
    if len(p) == 3 and p[0] == BOXES and p[2] == "status.md" and not p[1].startswith("."):
        return BOX, p[1]
    return None


def paper_files(hj):
    """{(段, 名前): [手元の実際の道]}（Mac は名前を分解した形で返すことがある＝鍵は NFC に揃える。2 本以上＝同じ名前が 2 つ）"""
    out = {}
    desk, boxes = os.path.join(hj, DESK), os.path.join(hj, BOXES)
    cand = [(f"{DESK}/{f}", os.path.join(desk, f)) for f in (sorted(os.listdir(desk)) if os.path.isdir(desk) else [])]
    cand += [(f"{BOXES}/{d}/status.md", os.path.join(boxes, d, "status.md")) for d in (sorted(os.listdir(boxes)) if os.path.isdir(boxes) else [])]
    for rel, path in cand:
        k = key_of(rel)
        if k and os.path.lexists(path):
            out.setdefault(k, []).append(path)
    return out


def read_raw(hj, path):
    """git に保存される形の中身。改行を替える設定（Windows の CRLF）でも、保存の門が見る中身と同じになる（本陣の保存の置き場には何も書かない）"""
    with open(path, "rb") as f:
        raw = f.read()
    if b"\r\n" in raw:
        rel = os.path.relpath(path, hj).replace(os.sep, "/")
        with tempfile.TemporaryDirectory() as t:
            env = {"GIT_OBJECT_DIRECTORY": t}
            oid = git(hj, "hash-object", "-w", f"--path={rel}", "--stdin", inp=raw, env=env).stdout.decode().strip()
            raw = git(hj, "cat-file", "blob", oid, env=env).stdout
    return raw


def read_paper(hj, key, paths):
    """手元の紙 1 件 → judge の答え"""
    p = paths[0]
    regular = os.path.isfile(p) and not os.path.islink(p) and not (key[0] == BOX and os.path.islink(os.path.dirname(p)))
    return judge(key, read_raw(hj, p) if regular and len(paths) == 1 else b"", regular, len(paths) > 1)


def read_papers(hj):
    """→ ({鍵: 移せる本文}, {鍵: 紙に残す理由})"""
    papers, kept = {}, {}
    for k, paths in paper_files(hj).items():
        text, why = read_paper(hj, k, paths)
        if why:
            kept[k] = why
        else:
            papers[k] = text
    return papers, kept


def keep_dir(why):
    """紙を置き換える前の控えの置き場（git に載らない所）"""
    return os.path.join(os.path.dirname(HERE), TMP_DIR, why + "-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))


def keep_paper(keep, k, path):
    with open(path, "rb") as f:
        put(os.path.join(keep, *rel_of(*k).split("/")), f.read())


def write_paper(hj, path, text):
    raw = text.encode("utf-8")
    if os.path.exists(path):
        with open(path, "rb") as f:
            old = f.read()
        if b"\r\n" in old and b"\r\n" not in read_raw(hj, path):
            raw = raw.replace(b"\n", b"\r\n")
    put(path, raw)


# ---------------------------------------------------------------- 会社の表（口を撃つのはここだけ。箱を読み書きする共通の部品が入ったら、この中だけを差し替える）
class Table:
    MCP = "company-ops"
    # 権限が無い人が箱の口を撃つと、入口は code を付けずに文だけを返す（HTTP も 200）＝文で見分けるのはここだけ
    NO_RIGHT = ("Insufficient permissions", "口座の対応付けがありません")
    NO_RIGHT_SAY = "今の会社で、箱と受付を扱う権限が無い（会社のオーナーに、経営の権限を付けてもらうと使える）"

    def __init__(self, shelf):
        self.shelf = shelf
        self.seat = shelf[-16:-8]                       # 口は席の id（8 桁）を求める。会員の席は id を持たない＝棚の名から決める
        self.who = None                                 # 会社と本人から社が決める、中身の分からない鍵（棚の口の返りに付く）
        self.requester = {"kind": "席", "seat_key": shelf, "seat_id": self.seat}

    # --- 撃つ
    def _call(self, tool, args):
        """→ (返りの JSON, 誤りの code。通れば None)。届かない・答えが読めないは Stop(社へ届かない)"""
        try:
            status, text, err = _mcp.call(self.MCP, tool, args)
        except _mcp.McpError as e:
            raise Stop(f"社へ届かない（{str(e)[:160]}）", R_NET)
        try:
            obj = json.loads(text)
        except ValueError:
            obj = None
        if status == 200 and not err and isinstance(obj, dict):
            if tool == "manage_shelf":
                self.who = obj.get("account_key") or self.who
            return obj, None
        code = obj.get("code") if isinstance(obj, dict) else None
        if code == "OPS_BOX_UNAVAILABLE":                 # 社の側の一時の不調
            raise Stop("社へ届かない（社の側で権限を確かめられない）", R_NET)
        if isinstance(code, str) and code.startswith("OPS_BOX_"):
            return obj, code
        if status in (401, 403) or any(w in str(text) for w in self.NO_RIGHT):
            raise Stop(self.NO_RIGHT_SAY, R_PERM)
        raise Stop(f"社へ届かない（HTTP {status}）", R_NET)

    def _ok(self, tool, args):
        obj, code = self._call(tool, args)
        if code:
            self._raise(obj, code, args)
        return obj

    def _raise(self, obj, code, args):
        if code == "OPS_BOX_VERSION":
            raise Conflict("表の本文が先に変わっている", R_CUT)
        if code == "OPS_BOX_SHELF_FORBIDDEN":
            raise Stop(self.NO_RIGHT_SAY, R_PERM)
        # 見えない棚は、棚の口では SHELF_NOT_FOUND・箱の口では「箱が無い」と同じ code。棚を名指した時だけ、棚が無いと読む
        if code == "OPS_BOX_SHELF_NOT_FOUND" or code == "OPS_BOX_NOT_FOUND" and "shelf" in args:
            raise Stop("今の会社にこの本陣の棚が無い（移したときと会社か口座が違うか、別の PC で消した）", R_PERM)
        why = "・".join(str(w) for w in (obj.get("why") or [])) or str(obj.get("error") or code)
        if code == "OPS_BOX_SHELF_NOT_YET_OPEN":
            raise NotOpen(why)
        raise Stop(f"表が断った: {why[:300]}", R_DIFF if code == "OPS_BOX_SHELF_MISMATCH" else R_READ if code == "OPS_BOX_INVALID" else R_CUT)

    # --- 棚
    def state(self):
        """棚の状態の語。棚がまだ無い（人の棚・別の会社も同じ答え）なら None"""
        row = self.info()
        return row and row.get("state")

    def info(self):
        """棚の行（状態・見せている相手）。無ければ None"""
        obj, code = self._call("manage_shelf", {"action": "status", "shelf": self.shelf})
        if code == "OPS_BOX_SHELF_NOT_FOUND":
            return None
        if code == "OPS_BOX_SHELF_FORBIDDEN":
            raise Stop(self.NO_RIGHT_SAY, R_PERM)
        rows = [s for s in (obj.get("shelves") or []) if s.get("shelf") == self.shelf] if not code else []
        if len(rows) != 1:
            raise Stop("棚の状態を読めない", R_NET)
        if rows[0].get("owner") is not True:
            raise ByHand("この本陣の棚の持ち主ではない（書けるのは持ち主だけ）", R_PERM)
        self.row = rows[0]
        return rows[0]

    @classmethod
    def mine(cls):
        """今の会社に在る、自分が持ち主の棚のうち、会社の表が正本の物と、紙へ戻した物（新しい順）"""
        rows = cls("honjin-" + "0" * 16)._ok("manage_shelf", {"action": "status"}).get("shelves") or []
        rows = [r for r in rows if r.get("owner") is True and r.get("state") in (S_TABLE, S_BACK) and re.fullmatch(r"honjin-[0-9a-f]{16}", str(r.get("shelf")))]
        return sorted(rows, key=lambda r: str(r.get("switched_at") or ""), reverse=True)

    def begin(self, kit_version):
        self.row = self._ok("manage_shelf", {"action": "begin", "shelf": self.shelf, "kit_version": kit_version})["shelf"]
        return self.row["state"]

    def switch(self, count, digest):
        return self._ok("manage_shelf", {"action": "switch", "shelf": self.shelf, "count": count, "digest": digest})["shelf"]["state"]

    def stop(self, reason):
        self.row = self._ok("manage_shelf", {"action": "stop", "shelf": self.shelf, "reason": reason})["shelf"]

    def back(self):
        self._ok("manage_shelf", {"action": "back", "shelf": self.shelf})

    def was_erased(self, who):
        """棚が見つからないのは、消されたからか。会社か本人が移したときと違うだけなら False（同じと確かめられなければ False）"""
        obj, code = self._call("manage_shelf", {"action": "status"})
        return not code and bool(who) and obj.get("account_key") == who and self.shelf not in [r.get("shelf") for r in obj.get("shelves") or []]

    @staticmethod
    def names(ids):
        """見せている相手の名前。引けない人（会社のオーナーでない）には人数だけを出す"""
        try:
            status, text, err = _mcp.call("setup-ops", "list_staff", {})
            staff = {m["operator_id"]: m.get("name") for m in json.loads(text)["members"]} if status == 200 and not err else {}
        except (_mcp.McpError, ValueError, KeyError, TypeError):
            staff = {}
        return "・".join(f"{staff[i]} さん" if staff.get(i) else "お名前を引けない方" for i in ids)

    def erase(self, count):
        """棚ごと消す（終わった箱も記録も）。count＝今見えている開いた行の数。社の数え直しと違えば、社は 1 件も消さない"""
        self._ok("manage_shelf", {"action": "erase", "shelf": self.shelf, "count": count})

    def unseen(self):
        """箱の口からも、棚ごと見えなくなったか（空の一覧が返るうちは、棚はまだ在る）"""
        _, code = self._call("list_boxes", {"shelf": self.shelf, "limit": 1})
        if code not in (None, "OPS_BOX_NOT_FOUND"):
            raise Stop("表の一覧を読めない", R_CUT)
        return code is not None

    # --- 箱
    # 表の名前: 受付は「受付-」を頭に付ける。口が受けない字（空白・:）は %XX にする（会員に名前を直させない）。
    #   閉じた箱は表では開き直せない。再開した箱は「%23<代>」を付けた新しい行にする（% は必ず %25 にするので本物の名前とぶつからない）
    @staticmethod
    def slug(stage, name, gen=1):
        s = re.sub(r"[%:\s\ufeff]", lambda m: "".join(f"%{b:02X}" for b in m.group().encode("utf-8")), nfc(name))
        if re.fullmatch(r"\d+", s) or stage == BOX and s.startswith("受付-"):      # 後ろ＝同じ名の受付と 1 つの行を取り合わない
            s = "".join(f"%{b:02X}" for b in s[0].encode("utf-8")) + s[1:]
        s = ("受付-" if stage == PAPER else "") + s
        if len(s.encode("utf-16-le")) // 2 > SLUG_MAX:    # 紙に残す分だけがここへ来る。「%2A」は上の決まりからは出ない＝本物の名前とぶつからない
            s = re.sub(r"%[0-9A-F]?$", "", s[:80]) + "%2A" + sha(nfc(name))[:16]
        return s + (f"%23{gen}" if gen > 1 else "")

    @classmethod
    def fits(cls, stage, name):
        try:
            return "%2A" not in cls.slug(stage, name) and cls.name(stage, cls.slug(stage, name)) == nfc(name)
        except Stop:
            return False

    @classmethod
    def called(cls, stage, slug):
        """名前。会社の側で付いた、紙の名前にできない名なら slug のまま（終わった行を書き出す時だけ。開いた行は _row が先に飛ばす）"""
        try:
            return cls.name(stage, slug)
        except (Stop, ValueError):
            return nfc(slug)

    @staticmethod
    def name(stage, slug):
        s = re.sub(r"%23\d+$", "", slug)
        if stage == PAPER:
            if not s.startswith("受付-"):
                raise ByHand("表の受付の名前が読めない", R_CUT)
            s = s[3:]
        s = re.sub(r"(?:%[0-9A-F]{2})+", lambda m: bytes.fromhex(m.group().replace("%", "")).decode("utf-8"), s)
        if s in ("", ".", "..") or re.search(r"[/\\\0\r\n]", s):          # 表の中身で本陣の外へ書かない
            raise ByHand("表の箱の名前が紙の道にできない", R_CUT)
        return s

    # --- 本文 ⇔ 表の中身と列
    # 列が正本の欄: title・state・手番・返事の場所・next。残りの欄は本文の行に値ごと残す
    #   updated＝紙の日付（表の updated_at は行を書いた時刻で別の事実）・n と 配車＝社が付ける値で、紙に無い行が増える
    # state だけは本文の行にも残ることがある: 表の状態は 起案 → 実行中 → 閉じた の一方通行で、ほかの語も持てない。
    #   ⇒ 読む側の決まりは 1 つ: **本文の行に state の値が在れば、それが勝つ**。無ければ列（見分けるのは in_text だけ）
    IN_TEXT = ("updated", "n", "配車")

    # 紙が持てない欄（会社の側で書き足した分。受付＝題・次の 1 手・返事の場所・今の様子／箱＝要件）は、在る時だけ、紙の終わりの節に出す。
    #   ⇒ 受付も箱も「行の全部＝紙の文」になる＝比べるのはいつも紙の文だけ。節の形が 1 字でも崩れていれば、節と数えずに本文のまま残す（add_out が元の文に戻るかで決める）
    ADD_TOP, ADD_NOW, ADD_REQ, ADD_END = "\n<!-- 会社の中で書き足した分: ここから（道具が書いた節） -->\n", "今の様子:\n", "要件:\n", "<!-- 会社の中で書き足した分: ここまで（書き足す時は、この節より上に書く） -->\n"
    ADD_KEYS = (("title", "題"), ("teban", "手番"), ("next", "次の 1 手"), ("reply_place", "返事の場所"))      # 手番＝頭の無い受付の時だけ（頭が在れば頭に書く）
    TEBAN = ("teban_who", "teban_what", "teban_kenshou")

    @staticmethod
    def _tail(col):
        """「誰が｜何を｜」の終わりの ｜ は『何を』の文が持つ（会社の列は空の実測を持てない。落とすと、組んだ文が元に戻らない）"""
        return {**col, "teban_what": col["teban_what"] + "｜", "teban_kenshou": None} if col.get("teban_kenshou") == "" and col.get("teban_what") else col

    @staticmethod
    def add_on(text, cols, body, word=ADD_NOW):
        """紙の文に、書き足した分の節を付ける。無ければ紙の文のまま"""
        esc = lambda v: v.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")      # 欄の値は 1 行に置く
        out = "".join(f"{name}: {esc(cols[key])}\n" for key, name in Table.ADD_KEYS if cols.get(key)) + (word + body + "\n" if body else "")
        return text + Table.ADD_TOP + out + Table.ADD_END if out else text

    @staticmethod
    def add_out(text, word=ADD_NOW):
        """add_on の逆 → (節を除いた文, 欄, 本文の欄)"""
        at = text.rfind(Table.ADD_TOP)
        if at < 0 or not text.endswith(Table.ADD_END):
            return text, {}, ""
        head, now = [*re.split("^" + word, text[at + len(Table.ADD_TOP):-len(Table.ADD_END)], maxsplit=1, flags=re.M), ""][:2]
        put = lambda v: re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\r"}.get(m[1], m[1]), v)
        cols = {key: put(line[len(name) + 2:]) for line in head.split("\n") for key, name in Table.ADD_KEYS if line.startswith(name + ": ")}
        got = text[:at], cols, now[:-1]
        return got if Table.add_on(*got, word) == text and all(v == v.strip(BLANK) for v in cols.values()) else (text, {}, "")

    @staticmethod
    def in_text(now_text):
        head = parts._HEAD.match(now_text)
        return Table.IN_TEXT + (("state",) if head and re.search(r"^state:[ \t]*\S", head[1], re.M) else ())

    @staticmethod
    def split(stage, name, text, running=False):
        """紙の文 → {stage, slug, content, cols}。running＝表の行がもう 実行中（起案 へは戻せない）。読めない形は ValueError"""
        slug = Table.slug(stage, name)
        if stage == PAPER:
            def row(body, more, now):
                col, body = (dict(zip(Table.TEBAN, more.pop("teban").split("｜", 2))), body) if "teban" in more else parts.split_ticket(body)
                col = Table._tail(col)
                return {"stage": stage, "slug": slug, "cols": {**col, **more}, "content": {"stage": stage, "requirements": body, "now_text": now}}
            r = row(*Table.add_out(text))
            # 組み直して元の文に戻る時だけ、節と数える（節の題を紙の題にそろえた時など、今の決まりでは節に出ない欄が在れば、全部を本文のまま持つ）
            return r if Table.join(r) == text else row(text, {}, "")
        text, more, req = Table.add_out(text, Table.ADD_REQ)
        if more:                                          # 箱の節が持つのは 要件 だけ（ほかの欄は、箱の頭に置き場が在る）
            text, req = Table.add_on(text, more, req, Table.ADD_REQ), ""
        col, now = parts.split_status(text, "honjin", Table.IN_TEXT)
        if col["state"] != "実行中" and (running or col["state"] != "起案"):
            col, now = parts.split_status(text, "honjin", (*Table.IN_TEXT, "state"))
        col = Table._tail(col); col["teban_ref"] = None   # 他の箱 の相手は『何を』の文がそのまま持つ
        return {"stage": stage, "slug": slug, "cols": col, "content": {"stage": stage, "requirements": req, "now_text": now}}

    @staticmethod
    def join(row):
        """split の逆。row＝{stage, slug, content, cols, state（列の状態・箱だけ）}"""
        c, cols = row["content"], row["cols"]
        if row["stage"] == KEPT:
            return ""
        if stage_of(row) == BOX:
            return Table.add_on(Table._join_box({**cols, "state": row["state"]}, c["now_text"]), {}, c["requirements"], Table.ADD_REQ)
        body, more = c["requirements"], dict(cols)
        try:
            text = parts.join_ticket(cols, body)
            whole = not cols.get("teban_who") or not parts.split_ticket(body)[0]
        except ValueError:
            whole = False
        if not whole:                                     # 手番を書く頭が無い（か、頭にもう別の値が在る）＝ほかの欄と同じ節へ
            text, more["teban"] = body, "｜".join(cols[k] for k in Table.TEBAN if cols.get(k) is not None)
        if (cols.get("title") or "").strip(BLANK) == Table._head(PAPER, Table.called(PAPER, row["slug"]), body)[0].strip(BLANK):
            more["title"] = None                          # 題が紙の題のまま＝節に出さない（社は両端の見えない字を落とす）
        return Table.add_on(text, more, c["now_text"])

    @staticmethod
    def _join_box(cols, now):
        """箱の列と本文 → status.md。会社の席は、頭の無いふつうの文も、列と違う値の入った頭も書ける＝その時は頭を列から組み、本文は 1 字も変えずに後ろへ置く。
        保存の門（kiroku.py --check）が要ると言う欄は、足りない分だけ頭の終わりに足す（欄の一覧は kiroku の 1 か所。空では通らない 3 つにだけ値を入れる）"""
        day = parts._instant(cols["created_at"]).date().isoformat() if cols.get("created_at") else ""      # 開いた日。書くたびに動く updated_at を使うと、手番を替えただけで紙の文が変わる
        need = kiroku.dump_frontmatter({"owner": "会社の席", "absorb": "なし", "updated": day})
        keys = Table.in_text(now)
        try:
            said, blank = parts.split_status(now, "honjin", keys); said = Table._tail(said)
            if all(v is None or v == cols.get(k) for k, v in said.items() if k != "teban_ref"):
                if any(said.values()):                    # 列の値が本文にも書いてある＝会社の席が手で書いた頭（紙から移した行は、値を抜いて持つ）
                    head = parts._HEAD.match(blank); have = {x.partition(":")[0] for x in head[1].split("\n")}
                    more = [x for x in need.split("\n")[1:-2] if x.partition(":")[0] not in have]
                    blank = blank[:head.end(1)] + "".join("\n" + x for x in more) + blank[head.end(1):]
                return parts.join_status(cols, blank, keys)
        except ValueError:
            pass
        return parts.join_status(cols, need + now, Table.IN_TEXT)

    @staticmethod
    def _row(box, content):
        """社の 1 行。key＝(段, 名前)・text＝紙の形に組み直した文（閉じた行は 手番 と state を社が替えているので、紙と同じ文には戻らない＝組まない）。
        この道具の決まりで紙と行き来できない行には、text の代わりに why（訳）を付ける＝どの手も、その 1 件だけを飛ばす"""
        r = {"id": box["id"], "slug": box["slug"], "paper": box.get("paper_path"), "shelf": box["shelf"], "version": box["version"], "at": box["updated_at"], "state": box["state"], "seat": box.get("seat_id"),
             "open": box["state"] in ("起案", "実行中"), "stage": content["stage"], "content": content, "cols": {**parts._cols(box), "created_at": box.get("created_at")}}
        if not r["open"] or r["stage"] == KEPT:
            return r
        k, why = Table.key(r)
        if why:
            return {**r, "why": why}
        try:
            text = Table.join(r); why = judge(k, text.encode("utf-8"))[1]
            return {**r, "key": k, **({"why": why} if why else {"text": text})}
        except (ValueError, Stop) as e:
            return {**r, "why": f"{K_SLUG}: {e}"}

    @staticmethod
    def key(r):
        """行の名前 → ((段, 名前), None)。紙の名と行き来できない名なら (None, 訳)"""
        try:
            k = stage_of(r), Table.name(stage_of(r), r["slug"])
            gen = re.search(r"%23(\d+)$", r["slug"])
            return (k, None) if Table.slug(*k, int(gen[1]) if gen else 1) == nfc(r["slug"]) else (None, K_SLUG)
        except (ValueError, Stop) as e:
            return None, f"{K_SLUG}: {e}"

    def _list(self, **where):
        """棚の一覧を全部（頁送り）"""
        cursor, seen = None, set()
        while True:
            obj = self._ok("list_boxes", {"shelf": self.shelf, **where, **({"cursor": cursor} if cursor else {})})
            yield from obj["boxes"]
            cursor = obj.get("next_cursor")
            if not cursor:
                return
            if cursor in seen:
                raise Stop("表の一覧が終わらない", R_CUT)
            seen.add(cursor)

    def _pages(self, **where):
        """棚の行を本文つきで全部"""
        for b in self._list(export=True, limit=20, **where):
            if b.get("shelf") != self.shelf:
                raise Stop("表の答えに別の棚の箱が在る", R_CUT)
            yield self._row(b, b["content"])

    def light(self):
        """開いている行の全部を、本文なしで → {表の名前: 行（鍵・段・stamp の 4 つ。紙と行き来できない名の鍵は None）}。社がまだこの一覧を持たなければ None（そのほかの断りと不通は投げる）"""
        try:
            return {b["slug"]: {"id": b["id"], "slug": b["slug"], "shelf": self.shelf, "version": b["version"], "at": b["updated_at"], "body_sha": b["body_sha"], "state": b["state"], "open": True, "stage": b["stage"],
                                "key": None if b["stage"] == KEPT else self.key(b)[0]}
                    for b in self._list(versions=True, limit=2000)}
        except Stop as e:
            if e.reason != R_READ:
                raise
            return None

    def read_new(self, hj):
        """read_all と同じ答え。前に写した時から会社の行も手元の紙も変わっていない物だけは、本文を引かず、手元の紙の文を使う"""
        light = self.light()
        if light is None:
            return self.read_all()
        had, papers, same, ids = copied(hj), read_papers(hj)[0], [], []
        for r in light.values():
            k = r["key"]
            if k and k in papers and had.get("\t".join(k)) == [*stamp(r), sha(papers[k])]:
                same.append({**r, "text": papers[k]})
            else:
                ids.append(r["id"])
        for i in range(0, len(ids), 20):                  # 引く間に閉じられた行は、もう開いていない
            same += [r for r in self._pages(ids=ids[i:i + 20]) if r["open"]]
        return self._sort(same)

    def read_all(self):
        """開いている箱と受付の全部 → ({(段, 名前): 行}, [紙に写さない行＝紙のまま の行と、飛ばす行（why つき＝odd_of）])"""
        return self._sort(self._pages())

    def _sort(self, found):
        rows, rest = {}, []
        for r in found:
            if r["stage"] == KEPT or "why" in r:
                rest.append(r)
            else:
                rows.setdefault(r["key"], []).append(r)
        rest += [{**r, "why": "同じ名前の物が、会社の中に 2 つ在る"} for rs in rows.values() if len(rs) > 1 for r in rs]
        return {k: rs[0] for k, rs in rows.items() if len(rs) == 1}, rest

    def read_closed(self):
        """終わった箱と受付の全部（消す前に、同じ文がこの PC に在るかを見るためだけに読む）"""
        rows = list(self._pages(state=["完了", "吸収済"]))
        if any(r["open"] for r in rows) or len({r["slug"] for r in rows}) != len(rows):
            raise Stop("終わった分の一覧が読めない", R_CUT)
        return rows

    def _get(self, slug):
        obj, code = self._call("list_boxes", {"box": f"{self.shelf}:{slug}", "export": True, "limit": 1})   # limit＝ついて来る記録の数（使わない）
        if code == "OPS_BOX_NOT_FOUND":
            return None
        if code or not obj.get("content"):
            raise Stop("表の箱を読めない", R_CUT)
        return self._row(obj["box"], obj["content"])

    def find(self, stage, name):
        """開いている行（移した行・「紙のまま」の行・飛ばす行）。無ければ None"""
        for gen in range(1, 100):
            r = self._get(self.slug(stage, name, gen))
            if r is None or r["open"]:
                return r
        raise ByHand("同じ名前の箱が多すぎる", R_CUT)

    @staticmethod
    def _head(stage, name, text):
        fm = kiroku.parse_frontmatter(text) or {}
        title = " ".join(str(fm.get("title") or name).split())
        started = stage == BOX and " ".join(str(fm.get("state") or "").split()) != "起案"
        return title, started

    def _columns(self, stage, name, text, running=False):
        """→ (本文, 口の引数の形の列)。text が None＝「紙のまま」の行（中身も状態も送らない）"""
        if text is None:
            return {"stage": KEPT, "requirements": "", "now_text": ""}, {"title": f"（{KEPT}）", "teban": None, "reply_place": None, "next": None}
        r = self.split(stage, name, text, running); c = r["cols"]
        return r["content"], {"title": c.get("title") or self._head(stage, name, text)[0], "teban": parts._teban(c),
                              "reply_place": c.get("reply_place"), "next": c.get("next")}

    @staticmethod
    def _args(cols, teban="teban"):
        return {(teban if k == "teban" else k): v for k, v in cols.items()}

    def open(self, stage, name, text, importing=False, slug=None, step=None, look=False, row=None):
        """箱を 1 つ足す。importing＝取り込み中（状態と席を最初から付けて足す・同じ名の開いた行は置き換わる）。text が None＝「紙のまま」の行。
        slug＝置き換える行の名／look＝閉じた行を置き換えないよう先に見る（初めて移す棚には閉じた行が無い）
        row＝置き換える今の行。会社の側で受領した受付なら、段・状態・席をそのまま守る → 足した行（社の形）"""
        started = text is not None and self._head(stage, name, text)[1]
        content, cols = self._columns(stage, name, text)
        taken = text is not None and stage == PAPER and row and row["stage"] == BOX
        if taken:
            content = {**content, "stage": BOX}
        desk = stage == PAPER and not taken
        for gen in range(1, 100):
            to = slug or self.slug(stage, name, gen)
            if look and not slug:
                r = self._get(to)
                if r and not r["open"]:
                    continue                              # 前に閉じた箱の再開＝次の代へ
            args = {"shelf": self.shelf, "slug": to, "seat": self.seat, "requester": self.requester,
                    **{k: v for k, v in self._args(cols).items() if v is not None},
                    "paper_path": f"{DESK}/{to[3:]}.md" if desk else f"{BOXES}/{to}/status.md",
                    "content": {**content, "evidence_at": None if desk or text is None else f"{BOXES}/{to}/証跡/"}}
            if importing:
                args["import"] = {"state": "実行中", "seat_id": self.seat} if started else {"state": "起案"}
                if taken:
                    args["import"] = {"state": row["state"], **{k: v for k, v in (("seat_id", row["seat"]), ("dispatched_at", row["cols"].get("dispatched_at"))) if v}}
            elif started and step:
                step(self.join({"state": "起案", **self.split(stage, name, text)}))
            obj, code = self._call("open_box", args)
            if code == "OPS_BOX_DUPLICATE":
                r = self._get(to)
                if r and not r["open"]:
                    continue                              # 前に閉じた箱の再開＝次の代へ
                raise Conflict("同じ名前の箱が表に在る", R_CUT)
            if code:
                self._raise(obj, code, args)
            return self._start(obj["box"], cols["teban"]) if started and not importing else obj["box"]
        raise ByHand("同じ名前の箱が多すぎる", R_CUT)

    def _start(self, box, teban=None):
        return self._ok("hand_off", {"box": box["id"], "expect_version": box["version"], "to": teban,
                                     "dispatch": {"seat_id": self.seat}, "seat": self.seat})["box"]

    def write(self, stage, name, row, text, step=None):
        """読んだ版が今の版のときだけ、本文と列を 1 回で書く。「紙のまま」の行なら箱か受付に、text が None なら「紙のまま」に変わる。
        step＝口を 2 回撃つ手で、間に表に立つ文を先に渡す（そこで切れても、次の保存がこの PC の続きだと分かる）→ 書いた行（社の形）"""
        start = text is not None and row["state"] == "起案" and self._head(stage, name, text)[1]
        content, cols = self._columns(stage, name, text, row["state"] == "実行中")
        old = {"title": row["cols"].get("title"), "teban": parts._teban(row["cols"]), "reply_place": row["cols"].get("reply_place"), "next": row["cols"].get("next")}
        if start and step:
            step(self.join({"state": "起案", **self.split(stage, name, text)}))
        if text is not None and row["stage"] == BOX:
            content = {**content, "stage": BOX}           # 会社の側で受領した受付は、紙が受付のままでも、表では箱
        keep = row["content"].get("evidence_at") if text is not None and row["stage"] != KEPT else None if stage == PAPER or text is None else f"{BOXES}/{row['slug']}/証跡/"
        box = self._ok("write_box", {"box": f"{self.shelf}:{row['slug']}", "expect_version": row["version"], "seat": row["seat"] or self.seat,
                                     "content": {**content, "evidence_at": keep},
                                     **self._args({k: v for k, v in cols.items() if v != old[k]}, "to")})["box"]
        return self._start(box, cols["teban"]) if start else box

    def close(self, row, evidence, step=None):
        """口が閉じるのは、手番が空で席の付いた箱だけ（「紙のまま」の行はそのまま閉じる）"""
        ref, version, seat, now = f"{self.shelf}:{row['slug']}", row["version"], row["seat"], row
        def will(**k):
            nonlocal now
            now = {**now, **k}
            if step:
                step(self.join(now))
        if row["stage"] != KEPT:
            if parts._teban(row["cols"]):
                will(cols={**row["cols"], "teban_who": None, "teban_what": None, "teban_kenshou": None})
                version = self._ok("write_box", {"box": ref, "expect_version": version, "seat": seat or self.seat, "to": None})["box"]["version"]
            if row["state"] == "起案":
                will(state="実行中")
                b = self._start({"id": ref, "version": version}); version, seat = b["version"], b.get("seat_id")
        self._ok("close_box", {"box": ref, "expect_version": version, "state": "完了", "seat": seat or self.seat,
                               "evidence": evidence.encode("utf-16-le")[:38000].decode("utf-16-le", "ignore").strip(BLANK) or "（紙から外した）", "formula": "（式にできない・本陣の紙で閉じた）",
                               "archive_path": f"{ARCHIVE}/"})


def digest_of(live, kept):
    """表の行の全部（紙のまま も）→ 社の数え直しと同じ指紋"""
    lines = sorted(f"{r['stage']}\t{nfc(r['slug'])}\t{sha(r['content']['requirements'] + r['content']['now_text'])}\n".encode("utf-8")
                   for r in [*live.values(), *kept])
    return hashlib.sha256(b"".join(lines)).hexdigest()


def each(fn, items):
    """口は 1 回に 1 秒ほどかかる＝4 本ずつ撃つ。1 つでも落ちたら残りを撃たずに投げる"""
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        fs = [ex.submit(fn, *i) for i in items]
        try:
            for f in fs:
                f.result()
        except BaseException:
            for f in fs:
                f.cancel()
            raise


def odd_of(rows):
    """紙と行き来できないので飛ばす行。会社の中には在る＝「無い」「終わった」と読まない（紙を片付けない・同じ名で足さない・消す手へ進まない）"""
    return [r for r in rows if "why" in r]


def tell(live, rest):
    """飛ばした行と、会社の側で段の替わった受付を、1 件 1 行で言う"""
    for k, r in sorted(live.items()):
        if r["stage"] != k[0]:
            say(TEXT["受領した"].format(rel=rel_of(*k)))
    for r in odd_of(rest):
        say(TEXT["飛ばした"].format(name=r["slug"], why=r["why"]))
    if odd_of(rest):
        say(TEXT["飛ばした物の抜け方"])


def bases_of(rows):
    """「紙のまま」の行 → 代の印を外した表の名前 [並べた物]"""
    return sorted(re.sub(r"%23\d+$", "", r["slug"]) for r in rows)


def kept_slugs(keys):
    return sorted(Table.slug(*k) for k in keys)


# ---------------------------------------------------------------- 印と前提
def mark_of(hj):
    p = os.path.join(hj, *MARK.split("/"))
    if not os.path.lexists(p):
        return None
    m = load(p)
    ok = isinstance(m, dict) and (m.get("選び") in (MOVE, STAY)) and (
        ("棚" not in m and m["選び"] == STAY) or bool(re.fullmatch(r"honjin-[0-9a-f]{16}", str(m.get("棚")))))
    if not ok:
        raise Stop(f"印の紙 {MARK} が読めない（中身が違う）")
    if m["選び"] == MOVE and erased(hj, m):               # 別の PC が会社の中の分を消した＝この PC は紙の形で動く
        return {**m, "選び": STAY}
    return m


def mark_key(m):
    return sha(json.dumps(m, ensure_ascii=False, sort_keys=True))[:16]


def erased(hj, m):
    """この印の紙が指す会社の中の分は、もう消えているか。印 1 枚ごとに覚える＝後で移し直した新しい印には効かない"""
    return load(shared_path(hj)).get("erased") == mark_key(m)


def now_text():
    return dt.datetime.now().astimezone().isoformat(timespec="microseconds")


def when(value):
    """社の時刻（世界標準時）→ この PC の時刻の『日付 時:分』。読めなければ 不明"""
    try:
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t.astimezone().strftime("%Y-%m-%d %H:%M") if t.tzinfo else "不明"
    except (ValueError, OverflowError, OSError):
        return "不明"


def switched(mark):
    return bool(mark) and mark["選び"] == MOVE


def put_mark(hj, mark, message, more=()):
    """印の紙を置いて、その道だけを保存する（別の PC へは今までの保存と一緒に届く）"""
    save(os.path.join(hj, *MARK.split("/")), mark)
    if not commit(hj, [MARK, *more], message):
        say(f"⚠️ 印の紙 {MARK} は置いたが、保存はできなかった。次の保存に含める")


def commit(hj, paths, message):
    """この道だけを保存する（門は通す）→ 保存できたか。道は標準入力で渡す＝数が多くても、名前に * や [ が在っても効く"""
    names, env = "\0".join(paths).encode("utf-8"), {"GIT_LITERAL_PATHSPECS": "1"}
    from_in = ["--pathspec-from-file=-", "--pathspec-file-nul"]
    if git(hj, "add", *from_in, check=False, inp=names, env=env).returncode:
        return False
    if git(hj, "commit", "-q", "-m", message, *from_in, check=False, inp=names, env=env).returncode == 0:
        return True
    return git(hj, "diff", "--quiet", "HEAD", "--", *paths[:1], check=False, env=env).returncode == 0 and len(paths) == 1


def repo_top(hj):
    """本陣そのものが保存の置き場か（親の保存の置き場の中に居るだけなら違う）"""
    p = git(hj, "rev-parse", "--show-toplevel", check=False)
    top = p.stdout.decode("utf-8", "replace").strip()
    return p.returncode == 0 and os.path.isdir(top) and os.path.samefile(top, hj)


def known_shelf(hj):
    return (mark_of(hj) or {}).get("棚") or load(shared_path(hj)).get("shelf")


def shelf_name(hj):
    """棚の名前。1 度決めた名（印の紙 → この PC の控え）を必ず先に使う＝履歴を作り直しても変わらない。
    まだ無ければ、この本陣の最初の保存から決める＝同じ本陣の写しなら別の PC でも同じ棚・別に建てた本陣は別の棚"""
    known = known_shelf(hj)
    if known:
        return known
    roots = sorted(git_text(hj, "rev-list", "--max-parents=0", "HEAD").split())
    return "honjin-" + hashlib.sha256(("honjin:" + roots[-1]).encode()).hexdigest()[:16]


def not_ready(hj, need_name=True):
    """移せる本陣か。移せない理由（無ければ None）。need_name＝棚の名をこの本陣の履歴から決める"""
    if os.path.lexists(os.path.join(hj, *OTHER_MARK.split("/"))):
        return "別の仕組みで移してある"
    if not repo_top(hj) or git(hj, "rev-parse", "-q", "--verify", "HEAD", check=False).returncode:
        return "本陣がまだ保存されていない"
    if need_name and not known_shelf(hj) and git_text(hj, "rev-parse", "--is-shallow-repository") != "false":
        return "本陣の履歴が途中までしか無い"
    hp = git_text(hj, "config", "--get", "core.hooksPath", check=False)
    gate = os.path.join(hj, os.path.expanduser(hp), "pre-commit") if hp else ""
    try:
        with open(gate, encoding="utf-8") as f:
            wired = HOOK in f.read()
    except (OSError, UnicodeDecodeError):
        wired = False
    if not wired or not os.path.isfile(os.path.join(os.path.dirname(gate), HOOK)):
        return "保存の門が古いか、手を入れてある（移した後の保存を表へ書けない）"
    return None


def kit_version():
    with open(os.path.realpath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


# ---------------------------------------------------------------- 移す
def move(hj):
    """紙 → 表。返り 0＝切り替わった／1＝紙のまま"""
    if switched(mark_of(hj)):
        say("✅ 箱と受付は、もう会社の表に在る"); return 0
    why = not_ready(hj)
    if why:
        say(f"ℹ️ 箱と受付は紙のまま: {why}"); return 1
    table = Table(shelf_name(hj))
    was = load(shared_path(hj)).get("shelf")
    shared_set(hj, want=True, shelf=table.shelf)
    begun, gone, blind = False, [], []
    try:
        state = table.state()
        again = state is not None                         # この棚に取り込んだことが在る＝閉じた行が残っているかもしれない
        if state == S_TABLE:
            # 前の回が切り替えの返事を受け取れずに切れたか、別の PC がもう移した。見分けは、この PC が出した指紋のまま誰も書いていないか
            live, stay_rows = table.read_all()
            papers, kept = read_papers(hj)
            if not odd_of(stay_rows) and {k: r["text"] for k, r in live.items()} == papers and bases_of(stay_rows) == kept_slugs(kept):
                return finish(hj, table, papers, kept, stay_rows if load(shared_path(hj)).get("sent") == digest_of(live, stay_rows) else [])
            if load(shared_path(hj)).get("sent") != digest_of(live, stay_rows):
                raise ByHand("別の PC で、もう会社の表へ移してある。別の PC の保存をこの PC に取り込むと、続きから使える")
        if again:                                         # 戻した棚・途中で切れた棚・切り替えの返事だけ届かなかった棚へ置き直す: 書き始める前に、会社の行を全部見る
            before, stays = table.read_all()
            names = [rel_of(*k) for k in sorted(before) if not writable(*k)]
            if names:                                     # この PC では紙にできない＝見る事も取り込む事もできないまま、閉じてしまう
                raise ByHand(f"この PC では使えない字が名前に在る記録が、会社の中に {len(names)} 件在る（{'・'.join(names)}）。閉じないために止めた。会社の中には 1 件も書いていない。"
                             "その名前を使える PC で移すか、その PC で名前を変えてから移す")
            (lost, blind), other = unseen(hj, before, continuing(hj, table)), stays_elsewhere(hj, stays)
            other, gone = [n for n, here in other if here], [n for n, here in other if not here]
            if lost:
                raise ByHand(f"会社の中に、このパソコンがまだ見ていない文が {len(lost)} 件在る（{'・'.join(rel_of(*k) for k in lost)}）。上書きしないために止めた。会社の中には 1 件も書いていない。"
                             "先に `python3 scripts/honjin.py pull-boxes <本陣>` で最新を取り込み、確かめてから移す")
            if other:                                     # 紙が無い分は、会社の中にも文が無い印だけ＝閉じても何も失わない
                raise ByHand(f"別の PC の紙が正本の記録が {len(other)} 件在る（{'・'.join(other)}）。会社の中に文が無いので比べられず、この PC の紙は古いかもしれない。止めた。会社の中には 1 件も書いていない。"
                             "その PC の保存をこの PC に取り込んでから移す（その PC がもう無ければ、この PC の紙の名前を変えてから移す）")
            marks = [rel_of(*k) for k, t in sorted(read_papers(hj)[0].items()) if CONFLICT_RX.search(t)]
            if marks:
                raise ByHand(f"ぶつかった所（<<<<<<< と >>>>>>>）が残っている紙が {len(marks)} 件在る（{'・'.join(marks)}）。1 つに直してから移す")
            if state == S_TABLE:
                table.back()
        if table.begin(kit_version()) != S_IMPORT:
            raise Stop("棚が取り込みを受け付けない", R_CUT)
        begun = True
        shared_set(hj, importing=turn_of(table))
        have, rest = table.read_all()
        odd, stay_rows = odd_of(rest), [r for r in rest if "why" not in r]
        skips = lambda k: k not in have and Table.slug(*k) in bases_of(odd)
        apart = lambda found: [{k: v for k, v in x.items() if not skips(k)} for x in found]      # 飛ばす行と同じ名の紙には、触らず、送らない
        found = read_papers(hj); papers, kept = apart(found); skip_set(hj, {k: True for x in found for k in x if skips(k)})
        old = {b: r for b, r in zip(bases_of(stay_rows), sorted(stay_rows, key=lambda r: bases_of([r])))}
        refused, sent = {}, {}

        def send(k, t):
            row = have.get(k) or old.get(Table.slug(*k))
            slug = row and row["slug"]                    # 前の回に置けた行は、足し直さずに今の紙で置き換える
            try:
                sent[k] = table.open(*k, t, importing=True, slug=slug, look=again, row=have.get(k))
            except Stop as e:
                if e.reason != R_READ:
                    raise
                refused[k] = K_RULE                       # 社がこの 1 件だけを断った＝この 1 件だけ紙に残す
                table.open(*k, None, importing=True, slug=slug, look=again)

        held = load(seen_path(hj))
        steps_set(hj, [(k, t) for k, t in papers.items() if k not in have or have[k]["text"] != t])      # 途中で切れて撃ち直した時に、自分が置いた文だと分かるように
        own_set(hj, dict.fromkeys(kept, True))
        need = set(kept_slugs(kept)) | {Table.slug(*k) for k in papers}
        each(lambda r: table.close(r, "（前の取り込みの残り）"),
             [(r,) for k, r in have.items() if k not in papers] + [(r,) for b, r in old.items() if b not in need])
        for name in gone:
            say(f"  ℹ️ 別の PC の紙にだけ文が在った物の印を閉じた: {name}（その PC の紙はそのまま使える）")
        try:
            each(send, [(k, t) for k, t in papers.items() if k not in have or have[k]["text"] != t])
        finally:
            own_set(hj, dict.fromkeys(refused, True))
        for k in papers:
            if again and "\t".join(k) in held and k not in have and Table.slug(*k) not in old:
                say("  " + TEXT["開き直した"].format(rel=rel_of(*k)))
            if k in blind:
                say(f"  ℹ️ 会社の文を置き換えた: {rel_of(*k)}（前の文は、このパソコンのこれまでの保存に在る）")
        each(lambda k: table.open(*k, None, importing=True, look=again), [(k,) for k in kept if Table.slug(*k) not in old])
        seen_set(hj, [(k, None) for k in have if k not in papers and k not in kept])      # 閉じた箱の控えは要らない
        # 読み戻して照合（社の側でも同じ数え方で確かめる）。写す間に紙が直されていたら、ここで差になる
        live, stay_rows = table.read_all()
        now, now_kept = apart(read_papers(hj))
        rows = {r["id"]: r for r in [*live.values(), *stay_rows]}
        fell = [k for k, box in sent.items() if k not in refused and now.get(k) == papers[k] and box["id"] in rows
                and rows[box["id"]]["version"] == box["version"] and rows[box["id"]].get("text") != papers[k]]
        if fell and len(fell) * 2 < len(papers):          # 置いた後に誰も書いていないのに文が違う＝社の受け方が違う 1 件。この 1 件だけ紙に残す（半分以上なら 1 件の訳ではない＝下で止まる）
            own_set(hj, dict.fromkeys(fell, True))
            for k in fell:
                refused[k] = K_BACK
                table.open(*k, None, importing=True, slug=sent[k]["slug"])
            live, stay_rows = table.read_all()
        for k in refused:
            if now.pop(k, None) is not None:
                now_kept[k] = refused[k]
        diff = sorted(k for k in live.keys() | now.keys() if k not in live or k not in now or live[k]["text"] != now[k])
        known = lambda rows: sorted((r["id"], r["version"]) for r in rows)
        if diff or known(odd_of(stay_rows)) != known(odd) or bases_of(r for r in stay_rows if "why" not in r) != kept_slugs(now_kept):
            raise Stop(f"写した中身が紙と違う（一致 {len(live.keys() | now.keys()) - len(diff)} 件・違い {len(diff)} 件"
                       + (f"・例 {rel_of(*diff[0])}" if diff else "・紙に残す分の数が合わない") + "）", R_DIFF)
        digest = digest_of(live, stay_rows)
        shared_set(hj, sent=digest)
        if table.switch(len(live) + len(stay_rows), digest) != S_TABLE:
            raise Stop("切り替わらなかった", R_CUT)
        tell(live, stay_rows)
        return finish(hj, table, now, now_kept, [r for r in stay_rows if "why" not in r])
    except (Stop, OSError, KeyError, TypeError, ValueError) as e:      # 後ろの 4 つ＝紙や控えに書けない・口の答えの形が違う
        reason = e.reason if isinstance(e, Stop) else R_CUT
        if begun and reason == R_NET:
            reason = R_CUT
        if reason:
            try:
                same = begun and table.info() is not None and continuing(hj, table)      # 間に別の PC が始めていたら、この PC の続きとは控えない
                table.stop(reason)
                if same:
                    shared_set(hj, importing=turn_of(table))
            except Stop:
                pass                                      # 止まった印を社に残せないだけ。紙はそのまま動く
        if isinstance(e, NotOpen):                        # 移すと言った事も控えない＝次の更新で勝手に続きをしない
            shared_set(hj, want=None, shelf=was, notice=None, shown=None, first=None, seen=None)
            say(TEXT["まだ使えない"]); return 1
        say(TEXT["移せなかった"].format(why=e, left="紙はそのまま。" + TEXT["写しかけ"].rstrip("。") if begun else "何も変えていない") + ("" if isinstance(e, ByHand) else TEXT["次の更新で試す"] if not decided(hj)
                                                  else TEXT["付いたら撃つ"] if str(e) == Table.NO_RIGHT_SAY else TEXT["あとで撃つ"]))
        return 1


def turn_of(table):
    """取り込みの「回」の印。社の棚の updated_at は 始める・止める・切り替える・戻す でだけ替わる＝別の PC が間に始めると、必ず違う値になる"""
    return f"{table.shelf} {table.row['updated_at']}" if table.row.get("updated_at") else None


def continuing(hj, table):
    """棚が、この PC が始めて（見ていない文の確かめも終えて）途中で止まったままか"""
    return table.row["state"] not in (S_BACK, S_TABLE) and turn_of(table) is not None and load(shared_path(hj)).get("importing") == turn_of(table)


def own_copy(hj, table, k, row):
    """消しても何も失わない、この PC の写しかけの行か＝棚が 1 度も正本になっていない・この PC の取り込みのまま（別の PC が間に始めていない）・
    文がこの PC の置いた文と 1 字も違わない（元は紙）。どれか 1 つでも言い切れなければ False＝紙や保存と比べる"""
    return not table.row.get("switched_at") and continuing(hj, table) and sha(row["text"]) in load(seen_path(hj)).get("\t".join(k) + STEP, [])


def unseen(hj, live, mine=False):
    """会社の行のうち、紙と違う（か、この PC に紙が無い）物を分ける → ([まだ見ていない文の鍵], [控えが無いまま、これまでの保存に在ったので通す鍵])。
    まだ見ていない文を上書きしたり閉じたりすると、別の PC の直しが消える。見た文＝見た版の控え・この PC が置いた文・控えの文より後の保存に在る文
    （自分の保存を git で受け取った）。控えの文より前の保存にしか無い文は、別の PC がわざと戻した物かもしれない＝まだ見ていない。
    この PC で片付けた箱は、片付ける前の文が控えに在るので閉じてよい。
    mine＝この PC の取り込みの続き: 置こうとした行（途中の控えに在る鍵）は、社の側で文が違っていても自分の行"""
    papers, seen, lost, blind = read_papers(hj)[0], load(seen_path(hj)), [], []
    for k, r in sorted(live.items()):
        key, now = "\t".join(k), sha(r["text"])
        if papers.get(k) == r["text"] or not writable(*k) or mine and key + STEP in seen or now in (seen.get(key), *seen.get(key + STEP, [])):
            continue
        saves = saves_of(hj, rel_of(*k))
        if key in seen:
            if not later(hj, saves, seen[key], now):
                lost.append(k)
        else:
            (blind if any(x == now for _, x in saves) else lost).append(k)
    return lost, blind


def saves_of(hj, rel):
    """その紙を替えた保存の全部 → [(保存の id, 文の sha)]。合流は、どちらの側とも違う文になった時だけ数える"""
    raw = git(hj, "log", "--full-history", "-c", "--raw", "--no-abbrev", "--no-renames", "-z", "--format=%x01%H", "HEAD", "--", rel).stdout
    out, sums = [], {}
    for part in raw.split(b"\1")[1:]:
        commit, _, rest = part.partition(b"\0")
        m = re.search(rb"([0-9a-f]{40,64}) [A-Z]+\0", rest)
        if m and m[1].strip(b"0"):
            oid = m[1].decode()
            if oid not in sums:
                sums[oid] = hashlib.sha256(git(hj, "cat-file", "blob", oid).stdout).hexdigest()
            out.append((commit.strip().decode(), sums[oid]))
    return out


def later(hj, saves, base, now):
    """now の文が、base の文より後の保存に在ると言い切れるか＝base の保存のどれかが now の保存の前に在り、now の保存より後に base の保存が 1 つも無い。
    （2 台が同じ文をそれぞれ保存して合流すると、同じ文が 2 度出る。now より後に base が在れば、別の PC がわざと戻した物かもしれない）"""
    at, was = [c for c, x in saves if x == now], [c for c, x in saves if x == base]
    before = lambda a, b: git(hj, "merge-base", "--is-ancestor", a, b, check=False).returncode == 0
    return any(before(w, c) for w in was for c in at) and not any(before(c, w) for w in was for c in at)


def old_blobs(hj, rel):
    """その紙の、これまでの保存の中身の id（合流で隠れた側も）"""
    got = git(hj, "rev-list", "--objects", "--full-history", "HEAD", "--", rel).stdout.split(b"\n")
    return [x.split(b" ")[0].decode() for x in got if nfc(x.partition(b" ")[2].decode("utf-8", "surrogateescape")) == rel]


def stays_elsewhere(hj, stay_rows):
    """紙のまま の行のうち、別の PC がそうした物 → [(道か名, この PC に紙が在るか)]。会社の中に文が無いので比べられない＝この PC の紙は古いかもしれない。
    自分がした（か、その PC の保存を取り込んである）と言える証し: 今の紙が表へ書けない形・自分で残した印・これまでの保存に書けない形の版が在る"""
    files, seen, out = {Table.slug(*k): (k, fs) for k, fs in paper_files(hj).items()}, load(seen_path(hj)), []
    own = {Table.slug(*k[:-len(OWN)].split("\t")) for k in seen if k.endswith(OWN)}
    for slug in bases_of(r for r in stay_rows if "why" not in r):
        k, fs = files.get(slug, (None, None))
        if k is None:
            if slug not in own:                           # 自分で紙に残した後に片付けた物は、自分の物
                out.append((slug, False))
            continue
        if read_paper(hj, k, fs)[0] is None or "\t".join(k) + OWN in seen:
            continue
        rel = rel_of(*k)
        if all(judge(k, git(hj, "cat-file", "blob", o).stdout)[0] is not None for o in old_blobs(hj, rel)):
            out.append((rel, True))
    return out


def kept_key(files, row):
    """紙のまま の行 → (段, 名前)。files＝{表の名前: 鍵}（この PC の紙）。長すぎて縮めた名は、この PC に紙が無ければ元に戻せない＝表の名前のまま"""
    base = bases_of([row])[0]
    stage = PAPER if str(row["paper"]).startswith(DESK + "/") else BOX
    try:
        return files.get(base) or (stage, base if "%2A" in base else Table.name(stage, base))
    except Stop:
        return stage, base


def kept_here(top, k, row):
    """紙のまま の行の正本が、この PC の紙だと言えるか: この行を 紙のまま にしたのがこの PC か、その長い紙（表へ書けない形）をもう git で取り込んである。
    別の PC の古い紙は、表に在った文なので、必ず書ける形"""
    if load(seen_path(top)).get("\t".join(k) + OWN) in (True, [row["id"], row["version"]]):
        return True
    for rev in ("HEAD", "MERGE_HEAD"):
        got = git(top, "ls-tree", "-z", rev, "--", rel_of(*k), check=False).stdout.split()[:3]
        if len(got) == 3 and judge(k, git(top, "cat-file", "blob", got[2].decode()).stdout if got[1] == b"blob" else b"", got[0].startswith(b"100"))[0] is None:
            return True
    return False


def finish(hj, table, papers, kept, stay_rows):
    """stay_rows＝この PC が 紙のまま で置いた行"""
    seen_set(hj, papers.items())
    files = {Table.slug(*k): k for k in kept}
    own_set(hj, {files[b]: [r["id"], r["version"]] for r in stay_rows for b in bases_of([r]) if b in files})
    put_mark(hj, {"選び": MOVE, "棚": table.shelf, "持ち主": table.who, "切り替えた時": now_text(), "戻し方": "python3 scripts/honjin.py boxes-back <本陣>"},
             "箱と受付の正本を会社の表へ切り替えた")
    shared_set(hj, on=True, want=None, sent=None, notice=None, shown=None, first=None, importing=None)
    for k, why in sorted(kept.items()):
        say(f"  紙に残した: {rel_of(*k)}（{why}）")
    say(f"✅ 移す前と後の一致 {len(papers)} 件・違い 0 件・紙に残した {len(kept)} 件")
    if kept:
        say("ℹ️ 紙に残した分も今までどおり使える。直って移せる形になれば、次の保存で会社の表へ移る")
    names = "・".join(k[1] for k in sorted(kept))
    done = TEXT["移した"].format(n=len(papers), kept=f"   移せなかった記録が {len(kept)} 件あります。今までどおりパソコンの中で使えます: {names}\n" if kept else "")
    say(done)
    if not attended():
        shared_set(hj, moved=done)                        # 次に人と話している席で 1 回だけ出す
    return 0


def check(hj):
    """予行。口を撃たず、何も書かず、件数だけを出す"""
    papers, kept = read_papers(hj)
    why = "もう会社の表に在る" if switched(mark_of(hj)) else not_ready(hj)
    say(f"予行（何も書いていない・どこへも送っていない）: 移せる {len(papers)} 件・紙に残る {len(kept)} 件")
    for w in sorted(set(kept.values())):
        say(f"  {w}: {sum(v == w for v in kept.values())} 件")
    say(f"  今この本陣は移せない: {why}" if why else "  この本陣は移せる形になっている")
    return 0


def stay(hj):
    if switched(mark_of(hj)):
        raise Stop("もう会社の表へ移してある。紙へ戻すなら boxes-back")
    if not repo_top(hj):
        save(os.path.join(hj, *MARK.split("/")), {"選び": STAY})
    else:
        known = known_shelf(hj)
        put_mark(hj, {"選び": STAY, **({"棚": known} if known else {})}, "箱と受付は紙のまま使う")
        shared_set(hj, want=None, notice=None, shown=None, first=None, seen=None)
    say(TEXT["移さない"])
    if load(shared_path(hj)).get("importing"):
        say("   " + TEXT["写しかけ"] + TEXT["写しかけを消せる"])
    return 0


def my_shelves():
    """今の会社に在る自分の棚。会社の道具を今は使えない（席が無い・経営の権限が無い・道具が無い・届かない）なら None。棚を見るだけで、何も書かない"""
    try:
        return Table.mine()
    except Stop:
        return None


def decided(hj):
    """移してある・断った・別の仕組みで移した＝器の更新が、自分からは移さない本陣か"""
    return bool(mark_of(hj)) or os.path.lexists(os.path.join(hj, *OTHER_MARK.split("/")))


def after_refresh(hj, default=None):
    """器の更新の最後。移すかは会員の選び → 既定の順で決める。
    使えない人には、案内も「使えません」も出さない＝紙のまま。次の更新でまた見る"""
    default = default or BOXES_MOVE_DEFAULT
    if decided(hj):
        notice(hj)
        return 0                                          # 移してある・断った＝何も言わない（人が見ていない間に移した時の知らせだけは 1 回出す）
    if not repo_top(hj):
        return 0
    mine = load(shared_path(hj))
    if mine.get("want"):
        return move(hj)
    rows = my_shelves()
    if rows is None and not (default == AUTO and mine.get("seen")):      # 移してよいと答えた人だけは move へ進む＝移せなかった理由を言う
        shared_set(hj, notice=None, shown=None, first=None)      # 前に使えた時の案内も、告げた日付ごと下げる＝使えるようになったら数え直す
        return 0
    if default != AUTO:
        say(TEXT["選べると知らせる"]); return 0
    if not mine.get("seen") and not overdue(mine):        # 返事も無く、人の画面に出してから期限も過ぎていない間は、何回更新しても移さない
        shared_set(hj, notice=True, shown=None)
        if not notice(hj):
            say(TEXT["まだ見せていない"])
        return 0
    # 前のパソコンの続きかもしれない＝黙って 2 つ目の棚を作らない
    if not known_shelf(hj) and any(r["shelf"] != shelf_name(hj) for r in rows or []):
        say(TEXT["前の記録が在る"]); return 0
    return move(hj)


def attended():
    """人と話している席から撃たれたか。確かめられなければ False（移さない側に倒す）。
    Claude Code の印で見る: 画面なし（claude -p・便）は sdk-…／ATTENDED=0。別の席や時計が tmux で起こした席は、画面が在っても人が見ているとは限らない"""
    e = os.environ
    if e.get("CLAUDECODE") != "1" or e.get("CLAUDE_CODE_ENTRYPOINT") not in ("cli", "claude-vscode", "claude-desktop") or e.get("CLAUDE_CODE_SESSION_ATTENDED", "1") != "1":
        return False
    if not e.get("TMUX"):
        return True
    try:
        p = subprocess.run(["tmux", "display-message", "-p", *(["-t", e["TMUX_PANE"]] if e.get("TMUX_PANE") else []), "#S"], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    name = p.stdout.decode("utf-8", "replace").strip()
    return p.returncode == 0 and bool(name) and not name.startswith(("monster-", "sched-"))


def day_of(value):
    """控えの日付。無い・読めない・在り得ない昔や先なら None"""
    try:
        d = dt.date.fromisoformat(value)
        return d if BORN <= d and d.year < 2100 else None
    except (TypeError, ValueError):
        return None


def last_day(first):
    """返事の期限の日。案内の文の日付も、移してよいかの判定も、ここから出す"""
    return first + dt.timedelta(days=WAIT_DAYS)


def overdue(mine):
    """人の画面に案内を出してから、返事が無いまま期限の日を過ぎたか。日付が壊れている・時計が戻っている時は False（移さない側に倒す）"""
    first = day_of(mine.get("first"))
    return first is not None and dt.date.today() > last_day(first)


def notice(hj, out=None):
    """人と話している席にだけ、まだ伝えていない知らせを出す → 出したか。案内は 1 日 1 回・移した知らせは 1 回だけ"""
    mine, today, mark = load(shared_path(hj)), dt.date.today(), mark_of(hj)
    if not (mine.get("moved") if mark else mine.get("notice")) or not attended():
        return False
    out = out or sys.stdout
    if mark:
        if switched(mark):
            print(mine["moved"] + "\n" + TEXT["前に移した"], file=out, flush=True)
        shared_set(hj, moved=None)
        return switched(mark)
    if mine.get("shown") == today.isoformat() or today < BORN or overdue(mine):      # 時計が壊れている間は日付を告げられない・過ぎた日付は告げない
        return False
    first = day_of(mine.get("first")) or today            # 1 度決まった最初の日は、何回出しても動かさない
    last = last_day(first)
    print(TEXT["先に知らせる"].format(day=(f"{last.year}年" if last.year != today.year else "") + f"{last.month}月{last.day}日"), file=out, flush=True)
    shared_set(hj, shown=today.isoformat(), first=first.isoformat())
    return True


def told(hj):
    """人が「移してよい」と答えた記録。人と話している席からだけ付く"""
    if mark_of(hj):
        raise Stop("この本陣は、もう移してあるか、移さないと決めてある")
    if not load(shared_path(hj)).get("notice"):
        raise Stop("まだ案内を出していない（案内は器の更新のときに出る）")
    if not attended():
        raise Stop("人と話している席からだけ記録できる（画面なしの席・別の席や時計が起こした席では、人が見たかを確かめられない）。何も記録していない")
    shared_set(hj, seen=dt.date.today().isoformat(), notice=None, shown=None, first=None)
    say(TEXT["見た"])
    return 0


# ---------------------------------------------------------------- 表 → 紙
def live_table(hj, also=()):
    mark = mark_of(hj)
    if not switched(mark):
        raise Stop("この本陣の箱と受付は紙が正本（会社の表へ移していない）")
    table = Table(mark["棚"])
    state = table.state()
    if state is None and table.was_erased(mark.get("持ち主")):
        shared_set(hj, erased=mark_key(mark), on=None, sent=None)      # 紙にも印にも触らない。以後は mark_of が「紙のまま」と答える
        raise Gone(TEXT["別のPCで消した"])
    if state == S_BACK and S_BACK not in also:
        raise Stop("別の PC で紙へ戻してある。その PC の保存を取り込むか、この PC でも boxes-back で紙へ戻す")
    if state != S_TABLE and state not in also:
        raise Stop(f"会社の表の棚が使えない（今: {state or '見つからない＝今の会社が移したときの会社と違うか、別の PC で紙へ戻して会社の中の分を消した。後ろなら、最新の保存を取り込む'}）")
    return table


NG_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]|[. ]$')


def writable(stage, name):
    """この PC で紙の名前に使えるか（Windows は使えない字が多く、「:」は別の所へ書かれてしまう）"""
    return os.name != "nt" or not NG_NAME.search(name + (".md" if stage == PAPER else ""))


def receive(hj, shelf=None):
    """本陣も控えも失った人が、新しい本陣で自分の棚を受け取る。何かで落ちたら、書いた紙を片づけて元の空に戻す"""
    if switched(mark_of(hj)):
        raise Stop("この本陣の箱と受付は、もう会社の表に在る。最新を紙へ写すなら pull-boxes")
    why = not_ready(hj, need_name=False)
    if why:
        raise Stop(f"この本陣では受け取れない: {why}")
    shelves = Table.mine()
    if not shelves:
        raise Stop("今の会社に、受け取れる自分の記録が無い（会社へ移していない・会社の中の分を消した・別の会社に居る、のどれか）")
    backs = {r["shelf"] for r in shelves if r["state"] == S_BACK}
    if shelf is None and (len(shelves) > 1 or backs):     # 紙へ戻した分は前のパソコンの方が新しいかもしれない＝1 つでも、選んでもらう
        say(TEXT["選んでほしい"].format(n=len(shelves)))
        for r in shelves:
            say(f"  {r['shelf']}  移した日 {when(r.get('switched_at'))}・移した時の件数 {r.get('box_count', '不明')}"
                + (f"・パソコンに戻した日 {when(r.get('updated_at'))}" if r["shelf"] in backs else ""))
        if backs:
            say(TEXT["戻した後の記録が在る"])
        say("   席へ: 選んでもらったら python3 scripts/honjin.py boxes-receive <本陣> <棚の名>")
        return 1
    shelf = shelf or shelves[0]["shelf"]
    if shelf not in [r["shelf"] for r in shelves]:
        raise Stop(f"受け取れる自分の記録の中に、その名が無い: {shelf}")
    back = shelf in backs
    table = Table(shelf)
    if table.state() != (S_BACK if back else S_TABLE):
        raise Stop("受け取る間に、会社の表の棚が変わった")
    live, stay_rows = table.read_all()
    closed = table.read_closed() if back else []
    papers, kept = read_papers(hj)
    # 前の回の途中で切れた紙（表と同じ文）だけは続きとして受ける。それ以外が 1 件でも在れば混ぜない
    # 紙へ戻した分は、紙が正本のまま足すだけ＝ほかの紙が在ってもよい。同じ名で文の違う紙が在る時だけ止める
    tell(live, stay_rows)
    other = sorted([k for k, t in papers.items() if (k in live or not back) and (k not in live or live[k]["text"] != t)] + [k for k in kept if k in live or not back])
    if other:
        raise Stop(f"この本陣には、もう箱か受付が {len(other)} 件在る（例 {rel_of(*other[0])}）。混ぜないために止めた。"
                   + ("会社の中の分と名前が同じで、文が違う。その紙の名前を変えてから、もう一度受け取る" if back else "箱も受付も無い新しい本陣で受け取る"))
    skip = sorted(k for k in live if not writable(*k))
    wrote = []
    try:
        for k, r in sorted(live.items()):
            if k in papers or k in skip:
                continue
            path = os.path.join(hj, *rel_of(*k).split("/"))
            if os.path.lexists(path):
                raise Stop(f"この PC では同じ名前になる紙が 2 つ在る: {rel_of(*k)}")
            wrote.append(path)
            write_paper(hj, path, r["text"])
        got = {k: t for k, t in read_papers(hj)[0].items() if k in live or not back}
        if got != {k: r["text"] for k, r in live.items() if k not in skip}:
            raise Stop("書いた紙が会社の表と一致しない")
    except (Stop, OSError) as e:
        for path in wrote:                                # この回に自分が作った紙だけを片づける
            if os.path.isfile(path):
                os.unlink(path)
            box = os.path.dirname(path)
            if os.path.basename(path) == "status.md" and os.path.isdir(box) and not os.listdir(box):
                os.rmdir(box)
        raise Stop(f"受け取れなかった（この本陣は元のまま）: {e}")
    if back:
        seen_set(hj, [(k, r["text"]) for k, r in live.items() if k in got])
        shared_set(hj, on=None, shelf=shelf, want=None, seen=None, notice=None, shown=None, first=None, moved=None, sent=None, importing=None)
        put_mark(hj, {"選び": STAY, "棚": shelf, "持ち主": table.who, "戻した時": now_text()}, "会社の中に残っていた箱と受付を、紙へ書き出した")
    else:
        seen_set(hj, got.items())
        copied_set(hj, live, got)                         # すぐ後の保存の門が、いま写した本文を 1 件ずつ引き直さないように
        shared_set(hj, on=True, shelf=shelf, want=None, seen=None, notice=None, shown=None, first=None, moved=None, sent=None, importing=None)
        put_mark(hj, {"選び": MOVE, "棚": shelf, "持ち主": table.who, "受け取った時": now_text(), "戻し方": "python3 scripts/honjin.py boxes-back <本陣>"},
                 "箱と受付を会社の表から受け取った")
    if got and not commit(hj, [os.path.relpath(p, hj).replace(os.sep, "/") for k, fs in paper_files(hj).items() if k in got for p in fs], "会社の表から受け取った箱と受付"):
        say("⚠️ 受け取った紙は置いたが、まとめての保存はできなかった（保存の門が止めた紙が在る）。紙を直すときに 1 件ずつ保存する")
    for k in skip:
        say(f"  ⚠️ この PC では使えない字が名前に在るので、紙にしていない（会社の中には在る）: {rel_of(*k)}")
    stays = len(stay_rows) - len(odd_of(stay_rows))
    if stays:
        say(f"  ⚠️ {stays} 件は、前のパソコンの紙だけに在った記録なので受け取れない（会社の中には、在った印だけが残っている）")
    if back:
        say(TEXT["戻した物を受け取った"].format(n=len(got)))
        write_out(hj, closed)
        say(TEXT["残っている"])
        return 0
    say(TEXT["受け取った"].format(n=len(got)))
    return 0


def merge(base, mine, theirs):
    """→ (混ぜた文, ぶつかった数)"""
    with tempfile.TemporaryDirectory() as t:
        ps = []
        for n, s in (("m", mine), ("b", base), ("t", theirs)):
            ps.append(os.path.join(t, n))
            with open(ps[-1], "wb") as f:
                f.write(s.encode("utf-8"))
        p = subprocess.run(["git", "merge-file", "-p", "-L", "この PC の紙", "-L", "前の版", "-L", "会社の表", *ps], capture_output=True)
    if p.returncode < 0 or p.returncode > 127:
        raise Stop("紙と表を混ぜられない")
    return p.stdout.decode("utf-8"), p.returncode


def seen_text(hj, k, want):
    """最後に表と揃えた文そのもの（控えは指紋だけ＝保存の中から探す）。無ければ None"""
    rel = rel_of(*k); head = git_blob(hj, f"HEAD:{rel}")
    if want and head is not None and sha(head) == want:
        return head
    return next((t for _, t in saved_texts(hj, {o: x for o, x in saved_ids(hj).items() if x == rel}) if sha(t) == want), None) if want else None


def plan_pull(hj, live, paper=False):
    """表の行ごとに紙へ何を書くか → ([(鍵, 道, 書く文, 種類)], 表では開いていない紙, 触らなかった紙)。種類＝足す・替える・混ぜる・ぶつかる。
    paper＝紙が正本の本陣（紙へ戻した後・移し終える前）の時だけ、棚の状態。渡すのは、まだ見ていない行だけ（見た行は紙の方が新しい）。最後に揃えた文を土台に混ぜる"""
    files, seen, out, left = paper_files(hj), load(seen_path(hj)), [], set()
    for k, r in sorted(live.items()):
        rel = rel_of(*k)
        if not writable(*k):
            say(f"  ⚠️ この PC では使えない字が名前に在るので、紙にしない: {rel}"); continue
        head = git_blob(hj, f"HEAD:{rel}")
        path = files[k][0] if k in files else None
        if path is None and (os.path.lexists(os.path.join(hj, *rel.split("/"))) or rel.casefold() in (rel_of(*x[0]).casefold() for x in out)):
            say(f"  ⚠️ 触らない: {rel}（この PC では、別の紙と同じ名前になる）"); left.add(k); continue
        if path is None:
            if head is not None and sha(r["text"]) in (seen.get("\t".join(k)), *seen.get("\t".join(k) + STEP, [])):
                continue                                  # この PC で閉じかけ（まだ保存していない）
            out.append((k, os.path.join(hj, *rel.split("/")), r["text"], "足す")); continue
        mine, why = read_paper(hj, k, files[k])
        if why:                                           # この PC の紙が表へ書けない形に変わっている（まだ保存していない）＝触らない
            say(f"  ⚠️ 触らない: {rel}（{why}）"); left.add(k); continue
        if mine == r["text"]:
            continue
        if paper:
            put_by_me = seen.get("\t".join(k) + STEP) or [None]      # 置いたのに切り替えの返事だけ届いていない時は、控えより新しい
            head = seen_text(hj, k, put_by_me[-1] if paper == S_TABLE else seen.get("\t".join(k)) or put_by_me[-1])
        elif "\t".join(k) + SKIP in seen:                 # 会社の行を飛ばしている間に保存した紙＝保存の文は会社に在ったことが無い。最後に揃えた文を土台にする
            if seen.get("\t".join(k)) == sha(r["text"]):  # 会社の側は、あれから変わっていない
                out.append((k, path, mine, "混ぜる")); continue
            head = seen_text(hj, k, seen.get("\t".join(k)))
        if mine == head or seen.get("\t".join(k)) == sha(mine):
            out.append((k, path, r["text"], "替える"))
        else:
            res, n = merge(head or "", mine, r["text"])
            out.append((k, path, res, "ぶつかる" if n else "混ぜる"))
    return out, sorted(k for k in files if k not in live), left


def pull(hj):
    paper = not switched(mark_of(hj))
    if paper:                                             # 紙が正本でも、会社の中に まだ見ていない文が在れば取り込める（移し直す前）
        table = Table(known_shelf(hj)) if known_shelf(hj) else None
        state = table and table.state()
        if state in (None, S_TABLE) and not (state and load(shared_path(hj)).get("sent")):      # sent＝切り替えの返事だけ届いていない、この PC の取り込み
            live_table(hj)                                # いつもの断りを言う
    else:
        table = live_table(hj, also=(S_BACK,))
    live, stay_rows = table.read_new(hj)
    every = live
    if paper:
        paper = state
        fresh = set(unseen(hj, live, continuing(hj, table))[0])
        live = {k: r for k, r in live.items() if k in fresh}
    tell(live, stay_rows)
    todo, gone, left = plan_pull(hj, live, paper)
    old, keep = load(seen_path(hj)), keep_dir("写す前")
    for k, path, text, how in todo:
        if how == "替える" and old.get("\t".join(k)) != sha(read_paper(hj, k, [path])[0]):      # 会社へ書いた控えの無い文（保存の門を通らなかった直しかもしれない）
            keep_paper(keep, k, path)
            say(f"  ℹ️ 置き換える前の紙を残した: {os.path.join(keep, *rel_of(*k).split('/'))}")
        if how == "ぶつかる":                               # 印を解く時に会社の側の文を捨てても、後から見られるように
            theirs = os.path.join(keep, "会社の表の文", *rel_of(*k).split("/")); put(theirs, live[k]["text"].encode("utf-8"))
            say(f"  ℹ️ 会社の表の文を 1 枚残した: {theirs}")
        write_paper(hj, path, text)
        say(f"  {how}: {rel_of(*k)}")
    seen_set(hj, [(k, r["text"]) for k, r in live.items() if k in paper_files(hj) and k not in left])      # 触らなかった紙は、表の最新をまだ見ていない
    now = read_papers(hj)[0]
    copied_set(hj, every, now)
    skip_set(hj, {k: sha(now[k]) for k, r in live.items() if "\t".join(k) + SKIP in old and k in now and now[k] != r["text"]})      # 混ぜた紙が会社へ届くのは、次の保存
    if not paper:
        shared_set(hj, on=True, want=None)
        files = {Table.slug(*k): k for k in paper_files(hj)}
        for k, r in sorted(((kept_key(files, r), r) for r in stay_rows if "why" not in r), key=lambda x: x[0]):
            if not kept_here(hj, k, r):
                say(TEXT["別のPCの紙"].format(rel=rel_of(*k)))
    seen, stays = load(seen_path(hj)), bases_of(stay_rows)
    for k in [] if paper else gone:
        if "\t".join(k) in seen and Table.slug(*k) not in stays:
            say(f"  ℹ️ 表では閉じている（紙は触らない）: {rel_of(*k)}")
    bad = [k for k, _, _, how in todo if how == "ぶつかる"]
    if bad:
        say(f"⚠️ {len(bad)} 件は、この PC の直しと表の直しがぶつかった。紙の中の <<<<<<< から >>>>>>> までを 1 つに直してから保存する")
    else:
        say(f"✅ 会社の表の最新を紙へ写した（変わった紙 {len(todo)} 件・表の箱と受付 {len(live)} 件・紙のまま {len(stay_rows) - len(odd_of(stay_rows))} 件）")
    if left:
        say(f"⚠️ 触らなかった紙が {len(left)} 件在る: {'・'.join(rel_of(*k) for k in sorted(left))}。紙を直したら、保存する前に、もう一度取り込む（python3 scripts/honjin.py pull-boxes <本陣>）")
    if paper and load(shared_path(hj)).get("want"):       # 移すと頼まれて止まった時だけ。「パソコンに戻して」のままの人に、移す手を言わない
        say(TEXT["次は移す"])
    return 1 if bad else 0


def paper_names(r):
    """この行の紙の名になりうる語 [元の名, この PC で書き出す時の名]。名前を使える字に替えるのは、ここ 1 か所"""
    stage = stage_of(r)
    name = Table.called(stage, r["slug"])
    return [name, name if writable(stage, name) and not re.search(r"[/\\\0\r\n]", name) else re.sub(r'[<>:"/\\|?*\x00-\x1f]|[. ]$', "_", name)]


def closed_place(hj, stage, name, live=False):
    """終わった分を書き出す紙の道＝ふだん片付ける所。同じ名の物が在れば触らず、別の名で並べる。live＝会社の中ではまだ開いている物（終わった紙と見分けられる名にする）"""
    for i in range(2 if live else 1, 1000):
        to = name + ("" if i == 1 else "（会社の中の分）" if i == 2 else f"（会社の中の分 {i - 1}）")
        top = os.path.join(hj, ARCHIVE, *(("裁定", to + ".md") if stage == PAPER else ("案件", to)))
        if not os.path.lexists(top):
            return top if stage == PAPER else os.path.join(top, "status.md")
    raise Stop("同じ名前の片付けた紙が多すぎる")


def write_out(hj, rows):
    """会社の行のうち、同じ文がこの PC に無い物だけを、片付ける所へ紙に書き出す → 足した紙の道。もう 1 度撃っても、書いた紙が「在る」と数えられて増えない"""
    wrote = []
    for r in sorted(missing(hj, rows), key=lambda r: r["slug"]):
        try:
            text = Table.join(r)
            path = closed_place(hj, stage_of(r), paper_names(r)[1], r["open"])
            put(path, text.encode("utf-8"))
            with open(path, "rb") as f:                   # 読み戻して、丸ごと同じ時だけ足したと言う
                if f.read() != text.encode("utf-8"):
                    raise Stop("書いた紙が、会社の中の文と違う")
            wrote.append(os.path.relpath(path, hj).replace(os.sep, "/"))
        except (Stop, OSError, ValueError) as e:
            say(f"  ⚠️ 会社の中の文を書き出せない: {r['cols'].get('title') or r['slug']}（{e}）。会社の中には在る")
    if wrote:
        say(TEXT["書き出した"].format(n=len(wrote)))
        if not commit(hj, wrote, "会社の中に在って、このパソコンに無かった箱と受付の文を書き出した"):
            say("⚠️ 書き出した紙は置いたが、保存はできなかった（保存の門が止めた紙が在る）。次の保存に含める")
    return wrote


def after_back(hj, table, info, live, stay_rows, closed):
    """紙へ戻した後: このパソコンに無い終わった分を書き出し、会社の中の分を消すかを聞く"""
    wrote = write_out(hj, closed)
    if attended():
        ask_erase(hj, table, info, live, stay_rows, closed, wrote=wrote)
    else:
        say(TEXT["残っている"])
    return 0


def back_again(hj, mark):
    """もう紙へ戻してある本陣。開いている紙には触らず、終わった分の書き出しと聞く所だけをやる"""
    shared_set(hj, want=None)                             # 移し直しが止まった後に、やはり戻したままにすると頼まれた
    if erased(hj, load(os.path.join(hj, *MARK.split("/")))):
        raise Stop("この本陣の箱と受付は紙が正本で、会社の中の分は、もう消してある")
    table = Table(mark["棚"])
    info = table.info()
    if not info or info["state"] != S_BACK:
        raise Stop("この本陣の箱と受付は紙が正本（会社の中に、ここから戻した記録が見えない。今の会社が移したときの会社と違うか、もう消してあるか、別の PC が使っている）")
    live, stay_rows = table.read_all()
    closed = table.read_closed()
    say(TEXT["もう戻してある"])
    tell(live, stay_rows)
    return after_back(hj, table, info, live, stay_rows, closed)


def back(hj):
    mark = mark_of(hj)
    if mark and not switched(mark) and mark.get("棚"):
        return back_again(hj, mark)
    # 紙へ戻した の棚も受ける: 前の回が返事を受け取れずに切れた・別の PC が先に戻した
    table = live_table(hj, also=(S_BACK,))
    live, stays = table.read_all()
    tell(live, stays)
    todo, _, left = plan_pull(hj, live)
    hurt = sorted(left & paper_files(hj).keys())          # 残りは、別の紙と名前が重なって出せない物＝その 1 件だけ飛ばす
    if hurt:                                              # 会社の中の文を紙に出せないまま「戻した」と言わない
        raise Stop(f"会社へ移せない形の紙が {len(hurt)} 件在るので、戻していない（何も変えていない）: {'・'.join(rel_of(*k) for k in hurt)}。紙を直し、pull-boxes で会社の最新と揃えて保存してから、もう一度撃つ")
    bad = [rel_of(*k) for k, _, _, how in todo if how == "ぶつかる"]
    if bad:
        raise Stop(f"この PC の直しと表の直しがぶつかる紙が {len(bad)} 件在る（例 {bad[0]}）。先に pull-boxes で揃えてから撃つ。何も変えていない")
    keep = keep_dir("紙へ戻す前")
    for k, path, text, how in todo:
        if how != "足す":
            keep_paper(keep, k, path)
        write_paper(hj, path, text)
    want = {k: r["text"] for k, r in live.items()}
    want.update({k: text for k, _, text, how in todo if how == "混ぜる"})
    now, again, closed = read_papers(hj)[0], table.light(), table.read_closed()
    if again is None:
        got, rest = table.read_all(); again = {r["slug"]: r for r in [*got.values(), *rest]}
    if any(now.get(k) != t for k, t in want.items() if k in now) or {n: stamp(r) for n, r in again.items()} != {r["slug"]: stamp(r) for r in [*live.values(), *stays]}:
        raise Stop("書き戻す間に紙か表が変わった。もう一度撃つ（正本はまだ会社の表）")
    seen_set(hj, [(k, r["text"]) for k, r in live.items() if writable(*k) and k not in left])      # 比べ終えた＝紙に出したか混ぜた。移し直す時に、まだ見ていない文と見分ける
    if table.row["state"] != S_BACK:
        table.back()
    done = [os.path.relpath(p, hj).replace(os.sep, "/") for _, p, _, how in todo if how in ("足す", "替える")]
    n = len(paper_files(hj))
    shared_set(hj, on=None, want=None, seen=None, notice=None, shown=None, first=None, moved=None, sent=None, importing=None)
    put_mark(hj, {"選び": STAY, "棚": table.shelf, "持ち主": table.who, "戻した時": now_text()}, "箱と受付の正本を紙へ戻した", done)
    say(TEXT["戻した"].format(n=n))
    names = [rel_of(*k) for k in sorted(live) if not writable(*k) or k in left]
    if names:
        say(f"  ⚠️ {len(names)} 件は、このパソコンに出せていない: {'・'.join(names)}（会社の中には在る。このパソコンでは使えない字が名前に在るか、別の紙と同じ名前になるため。その名前を変えるのは、使えるパソコンで）")
    other = stays_elsewhere(hj, stays)
    if other:
        say(f"  ⚠️ {len(other)} 件は、別のパソコンの紙だけに在る記録なので、ここへは戻せない（会社の中には、在った印だけが残っている。同じ名の紙がこのパソコンに在れば、古いかもしれない）: {'・'.join(n for n, _ in other)}")
    return after_back(hj, table, table.row, live, stays, closed)


# ---------------------------------------------------------------- 紙へ戻した後に、会社の中の分を消す
def saved_ids(hj):
    """これまでの保存に在る中身の id → 道（同じ中身が 2 か所に在れば、どちらか 1 つ）"""
    out = {}
    for line in git(hj, "rev-list", "--objects", "HEAD").stdout.split(b"\n"):
        oid, _, rel = line.partition(b" ")
        out[oid] = nfc(rel.decode("utf-8", "surrogateescape"))
    return out


def saved_texts(hj, ids):
    """箱・受付・片付けた物の置き場に在った紙の (道, 文) の全部（1 回で読む）"""
    want = [(oid, rel) for oid, rel in ids.items() if rel.endswith(".md") and rel.startswith((DESK + "/", BOXES + "/", ARCHIVE + "/"))]
    raw, at = git(hj, "cat-file", "--batch", inp=b"".join(o + b"\n" for o, _ in want)).stdout if want else b"", 0
    for _, rel in want:
        end = raw.index(b"\n", at); head = raw[at:end].split()
        if head[-1] == b"missing":                        # 浅い・一部だけの写し＝この PC には無い
            at = end + 1; continue
        size = int(head[-1])
        try:
            yield rel, raw[end + 1:end + 1 + size].decode("utf-8")
        except UnicodeDecodeError:
            pass                                          # 文でない物は会社へ上がらない
        at = end + 1 + size + 1


def pc_texts(hj):
    """この PC に在る紙の (道, 文) の全部: 今の紙・片付けた紙・これまでの保存"""
    yield from ((rel_of(*k), text) for k, text in read_papers(hj)[0].items())
    for d, _, fs in os.walk(os.path.join(hj, ARCHIVE)):
        for f in fs:
            if not f.endswith(".md"):
                continue
            try:
                with open(os.path.join(d, f), "rb") as h:
                    text = h.read().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            yield os.path.join(d, f), text
            if "\r\n" in text:
                yield os.path.join(d, f), text.replace("\r\n", "\n")      # 改行を替える設定の PC（Windows）
    yield from saved_texts(hj, saved_ids(hj))


def bare(stage, text):
    """紙の文から、閉じる手が会社の側で替える値（手番・state）だけを抜いた形"""
    if stage == PAPER:
        body, more, now = Table.add_out(text)
        more.pop("teban", None)
        return Table.add_on(parts.split_ticket(body)[1], more, now)
    text, more, req = Table.add_out(text, Table.ADD_REQ)
    col, now = parts.split_status(text, "honjin", Table.IN_TEXT)
    keep = col["state"] if col["state"] not in ("起案", "実行中", "完了", "吸収済") else None      # 本陣だけの語は文として残す
    text = parts.join_status({"title": col["title"], "state": keep, "reply_place": col["reply_place"], "next": col["next"]}, now, Table.IN_TEXT)
    return Table.add_on(text, more, req, Table.ADD_REQ)


def stage_of(r):
    """紙の段。受付は、会社の側で受領しても・閉じる手で席を付けても、表では箱の姿になるが、紙は受付のまま（箱の名からは「受付-」で始まる slug を作らない）"""
    return PAPER if r["stage"] == PAPER or r["slug"].startswith("受付-") else BOX


def missing(hj, rows):
    """会社の行のうち、同じ文の丸ごとが、この PC の紙にも保存にも無い物。比べるのはここ 1 か所。
    終わった行だけは 手番 と state を除いて比べる: 閉じる手が会社の側で空と 完了 に替えている（本文は、閉じる前に終わりの文を書いてある＝close_row）"""
    want, lost = {}, []
    for r in rows:
        if r["stage"] == KEPT:                            # 「紙のまま」の行は中身を持たない
            continue
        try:
            text, stage = Table.join(r), stage_of(r)
            want.setdefault((stage, text if r["open"] or parts._teban(r["cols"]) else bare(stage, text)), []).append(r)
        except (ValueError, Stop):
            lost.append(r)
    for rel, text in pc_texts(hj) if want else ():
        for stage in (PAPER, BOX):
            try:
                keys = {(stage, text), (stage, bare(stage, text))}
            except ValueError:
                keys = {(stage, text)}
            for key in keys & want.keys():
                left = [r for r in want[key] if Table.ADD_TOP in text and not any(n in nfc(rel) for n in paper_names(r))]      # 書き足しの在る文は、同じ名の紙に在る時だけ
                if left:
                    want[key] = left
                else:
                    del want[key]
        if not want:
            break
    return lost + [r for rows in want.values() for r in rows]


ENDED = "会社の中では終わっている（このパソコンでは開いたまま）"


ODD = "紙と行き来できないので、飛ばしている"


NAME = "このパソコンでは使えない字が名前に在るので、紙に出せていない"


def not_here(hj, live, stay_rows, closed):
    """消すと無くなる文。会社の中の行と同じ文が、今の紙にも、これまでの保存のどこにも無い物 → ([開いている分の (道, 訳)], [終わった分の (名前, 訳)])
    （戻した後に紙を直していても、戻した時の文は保存の中に在る）"""
    papers, files, out = read_papers(hj)[0], paper_files(hj), []
    lost = missing(hj, [*(r for k, r in live.items() if writable(*k) and papers.get(k) != r["text"]), *closed])      # 保存の全部を読むのは 1 回だけ
    for k, row in sorted(live.items()):
        if papers.get(k) == row["text"]:
            continue
        if not writable(*k):                              # 文が保存の中に在っても、紙には 1 度も出せていない
            out.append((rel_of(*k), NAME)); continue
        if any(r is row for r in lost):
            out.append((rel_of(*k), "会社の中の文が、このパソコンに無い"))
    stays = set(bases_of(stay_rows))
    for key in load(seen_path(hj)):                       # 別の PC で終えた箱: この PC では開いたまま＝終わりの文は、その PC にだけ在る
        k = tuple(key.split("\t"))
        if len(k) == 2 and k in files and k not in live and Table.slug(*k) not in stays:
            out.append((rel_of(*k), ENDED))
    out += [(r["slug"], ODD) for r in odd_of(stay_rows)]
    return out, sorted((f"終わった分: {r['cols'].get('title') or r['slug']}", "会社の中の文が、このパソコンに無い") for r in closed if any(r is x for x in lost))


def word_of(table, info, live, stay_rows, closed):
    """確かめの語。中身（終わった分も）と見せている相手から決まる＝聞いた後に変われば合わない"""
    done = sorted(f"{r['slug']}\t{r['version']}\t{r['state']}\t{r['stage']}\t{sha(json.dumps([r['content'], r['cols']], ensure_ascii=False, sort_keys=True))}" for r in closed)
    return sha("\n".join([table.shelf, digest_of(live, stay_rows), *done, "", *sorted(map(str, info.get("viewers") or []))]))[:8]


def ask_erase(hj, table, info, live, stay_rows, closed, own=(), wrote=()):
    """消すかを聞く文を出す → 確かめの語。このパソコンに無い文は、先に紙へ書き出す。それでも違いが在れば、聞かずに見せて None"""
    wrote = [*wrote, *write_out(hj, [*(r for k, r in live.items() if writable(*k) and rel_of(*k) not in own), *closed])]
    here, done = not_here(hj, live, stay_rows, closed)
    here = [x for x in here if x[0] not in own]
    n, m = len(live) + len(stay_rows), len(closed)
    if here or done:
        say(TEXT["消せない"].format(n=len(here) + len(done)))
        for rel, why in here + done:
            say(f"  {rel}（{why}）")
        say(f"   会社の中: 開いている分 {n} 件・終わった分 {m} 件。このパソコンに同じ文が無いか、進み方が違う物: 開いている分 {len(here)} 件・終わった分 {len(done)} 件")
        ended = [x for x in here if x[1] == ENDED]
        if ended:                                         # ここで移し直すと、終えた箱が開いた形でもう 1 つ増える
            say("   席へ: 会社の中では終わっている分は、終えたパソコンの保存をこのパソコンに取り込むか、このパソコンの紙を 09アーカイブ へ片付けて（同じ名前が在れば別の名前で）保存してから、もう一度 boxes-back（会社へ移し直さない）")
        if any(x[1] == NAME for x in here):
            say("   席へ: 使えない字が名前に在る分は、その名前を使えるパソコンで取り込んで、名前を変えてから")
        if len(ended) + sum(x[1] in (NAME, ODD) for x in here) < len(here) + len(done):
            say("   席へ: このパソコンに書き出せなかった文が在る。上の ⚠️ の訳（空きが無い・書けない置き場 など）を直して、もう一度 boxes-erase")
        return None
    viewers, word = info.get("viewers") or [], word_of(table, info, live, stay_rows, closed)
    say(TEXT["消すか聞く"].format(n=n, m=m, word=word, added=TEXT["足した紙"].format(k=len(wrote), names="・".join(wrote)) if wrote else "", who=TEXT["見せている相手"].format(n=n + m, k=len(viewers), names=table.names(viewers)) if viewers else ""))
    return word


def erase(hj, word=None):
    mark = mark_of(hj)
    if switched(mark):
        live_table(hj, also=(S_BACK,))                    # 別の PC で消されていれば、ここで紙の形に戻る
        raise Stop("箱と受付の正本はまだ会社の表に在る。先に boxes-back で紙へ戻す。何も消していない")
    shelf = (mark or {}).get("棚")
    if not shelf and load(shared_path(hj)).get("importing"):
        raise Stop("移す途中で止まった分が、会社の中に残っていることがある。移すのをやめるなら boxes-stay、その後でもう一度 boxes-erase。何も消していない")
    if not shelf:
        raise Stop("この本陣から会社へ移した記録は無い")
    disk = load(os.path.join(hj, *MARK.split("/")))
    if erased(hj, disk):
        say("✅ 会社の中の分は、もう消してある"); return 0
    if not attended():
        raise Stop("人と話している席からだけ消せる（画面なしの席・別の席や時計が起こした席では、人の答えを確かめられない）。何も消していない")
    table = Table(shelf)
    info = table.info()
    if info is None:
        raise Stop("会社の中に見つからない（もう消してあるか、今の会社が移したときの会社と違う。どちらかは、ここからは見分けられない）")
    if info["state"] == S_TABLE:
        raise Stop("別の PC が、この記録を会社の表で使っている。先にその PC の保存を取り込んで boxes-back。何も消していない")
    live, stay_rows = table.read_all()
    closed = table.read_closed()
    n = len(live) + len(stay_rows)
    if not n and not closed:
        raise Stop("会社の中の記録が 1 件も見えない。消えたことを後で確かめられないので、何も消していない")
    tell(live, stay_rows)
    own = {rel_of(*k) for k, r in live.items() if own_copy(hj, table, k, r)}
    here, done = not_here(hj, live, stay_rows, closed)
    bad = [x for x in here if x[0] not in own], done
    if word is None:
        return 0 if ask_erase(hj, table, info, live, stay_rows, closed, own) else 1
    if any(bad) or word != word_of(table, info, live, stay_rows, closed):
        say("ℹ️ 聞いた時から、会社の中の記録か見せている相手が変わったか、語が違う。何も消していない。もう一度確かめる")
        ask_erase(hj, table, info, live, stay_rows, closed, own)
        return 1
    failed = None
    try:
        if info["state"] != S_BACK:                       # 移す途中で止まったままの写しかけ。社が消させるのは 紙へ戻した の棚だけ
            table.back()
        table.erase(n)
    except Stop as e:                                     # 消えたのに返事だけ届かないことが在る＝読み戻しで決める
        failed = e
    try:
        gone = table.info() is None and table.unseen()
    except Stop as e:
        raise Stop(f"会社の中の分が消えたかを確かめられない（{failed or e}）。消えたとはまだ言えない。時間を置いて、もう一度 boxes-erase")
    if not gone:
        raise Stop(f"会社の中の分は消えていない（{failed or '消した返事は来たが、まだ読める'}）")
    shared_set(hj, erased=mark_key(disk), sent=None, importing=None)      # 印の紙は直さない＝消しても、紙も保存も 1 字も変わらない
    say(TEXT["消した"])
    return 0


# ---------------------------------------------------------------- 保存の門
def staged(top):
    """この保存が変える箱と受付 → ({鍵: (新しい本文, None) か (None, 紙に残す理由) か None＝消える・外へ動く}, 変わる道の全部)"""
    raw = git(top, "diff", "--cached", "--name-only", "--no-renames", "-z").stdout.decode("utf-8", "surrogateescape").split("\0")
    keys = {k for k in map(key_of, filter(None, raw)) if k}
    if not keys:
        return {}, raw
    now = {}
    for x in filter(None, git(top, "ls-files", "-s", "-z", "--", DESK, BOXES).stdout.decode("utf-8", "surrogateescape").split("\0")):
        meta, _, rel = x.partition("\t")
        k = key_of(rel)
        if k in keys:
            now.setdefault(k, []).append(meta.split()[:2])
    out = {}
    for k in keys:
        e = now.get(k)
        regular = bool(e) and e[0][0].startswith("100")
        out[k] = judge(k, git(top, "cat-file", "blob", e[0][1]).stdout if regular else b"", regular, len(e) > 1) if e else None
    return out, [r for r in raw if r]


def bases(top, k):
    """この作業木が土台にしてよい本文の sha（今の版・取り込み中の相手の版・最後に表と揃えた版・この PC の書きかけの途中の版）"""
    seen = load(seen_path(top))
    out = {seen.get("\t".join(k)), *seen.get("\t".join(k) + STEP, [])}
    for rev in ("HEAD", "MERGE_HEAD"):
        t = git_blob(top, f"{rev}:{rel_of(*k)}")
        if t is not None:
            out.add(sha(t))
    return out


def torn(k, row, text):
    """節の形が崩れて本文と数えられ（始めの印の字が本文の側に残る）、そのせいで会社の欄が空になる保存か。節を丸ごと消した紙・節の中の 1 行を消した紙は違う"""
    new, box, sign = Table.split(*k, text), k[0] == BOX, Table.ADD_TOP.strip()
    if not text.count(sign) == new["content"]["now_text" if box else "requirements"].count(sign) >= max(1, row["text"].count(sign)):
        return False
    held = lambda r: [r["content"]["requirements"]] if box else [r["content"]["now_text"], r["cols"].get("next"), r["cols"].get("reply_place"), not parts._HEAD.match(text) and r["cols"].get("teban_who")]
    return any(was and not now for was, now in zip(held(row), held(new)))


def unchanged(top, table, want):
    """この保存の紙のうち、会社の行がもう同じ文だと言い切れる物（写したばかりの紙の保存）。1 件ずつ本文を引く代わりに、軽い一覧を 1 回だけ引く＝2 件までは引いた方が早い"""
    had = copied(top)
    maybe = {k: had["\t".join(k)] for k, v in want.items() if v and v[0] is not None and had.get("\t".join(k), [None])[-1] == sha(v[0])}
    light = table.light() if len(maybe) > 2 else None
    if light is None:
        return set()
    now = {}
    for r in light.values():
        if r["key"]:
            now.setdefault(r["key"], []).append(stamp(r))
    return {k for k, h in maybe.items() if now.get(k) == [h[:-1]]}


def gate(top):
    mark = mark_of(top)
    if not switched(mark):
        if not mark and load(shared_path(top)).get("on"):
            raise Stop(f"この本陣の箱と受付は会社の表が正本だが、ここに印の紙 {MARK} が無い。最新の保存を取り込んでから保存する")
        try:
            notice(top, sys.stderr)                       # 案内を出せなくても保存は止めない
        except (Stop, OSError):
            pass
        return 0
    if not load(shared_path(top)).get("on"):
        shared_set(top, on=True, want=None)               # 別の PC が移し終えた＝「移す」と頼まれた分は済んだ
    try:
        notice(top, sys.stderr)                           # 人が見ていない間に移した時の知らせ
    except (Stop, OSError):
        pass
    want, all_paths = staged(top)
    if not want:
        return 0
    for k, v in want.items():
        if v and v[0] is not None and CONFLICT_RX.search(v[0]):
            raise Stop(f"ぶつかった所（<<<<<<< と >>>>>>>）が残っている: {rel_of(*k)}")
    table = live_table(top)
    # 先に全部を確かめ、1 件でも表が先に進んでいれば 1 件も書かない
    todo, ahead, reopened, away, held, broken = [], [], [], [], load(seen_path(top)), []
    same = unchanged(top, table, want)
    seen_set(top, [(k, want[k][0]) for k in same])
    for k, v in want.items():
        if k in same:
            continue
        row = table.find(*k)
        if row and "why" in row:                          # この 1 件だけ、会社へは書かない（保存は止めない）
            skip_set(top, {k: True})
            print(TEXT["飛ばした"].format(name=row["slug"], why=row["why"]) + "\n" + TEXT["飛ばした物の抜け方"], file=sys.stderr); continue
        if row and row["stage"] == KEPT:                  # 正本は紙＝比べる中身は表に無い
            here = kept_here(top, k, row)
            if v is None or v[0] is not None:
                (todo if here else away).append((k, row, v))
            elif not here:                                # この紙も表へ書けない形＝表は変わらない
                print(TEXT["別のPCの紙"].format(rel=rel_of(*k)), file=sys.stderr)
            continue
        known = row and sha(row["text"]) in bases(top, k)
        if row is None:
            if v is not None:
                todo.append((k, None, v))
                if "\t".join(k) in held or git_blob(top, f"HEAD:{rel_of(*k)}") is not None:      # この PC では開いていたのに、表では開いていない
                    reopened.append(k)
        elif v is None or row["text"] != v[0]:
            (todo if known else ahead).append((k, row, v))
            if known and v and v[0] is not None and torn(k, row, v[0]):
                broken.append(rel_of(*k))
        else:
            seen_set(top, [(k, v[0])])
    if away:
        raise Stop(TEXT["別のPCの紙で止めた"].format(rels="・".join(sorted(rel_of(*k) for k, _, _ in away))))
    if ahead:
        raise Conflict("会社の表の方が新しい: " + "・".join(rel_of(*k) for k, _, _ in ahead)
                       + "。先に `python3 scripts/honjin.py pull-boxes <本陣>` で最新を紙へ写し、直しを確かめてから保存する")
    if broken:
        raise Stop(TEXT["節が崩れた"].format(names="・".join(broken)))
    for k, (row, text) in late(top, table, want).items():
        todo.append((k, row, (text, None))); print(TEXT["遅れて届けた"].format(rel=rel_of(*k)), file=sys.stderr)
    last = {k: last_paper(top, k, all_paths) for k, _, v in todo if v is None}
    done = 0
    for k, row, v in todo:
        try:
            if v is None:
                close_row(top, table, k, row, *last[k])
                text = own = None
            else:
                text, own = put_row(table, k, row, *v, step=lambda t, k=k: step_set(top, k, t))
        except Stop as e:
            raise Stop(f"{rel_of(*k)}: {e}（この保存の {len(todo)} 件のうち、表に書けたのは {done} 件。もう一度保存すると続きから書く）")
        seen_set(top, [(k, text)])
        if own:
            own_set(top, {k: own})
        done += 1
        if k in reopened:
            print(TEXT["開き直した"].format(rel=rel_of(*k)), file=sys.stderr)
    return 0


def last_paper(top, k, all_paths):
    """片付けた紙の中身（この保存に載っている物）→ (箱か受付の本文, 箱の墓標の文)。無ければ None。違う文の紙が 2 つ以上在れば、閉じずに止まる。
    名前が同じ物だけを見る（似た名前の別の箱・箱の中の別の紙を拾わない）"""
    paper, note = {}, None
    for rel in all_paths:
        p = nfc(rel).split("/")
        if p[0] != ARCHIVE or len(p) < 2:
            continue
        mine = p[-1] == k[1] + ".md" and (p[1] == "案件") == (k[0] == BOX)          # 受付の紙か、箱の墓標
        if mine or k[0] == BOX and p[-1] == "status.md" and p[-2] == k[1]:
            got = git(top, "cat-file", "blob", f":{rel}", check=False)              # この保存で消える道は、中身が無い
            if got.returncode == 0 and mine and k[0] == BOX:
                note = got.stdout
            elif got.returncode == 0:
                paper.setdefault(got.stdout, rel)
    if len(paper) > 1:
        raise Stop(f"{rel_of(*k)} の片付けた先に、文の違う紙が {len(paper)} つ在る（{'・'.join(sorted(paper.values()))}）。終わりの紙 1 つだけを残して、もう一度保存する")
    return next(iter(paper), None), note


def close_row(top, table, k, row, raw, note):
    """表の 1 行を閉じる。閉じる紙の文が会社の行と違えば、先に本文を書く（書けなければ閉じない）＝会社の中の終わった分は、いつも終わりの文"""
    step = lambda t: step_set(top, k, t)
    if raw is not None and row["stage"] != KEPT:
        text, why = judge(k, raw)
        if text is not None:
            r = Table.split(*k, text)                   # 手番 は閉じる時に空になる＝先に空で書く
            r["cols"] = {**r["cols"], "teban_who": None, "teban_what": None, "teban_kenshou": None}
            text = Table.join({"state": r["cols"].get("state") or "起案", **r})
        if text is None or bare(k[0], text) != bare(k[0], row["text"]):
            if text is not None:
                step(text)
            put_row(table, k, row, text, why, step)
            row = table.find(*k)
            if not row or row["stage"] != KEPT and bare(k[0], row.get("text", "")) != bare(k[0], text or ""):
                raise Conflict("書いた後に、会社の表が変わった")
    table.close(row, (raw or note or b"").decode("utf-8", "replace"), step)


def put_row(table, k, row, text, why, step=None):
    """表へ 1 件書く → (表に書けた本文, None) か、紙に残したなら (None, 紙のまま にした行の [id, 版])"""
    if text is not None:
        try:
            table.write(*k, row, text, step) if row else table.open(*k, text, step=step)
            return text, None
        except Stop as e:
            if e.reason != R_READ:
                raise
            why = K_RULE
    # この紙は表へ書けない形＝この 1 件だけ正本を紙に戻す
    if row is None:
        row = table.open(*k, None)
    elif row["stage"] != KEPT:
        row = table.write(*k, row, None)
    print(f"ℹ️ 会社の表へは書かず、紙に残した: {rel_of(*k)}（{why}）", file=sys.stderr)
    return None, [row["id"], row["version"]]


def run_gate(top):
    try:
        return gate(top)
    except Gone as e:                                     # 紙の形に戻った＝この保存は今までどおり紙だけに残る
        print(e, file=sys.stderr); return 0
    except Exception as e:                                # noqa: BLE001 — 何で落ちても、書けたことにしない
        why = str(e) if isinstance(e, Stop) else f"{type(e).__name__}: {str(e)[:200]}"
        print(f"⛔ 会社の表に書けていない。保存を止めた（紙の直しは手元に残っている）\n   {why}", file=sys.stderr)
        return 1


COMMANDS = {"boxes-check": check, "boxes-move": move, "boxes-stay": stay, "boxes-told": told, "pull-boxes": pull, "boxes-receive": receive, "boxes-back": back, "boxes-erase": erase, "after-refresh": after_refresh}


def main(a):
    for s in (sys.stdout, sys.stderr):                    # Windows の既定の符号では日本語と絵文字が出せない
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    if a[:1] == ["gate"] and len(a) == 2:
        return run_gate(os.path.realpath(a[1]))
    if a[:1] in (["boxes-receive"], ["boxes-erase"]) and len(a) == 3 or len(a) == 2 and a[0] in COMMANDS:
        pass
    else:
        print(__doc__, file=sys.stderr); return 2
    try:
        return COMMANDS[a[0]](os.path.realpath(a[1]), *a[2:])
    except Gone as e:
        say(e); return 0
    except Stop as e:
        print(f"⛔ {e}", file=sys.stderr); return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
