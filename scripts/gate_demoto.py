#!/usr/bin/env python3
"""gate_demoto.py — 出どころの門（主君へ出す紙の「事実と数の 1 文」に、どこで確かめたかの括弧が在るかを数える）。

出所: 主君 2026-11-16 答えの紙 rs「A 答えの紙を出す前の門を足す（事実と数の 1 文ごとに、どこで確かめたかの括弧が
無ければ出さない・機械で数える）」（帳簿 55772）。受付の紙 09アーカイブ/裁定/2026-11-15-棚-孔明の説明の聞き返し19行の形.md。
聞き返し 19 行（型 棚-説明の解像度）のうち 7 行が「現物を撃たずに額面で言い切った」形（帳簿 12597・14072・18423・
18463・39400・42940・49072）。本文の決まり（丞相孔明「聞く前の 5 手」）は在るのに破られた＝文を足しても止まらない。
設計の 1 枚: 08プロジェクト/2026-11-17-棚-11月16日の朝廷の答えを当てる/一次資料/D-設計-出どころの門.md（箱が閉じたら
この docstring が正本）。

使い方（本陣のルートか席の作業木で）:
  python3 scripts/gate_demoto.py <紙>...         数えて ❌ を並べる。0 件なら rc 0・1 件でも rc 1
  python3 scripts/gate_demoto.py --selftest     負制御（括弧の無い文を必ず落とし・在る文を必ず通す／6 つの門の負の検体を必ず落とす）rc 0/1
  python3 scripts/gate_demoto.py --only mon6 <紙>   出す前の門 6 つだけ（--only demoto で出どころの門だけ・--only kakutei で確定の合図の門だけ）。
                                                   既定は 3 つ全部を撃つ
  出す前の門 6 つ（M1〜M6・主君 2026-12-01 帳簿 79502）の中身はこのファイルの「出す前の門 6 つ」の節が正本
  確定の合図の門（K1）: 紙は送るボタンを書かない（確定して送るは器が紙の一番下に出し、器が answers/done を書く）。
    選択肢（radio／checkbox）を持つ答えの紙.html が自前の押す物（<button>・role=button・押す形の <input>・JS で作る button）を
    持てば ⚠️（器のボタンが出なくなる）。⚠️ は rc を変えない（ボタンの無い紙を ❌ にしない）。
    中身はこのファイルの「確定の合図の門」の節が正本
  <紙> に撃てる物:
    08プロジェクト/<日付>-朝廷の答えの紙/一次資料/答えの紙.html   件ごとの what・rec・facts を数える
    00朝廷/<件>.md・08プロジェクト/<箱>/status.md               手番 が 主君 の紙だけ、本文 `## 決裁待ちの材料` を数える
    フォルダ（00朝廷・08プロジェクト）                           上の 2 つを配下から拾う（答えの紙.html と 手番 主君 の md）
  html の件の形は 2 つを読む: JS の `{ id:"…", … }`／JSON の `const D = {"Q":[{"id":"…", …}]}`（末尾のカンマも可）。
  ⛔ 件の印（id:"…"・opts:[…]・ラジオ）が在るのにどちらでも 1 件も読めない html は「読めない紙」＝不合格（rc 1）。
     0 件で通さない（12/1 穴: 支払いの見直し 21 件が「数えた文 0・当てた件 0」で rc 0 だった）。件を html に直に書いた紙も読めない紙

数える文（事実と数の 1 文）:
  - 文は 。！？ と改行で切る。答えの紙の facts は 1 項目＝1 文
  - 次のどちらかを含む文: ①数（日付 M/D・YYYY-MM-DD・時刻 HH:MM・括弧の中を除いた後に数字が残る）
    ②言い切りの語（済んだ／届いた・届いていない／無い／ありません／いない・いません／0 件／切れた／進めている …＝SAY_RX）
  - 数ではない数字: 件の鍵（q3・h2）・「週 1 回」「1 つ」「1 問ずつ」
  - 数えない所: 答えの紙の title・opts（選択肢）・noDecide（決めないと＝先の見込み）・due。md の「問い」「選択肢」の行。
    ⚠️ ②出さなくてよい問い（聞き返し 19 行のうち 5 行）はこの門では止まらない（受付の紙のとおり・別の手）
通る印（同じ文の中に次のどれか 1 つ。括弧の外でもよい＝道・URL・帳簿 id を本文で名指した文はそれ自体が出どころ。
  括弧の中だけに絞るなら環境 PAREN_ONLY=1）:
  帳簿 <id>（3 桁以上）／棚の道（00朝廷/・08プロジェクト/・09アーカイブ/・docs/・<中の OS の名>/・01〜07…/・コンテクスト銀行/・
  scripts/ で始まるか拡張子つき＝⛔ 棚に実在しなければ通さない・末尾の … は前方一致で探す）／撃った口の名（list_events の
  ような小文字と _ の名）／URL／会話・予約・席・メールの 8 桁以上の id（数字と a〜f の両方を含む・会話 9045b78f）／seq <数>／開発の起票 n=<数>／🔬／取得不能（X-4 の書き方）
⛔ 帳簿 id が実在するかは見ない（帳簿は MCP の向こう＝門をオフラインで撃てるようにした）。見るのは形だけ。棚の道は実在を見る。
"""
import glob, json, os, re, sys, unicodedata

# 置き場は env のキーから読む（固有の名を書かない＝器へ入れても撃てる）:
#   MIKOTO_OS_ROOT＝中の OS のルート（無ければこのファイルの 2 つ上＝scripts/ の親。席の作業木なら作業木の中の OS）
#   HONJIN_ROOT＝本陣のルート（コンテクストストアの env「経営リポのルート」。無ければ中の OS の親か、古い形なら中の OS 自身）
#   正本は scripts/kit/scripts/gate_demoto.py の 1 本（器へ配る写しの置き場）。提供元の棚の scripts/gate_demoto.py はそこへの別名で、
#   realpath が雛形の置き場（scripts/kit/scripts/）を指すときは、その上の棚をルートに取る（箱 n=6740）
_HERE = os.path.dirname(os.path.realpath(__file__))
if os.path.basename(_HERE) == "scripts" and os.path.basename(os.path.dirname(_HERE)) == "kit" \
        and os.path.basename(os.path.dirname(os.path.dirname(_HERE))) == "scripts":
    _HERE = os.path.dirname(os.path.dirname(_HERE))
ROOT = os.environ.get("MIKOTO_OS_ROOT") or os.path.dirname(_HERE)
INNER = os.path.basename(os.path.normpath(ROOT))                             # 中の OS の名（道の頭として通す）
HONJIN = os.environ.get("HONJIN_ROOT") or next((d for d in (os.path.dirname(ROOT), ROOT)
                                               if os.path.isdir(os.path.join(d, "08プロジェクト"))), ROOT)

# ---------- 数える文 ----------
SAY_RX = re.compile(r"済ん|済み|済ませ|済ま|届い|届か|届き|無い|無く|無し|無かっ|ありません|いない|いません|"
                    r"されていない|0\s*件|０件|切れ|進めて|進んで|終わって|終わった|入っていない|出ていない|残って")
DATE_RX = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}(?:\s*[（(][月火水木金土日][）)])?|\d{1,2}:(?:\d{2}|x{1,2})|"
                     r"\d{1,2}:\d{2}[〜~]\d{1,2}:\d{2}")
DIGIT_RX = re.compile(r"\d")
# 数ではない数字: 件の鍵（q3・h2・g2）・「週 1 回」「1 つ」「1 問ずつ」の言い回し
NOISE_RX = re.compile(r"(?<![A-Za-z])[a-z]{1,4}\d{1,4}[a-z]?(?![A-Za-z0-9])|週\s*1\s*回|1\s*日でも|1\s*つ|1\s*(?:問|件|行|枚|本|通|人)ずつ")

# ---------- 通る印 ----------
TOPS = ("00朝廷/", "08プロジェクト/", "09アーカイブ/", "docs/", INNER + "/", "コンテクスト銀行/", "scripts/",
        "06エージェント資産/", "07学習資産/", "01商品資産/", "02マーケティング資産/", "03セールス資産/",
        "04オペレーション資産/", "05バックオフィス資産/", "10私用/", "11一時ファイル/")
EXT_RX = re.compile(r"\.(md|html|csv|tsv|py|sh|json|txt)$")
LEDGER_RX = re.compile(r"帳簿\s*(?:id\s*=\s*)?\d{3,}")
TOOL_RX = re.compile(r"(?<![A-Za-z0-9_])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![A-Za-z0-9_])")
URL_RX = re.compile(r"https?://\S+")
HEXID_RX = re.compile(r"(?<![0-9A-Za-z])(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8,}(?![0-9A-Za-z])")   # 会話・予約・席・メールの id
SEQ_RX = re.compile(r"seq\s*\d+|n\s*=\s*\d{3,}")
MARK_RX = re.compile(r"🔬|取得不能")
PAREN_ONLY = os.environ.get("PAREN_ONLY") == "1"
PATH_TOKEN_RX = re.compile(r"[^\s（）()「」『』【】、。，,；;＝=]+/[^\s（）()「」『』【】、。，,；;＝=]*")


def norm(s):
    return unicodedata.normalize("NFKC", s or "")


def parens(s):
    """文の中の括弧（全角・半角・入れ子可）の中身を外側から返す。"""
    out, stack = [], []
    for i, ch in enumerate(s):
        if ch in "（(":
            stack.append(i)
        elif ch in "）)" and stack:
            j = stack.pop()
            if not stack:
                out.append(s[j + 1:i])
    return out


def strip_parens(s):
    depth, buf = 0, []
    for ch in s:
        if ch in "（(":
            depth += 1
        elif ch in "）)" and depth:
            depth -= 1
        elif depth == 0:
            buf.append(ch)
    return "".join(buf)


LIVE_BOX, MOVED_BOX = "08プロジェクト/", "09アーカイブ/案件/"


def path_exists(p):
    p = p.rstrip("。、・:：）)」』")
    if not p:
        return False
    trunc = p.endswith("…") or p.endswith("...")
    p = p.rstrip("….")
    # 紙は書いた時点の 08プロジェクト/<箱>/… を指す。箱が閉じて 09アーカイブ/案件/<箱>/… へ移っても同じ紙として引く（箱 n=6740）。
    # どちらにも無い道は今どおり落とす
    tries = [p] + ([MOVED_BOX + p[len(LIVE_BOX):]] if p.startswith(LIVE_BOX) else [])
    for base in (HONJIN, ROOT):
        for q in tries:
            cand = os.path.join(base, q)
            if os.path.exists(cand) or (trunc and glob.glob(glob.escape(cand) + "*")):
                return True
    return False


def path_like(tok):
    if re.fullmatch(r"[\d/]+", tok):            # 11/15・7/3/3 は道ではない
        return False
    t = tok.lstrip("`")
    return t.startswith(TOPS) or bool(EXT_RX.search(t.rstrip("`。、…)）")))


def anchor(text):
    """括弧の中身（か facts の 1 項目）に通る印が在るか → (bool, 道の理由 or None)。"""
    t = norm(text)
    if LEDGER_RX.search(t) or URL_RX.search(t) or HEXID_RX.search(t) or SEQ_RX.search(t) or MARK_RX.search(text):
        return True, None
    if TOOL_RX.search(re.sub(r"\S+/\S+", " ", t)):   # 道の中の snake_case は道として見る
        return True, None
    bad = None
    for tok in PATH_TOKEN_RX.findall(text):
        for piece in [tok] + tok.split("・"):
            piece = piece.strip("`")
            if path_like(piece):
                if path_exists(piece):
                    return True, None
                bad = piece
    return False, (f"道が棚に無い: {bad}" if bad else None)


def counts(sentence):
    """事実と数の 1 文か → 理由（数／言い切り）or None。"""
    bare = strip_parens(norm(sentence))
    bare = DATE_RX.sub(" ", bare)
    bare = NOISE_RX.sub(" ", bare)
    if DIGIT_RX.search(bare):
        return "数"
    if SAY_RX.search(bare):
        return "言い切り"
    return None


def split_sentences(text):
    out, buf, depth = [], [], 0
    for ch in text:
        if ch in "（(":
            depth += 1
        elif ch in "）)" and depth:
            depth -= 1
        buf.append(ch)
        if depth == 0 and ch in "。！？\n":
            out.append("".join(buf))
            buf = []
    out.append("".join(buf))
    return [s.strip() for s in out if s.strip()]


def judge(sentence, facts=False):
    """1 文 → None（通る・数えない）か 理由。"""
    why = counts(sentence)
    if not why:
        return None
    # 印は同じ文の中なら括弧の外でもよい（道・URL・帳簿 id を本文で名指した文は、それ自体が出どころ）。
    # 括弧の中だけに絞るなら PAREN_ONLY=1（設計の 1 枚 §3 の選択）
    if facts or not PAREN_ONLY:
        ok, bad = anchor(sentence)
        return None if ok else f"{why}の文に出どころが無い" + (f"（{bad}）" if bad else "")
    bad = None
    for p in parens(sentence):
        ok, b = anchor(p)
        if ok:
            return None
        bad = bad or b
    return f"{why}の文に出どころの括弧が無い" + (f"（{bad}）" if bad else "")


# ---------- 紙を読む ----------
JS_STR = r'"((?:[^"\\]|\\.)*)"'


def js_unescape(s):
    return re.sub(r'\\(.)', lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


# ---------- 紙の形が JSON（const D={"Q":[{"id":"…",…}]} のように鍵を "…" で括る形）のとき ----------
# 12/1 穴: 「会社の支払いの見直し」（21 件・const D={...}）は `{ id:"` の形でないので 0 件と読まれ rc 0 で通った。
JSON_ASSIGN_RX = re.compile(r'(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=\s*(?=[\[{])')
ITEM_SIGN_RX = re.compile(r'(?<![A-Za-z_$])["\']?id["\']?\s*:\s*["\']|["\']?opts["\']?\s*:\s*\[|type\s*=\s*["\']radio')


def json_items(text):
    """html の `const X = {…}` / `[…]` を JSON として読み、"id" を持つ件（dict）を全部返す。読めなければ []。"""
    dec, found = json.JSONDecoder(), []

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("id"), str) and any(k in o for k in ("what", "opts", "title", "rec", "facts")):
                found.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for m in JSON_ASSIGN_RX.finditer(text):
        try:
            obj, _ = dec.raw_decode(text, m.end())
        except ValueError:
            try:   # JS では通る末尾のカンマ（`…},\n]`）だけ外して読み直す（11/05 の答えの紙の形）
                obj, _ = dec.raw_decode(re.sub(r",(\s*[\]}])", r"\1", text[m.end():]))
            except ValueError:
                continue
        walk(obj)
    return found


def _flat_str(o):
    if isinstance(o, str):
        return [o]
    if isinstance(o, list):
        return [s for v in o for s in _flat_str(v)]
    return []


def unreadable(text):
    """件の印（id:"…"・opts:[…]・ラジオ）が在るのに、どの読み方でも件が 0 → 理由。読めるか印が無ければ None。"""
    if _js_starts(text) or json_items(text):
        return None
    m = ITEM_SIGN_RX.search(text)
    return f"件の印は在る（{m.group(0)}）が、件を 1 つも読めない形" if m else None


def _js_starts(text):
    return [m.start() for m in re.finditer(r'\{\s*id\s*:\s*"', text)]


def items_of_html(text):
    """答えの紙.html → [(件id, 欄, 文, facts か)]。件は `{ id:"…"` で始まる JS の物か、JSON の件（json_items）。"""
    out = []
    starts = _js_starts(text)
    if not starts:
        for o in json_items(text):
            for key in ("what", "rec"):
                if isinstance(o.get(key), str):
                    for s in split_sentences(o[key]):
                        out.append((o["id"], key, s, False))
            for f in _flat_str(o.get("facts")):
                out.append((o["id"], "facts", f, True))
        return out
    for k, st in enumerate(starts):
        block = text[st: starts[k + 1] if k + 1 < len(starts) else len(text)]
        iid = re.match(r'\{\s*id\s*:\s*' + JS_STR, block).group(1)
        for key in ("what", "rec"):
            m = re.search(r'(?<![A-Za-z])' + key + r'\s*:\s*' + JS_STR, block)
            if m:
                for s in split_sentences(js_unescape(m.group(1))):
                    out.append((iid, key, s, False))
        m = re.search(r'facts\s*:\s*\[(.*?)\]\s*\}', block, re.S)
        if m:
            for f in re.findall(JS_STR, m.group(1)):
                out.append((iid, "facts", js_unescape(f), True))
    return out


def teban_is_shukun(text):
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    if not m:
        return False
    t = re.search(r"^手番:\s*(.*)$", m.group(1), re.M)
    return bool(t and t.group(1).strip().startswith("主君"))


def items_of_md(text):
    """手番 主君 の md → `## 決裁待ちの材料` の文。問い・選択肢の行は数えない。"""
    if not teban_is_shukun(text):
        return []
    ms = list(re.finditer(r"^##\s*決裁待ちの材料[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.S | re.M))
    if not ms:
        return []
    m = ms[-1]   # 今の節（最後の節）を見る。箱は節を足していくので、最初の節は答え済みの古い材料のことが多い
    out = []
    for line in m.group(1).splitlines():
        if re.match(r"^\s*-\s*\**\s*(?:選択肢|問い)", line):   # 問いと選択肢は事実の文ではない
            continue
        for s in split_sentences(line):
            out.append(("決裁待ちの材料", "本文", s, False))
    return out


def collect(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            files += glob.glob(os.path.join(p, "*-朝廷の答えの紙", "一次資料", "答えの紙.html"))
            files += glob.glob(os.path.join(p, "*.md")) + glob.glob(os.path.join(p, "*", "status.md"))
        else:
            files.append(p)
    return sorted(set(files))


def check_file(path):
    text = open(path, encoding="utf-8").read()
    rows = items_of_html(text) if path.endswith(".html") else items_of_md(text)
    seen, bad = 0, []
    for iid, key, s, facts in rows:
        if counts(s):
            seen += 1
        why = judge(s, facts)
        if why:
            bad.append((iid, key, why, s))
    return seen, bad


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    if argv[0] == "--selftest":
        return selftest()
    only = None
    if argv[0].startswith("--only"):
        only = argv[0].split("=", 1)[1] if "=" in argv[0] else (argv[1] if len(argv) > 1 else "")
        argv = argv[1:] if "=" in argv[0] else argv[2:]
        if only not in ("demoto", "mon6", "kakutei"):
            print("--only は demoto（出どころの門）か mon6（出す前の門 6 つ）か kakutei（確定の合図の門）")
            return 2
    files = collect(argv)
    # 読めない紙を 0 件で通さない（12/1 穴）: 件の印が在るのに 1 件も読めない html は、どちらの門でも不合格
    n_unread = 0
    for f in files:
        if f.endswith(".html"):
            why = unreadable(open(f, encoding="utf-8").read())
            if why:
                n_unread += 1
                print(f"❌ {os.path.relpath(f, HONJIN)} 紙: {why}＝読めない紙は不合格（道具の読み方を足すか、紙を `{{ id:\"…\"` の形に）")
    total_seen = total_bad = 0
    if only in (None, "demoto"):
        for f in files:
            seen, bad = check_file(f)
            total_seen += seen
            total_bad += len(bad)
            for iid, key, why, s in bad:
                print(f"❌ {os.path.relpath(f, HONJIN)} {iid}.{key}: {why}｜{s[:90]}")
        print(f"出どころの門: 数えた文 {total_seen}・出どころの無い文 {total_bad}")
    mon_bad = mon_main(files) if only in (None, "mon6") else 0
    if only in (None, "kakutei"):
        kakutei_main(files)  # ⚠️ だけを出す＝rc には数えない
    if n_unread:
        print(f"読めない紙: {n_unread}")
    return 1 if (total_bad or mon_bad or n_unread) else 0


# ---------- 出す前の門 6 つ（主君 2026-12-01 答え 帳簿 79502・丞相孔明の本文「丞相孔明が足す型」3） ----------
# 1 件（答えの紙の問い＝opts を持つ件／手番 主君 の md は 1 枚＝1 件）に次の 6 つを当て、当たった件を ❌ にする。
#   M1 人から来た件なのに、題に「◯◯様（立場）」が無い（「会員」「紹介者」だけ・頭 1 字＋○）
#   M2 「何の話か」（what・md の本文）が別の紙の道を指すだけ（括弧と道を除くと 40 字に満たない・「〜のとおり」だけ）
#   M3 【前に決めた事】が空（html は prior:"…" か what の中の【前に決めた事】…／md は本文の【前に決めた事】…。「無し」は通す）
#   M4 画面・頁・メールの文面・見た目の話なのに画像が 0 枚（shots:[[…]] か <img か ![…](…)）
#   M5 席の中だけで通じる語を説明なしに使う（題・結論・何の話か・選択肢の括弧の外。語の直後に（…）か「という」が在れば通す）
#   M6 頁・動画・デッキ・章・答えの紙を指すのに URL が無い／「その動画」「会員 1 人」のように指すだけ
MON_PERSON_RX = re.compile(r"(?:様|さん|会員|紹介者|お客様|取引先|スタッフ)(?:から|より|が(?:[^。]{0,20})(?:頼|問|聞|求|申)|の(?:頼み|問い|質問|要望|相談|申し込み|お申し込み))")
MON_NAMED_RX = re.compile(r"[^\s（(、。]{2,}(?:様|さん)[（(][^）)]+[）)]")
MON_MASKED_RX = re.compile(r"[一-龥ぁ-んァ-ヶ][○◯〇][様さ]|[○◯〇]{1,}様")
MON_SCREEN_RX = re.compile(r"画面(?!共有|の写し)|頁|ページ|見た目|モック|デザイン|バナー|リッチメニュー|スライド|文面|件名|サムネ")
# 主君が日々の紙で読み慣れた語（席・箱・便・龐統）は数えない。数えるのは中の仕組みの語と規矩 §5-4 の語
MON_INNER_WORDS = ("手番", "素体", "モンスター", "monster", "スロット", "tmux", "作業木", "worktree", "起動子",
                   "git", "GitHub", "リポ", "commit", "push", "パス", "ディレクトリ", "ターミナル",
                   "CLI", "コマンド", "MCP", "API", "トークン", "hook", "frontmatter", "YAML", "JSON")
MON_REF_RX = re.compile(r"頁|ページ|動画|デッキ|スライド|講座の章|LP")
MON_VAGUE_RX = re.compile(r"(?<![ぁ-ん])(?:その|あの|この)(?:動画|頁|ページ|デッキ|会員|スライド)|会員\s*(?:1|一)\s*人")
MON_PRIOR_RX = re.compile(r"【前に決めた事】\s*[:：]?\s*(\S)")


def _strip_paths(s):
    s = URL_RX.sub(" ", s)
    return " ".join(t for t in s.split() if not path_like(t.strip("（）()「」、。")))


def _inner_word_hits(text):
    """括弧の外で、説明の無い内部語を返す（語の直後に（…）か「という」が在れば説明あり）。"""
    full = URL_RX.sub(" ", norm(text))
    depth, outside = 0, []
    for ch in full:
        if ch in "（(":
            depth += 1
        elif ch in "）)" and depth:
            depth -= 1
            outside.append(False)
            continue
        outside.append(depth == 0 and ch not in "（(")
    hits = []
    for w in MON_INNER_WORDS:
        rx = re.compile((r"(?<![A-Za-z])" + re.escape(w) + r"(?![A-Za-z])") if w.isascii()
                        else re.escape(w) + r"(?!根|長|利|所|名|業|順|乗)")
        for m in rx.finditer(full):
            if not outside[m.start()]:
                continue
            tail = full[m.end():m.end() + 12]
            if tail.startswith(("（", "(")) or "という" in tail[:6]:
                continue
            hits.append(w)
            break
    bare = strip_parens(full)
    # 括弧の外の撃った口の名（snake_case）と 8 桁以上の id も席の中の語
    if TOOL_RX.search(re.sub(r"\S+/\S+", " ", bare)):
        hits.append("道具の名")
    if HEXID_RX.search(bare):
        hits.append("id")
    if re.search(r"#[A-Za-z]?-?\d", bare):
        hits.append("件の番号（#…）")
    return hits


def mon_check(item):
    """item: dict(title, bottom, what, opts[文], prior, has_shot, blob) → [(門, 理由)]。"""
    title, what, blob = norm(item.get("title")), norm(item.get("what")), norm(item.get("blob"))
    head = title + " " + what
    plain = _strip_paths(strip_parens(head))          # 括弧と道を除いた地の文（M4・M6 の当て先）
    bad = []
    # M1
    if MON_PERSON_RX.search(strip_parens(head)) or MON_MASKED_RX.search(head):
        if MON_MASKED_RX.search(head):
            bad.append(("M1", "名前が伏せ字（頭 1 字＋○）"))
        elif not MON_NAMED_RX.search(title):
            bad.append(("M1", "人から来た件なのに題に「◯◯様（立場）」が無い"))
    # M2
    rest = re.sub(r"[\s・、。，,:：/]", "", _strip_paths(strip_parens(what)))
    if len(rest) < 40 or re.fullmatch(r".{0,30}(?:のとおり|を参照|を見て|別紙)。?", rest):
        bad.append(("M2", f"何の話かが道を指すだけ（括弧と道を除いて {len(rest)} 字）"))
    # M3
    prior = norm(item.get("prior") or "")
    if not prior.strip():
        m = MON_PRIOR_RX.search(blob)
        prior = m.group(1) if m else ""
    if not prior.strip():
        bad.append(("M3", "【前に決めた事】が空"))
    # M4
    tplain = strip_parens(title)                       # 何の話かの主題は題で見る（本文の「画面の写し」等の言及で落とさない）
    if MON_SCREEN_RX.search(tplain) and not item.get("has_shot"):
        bad.append(("M4", f"画面・頁の話なのに画像 0 枚（{MON_SCREEN_RX.search(tplain).group(0)}）"))
    # M5
    hits = []
    for part in [title, item.get("bottom") or "", what] + list(item.get("opts") or []):
        hits += _inner_word_hits(part)
    if hits:
        bad.append(("M5", "説明の無い内部語: " + "・".join(dict.fromkeys(hits))))
    # M6
    if MON_VAGUE_RX.search(plain):
        bad.append(("M6", f"指すだけで名指しが無い（{MON_VAGUE_RX.search(plain).group(0)}）"))
    elif MON_REF_RX.search(tplain) and not URL_RX.search(blob):
        bad.append(("M6", f"{MON_REF_RX.search(tplain).group(0)}を指すのに URL が無い"))
    return bad


def _js_field(block, key):
    m = re.search(r'(?<![A-Za-z])' + key + r'\s*:\s*' + JS_STR, block)
    return js_unescape(m.group(1)) if m else ""


def mon_items_of_html(text):
    out = []
    starts = _js_starts(text)
    if not starts:
        for o in json_items(text):
            if "opts" not in o:                                  # 読むだけの件は当てない
                continue
            blob = json.dumps(o, ensure_ascii=False)
            g = lambda k: o.get(k) if isinstance(o.get(k), str) else ""
            out.append((o["id"], {"title": g("title"), "bottom": g("bottom"), "what": g("what"), "prior": g("prior"),
                                  "opts": _flat_str(o.get("opts")), "blob": blob,
                                  "has_shot": bool(_flat_str(o.get("shots")) or "<img" in blob)}))
        return out
    for k, st in enumerate(starts):
        block = text[st: starts[k + 1] if k + 1 < len(starts) else len(text)]
        if not re.search(r'(?<![A-Za-z])opts\s*:', block):      # 読むだけの件（押す物が無い）は当てない
            continue
        iid = re.match(r'\{\s*id\s*:\s*' + JS_STR, block).group(1)
        om = re.search(r'opts\s*:\s*\[(.*?)\]\s*\]', block, re.S)
        opts = [js_unescape(x) for x in re.findall(JS_STR, om.group(1))] if om else []
        sm = re.search(r'shots\s*:\s*\[\s*\[', block)
        out.append((iid, {"title": _js_field(block, "title"), "bottom": _js_field(block, "bottom"),
                          "what": _js_field(block, "what"), "prior": _js_field(block, "prior"), "opts": opts,
                          "has_shot": bool(sm or "<img" in block), "blob": js_unescape(block)}))
    return out


def mon_items_of_md(text, name):
    if not teban_is_shukun(text):
        return []
    body = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.S)
    tm = re.search(r"^title:\s*(.+)$", text, re.M) or re.search(r"^#\s+(.+)$", body, re.M)
    title = tm.group(1).strip() if tm else os.path.basename(name)
    what = re.split(r"^##\s*決裁待ちの材料", body, flags=re.M)[0]
    what = re.sub(r"^#\s+.*$", "", what, flags=re.M)
    return [("紙", {"title": title, "bottom": "", "what": what, "prior": "", "opts": [],
                    "has_shot": bool(re.search(r"!\[[^\]]*\]\(|<img", body)), "blob": body})]


def mon_check_file(path):
    text = open(path, encoding="utf-8").read()
    items = mon_items_of_html(text) if path.endswith(".html") else mon_items_of_md(text, path)
    bad = []
    for iid, it in items:
        for gate, why in mon_check(it):
            bad.append((iid, gate, why, it.get("title") or ""))
    return len(items), bad


def mon_main(files):
    n_items = n_bad = 0
    for f in files:
        n, bad = mon_check_file(f)
        n_items += n
        n_bad += len({b[0] for b in bad})
        for iid, gate, why, title in bad:
            print(f"❌ {os.path.relpath(f, HONJIN)} {iid}.{gate}: {why}｜{title[:70]}")
    print(f"出す前の門 6 つ: 当てた件 {n_items}・当たった件 {n_bad}")
    return n_bad


def mon_selftest():
    """負の検体（1 件に 1 つずつ当たる）が必ず落ち、正の検体が必ず通るか。

    見本の名と番号は架空。「様」「帳簿 n」は文字列を割って書く（器の門② kit_scrub が見本を社内の判断と読まないように）。
    """
    good = {"title": "山田 太郎" + "様（皆伝の会員）の 11/16 の振込を第 3 回に当ててよいですか",
            "bottom": "推奨は A：当てる。", "prior": "無し（ledger_search 山田 振込）",
            "what": "山田 太郎" + "様から、第 3 回の 60 万円は 11/16 に振り込んだので確かめてほしいとメールが来ています。"
                    "銀行の入金にその日の同じ額の明細が残っていて、まだどの請求にも当たっていません（帳" + "簿 10001）。",
            "opts": ["当てる", "経理に見直させてから当てる", "何もしない"], "has_shot": False, "blob": ""}
    page = dict(good, title="初伝の申し込みの頁の見出しを替えてよいですか",
                what="初伝の申し込みの頁（https://example.invalid/shoden）の一番上の見出しを、今の「AI で無人化」から"
                     "「明日から手が空く」に替える案です。読んだ人が最初の 3 秒で自分の話だと分かるようにしたい。",
                has_shot=True, blob="https://example.invalid/shoden")
    cases = [
        ("M1", dict(good, title="会員から振込を当ててよいかの件", what="会員から、" + good["what"])),
        ("M1", dict(good, title="山○様（皆伝）の振込を当ててよいですか")),
        ("M2", dict(good, what="08プロジェクト/2026-11-30-朝廷の答えの紙/status.md のとおり。")),
        ("M3", dict(good, prior="")),
        ("M4", dict(page, has_shot=False)),
        ("M5", dict(good, bottom="推奨は A：素体を当てて #12 で直す。")),
        ("M5", dict(good, what=good["what"] + "list_unmatched_bank_items で見た b781ab71 の明細です。")),
        ("M6", dict(page, blob="", what=page["what"].replace("（https://example.invalid/shoden）", ""))),
        ("M6", dict(good, what=good["what"] + "その動画も同じ話です。")),
    ]
    fail = 0
    for want, it in cases:
        got = [g for g, _ in mon_check(it)]
        ok = want in got
        fail += 0 if ok else 1
        print(f"{'✅' if ok else '❌'} 落ちる {want}: 出た {got or '無し'}")
    for name, it in (("正の検体（人から来た件）", good), ("正の検体（頁の件）", page),
                     ("内部語に説明（箱（作業の入れ物））", dict(good, bottom="推奨は A：箱（作業の入れ物）を閉じる。"))):
        got = mon_check(it)
        ok = not got
        fail += 0 if ok else 1
        print(f"{'✅' if ok else '❌'} 通る: {name}｜出た {[g for g, _ in got] or '無し'}")
    # 紙ごと: html の読むだけの件は当てない・opts の件だけ当てる
    html = ('{id:"r1",title:"読むだけ",what:"x"},\n{id:"q1",title:"会員の件",what:"短い。",opts:[["A","x","y"]],facts:[]},')
    n = len(mon_items_of_html(html))
    fail += 0 if n == 1 else 1
    print(f"{'✅' if n == 1 else '❌'} html: 読むだけの件は当てない（当てた件 {n}・期待 1）")
    it = dict(page, title="初伝のようこその動画を撮り直してよいですか", blob="https://example.invalid/v1",
              what="初伝のようこそのコースの 1 本目の動画（https://example.invalid/v1）は、今の画面の作りと合わない所が"
                   " 3 か所あり、見た人が手順の途中で止まります。新しい画面で撮り直す案です。")
    got = [g for g, _ in mon_check(it)]
    fail += 0 if not got else 1
    print(f"{'✅' if not got else '❌'} 通る: 『ようこその動画』を『その動画』と読まない｜出た {got or '無し'}")
    # 12/1 穴: 読めない形の素通し。JSON の形（const D={"Q":[{"id":…}]}）は読み、どの読み方でも読めない紙は落とす
    jhtml = ('<script>\nconst D={"Q": [{"id": "j1", "title": "会員から振込の件", "what": "短い。", '
             '"opts": [["A", "x", "y"]]}, {"id": "j2", "title": "読むだけ", "what": "x"}], "R": []};\n</script>')
    n_m, n_r = len(mon_items_of_html(jhtml)), len(items_of_html(jhtml))
    ok = n_m == 1 and n_r >= 1 and unreadable(jhtml) is None
    fail += 0 if ok else 1
    print(f"{'✅' if ok else '❌'} JSON の形を読む（当てた件 {n_m}・期待 1／数えた文 {n_r}・期待 1 以上）")
    for name, bad_html in (("const でない代入（window.D=…）", jhtml.replace("const D=", "window.D=")),
                           ("鍵を ' で括る（JSON でない）", jhtml.replace('"R": []', "'R': []")),
                           ("件を html に直に書いた（ラジオだけ）", '<h3>q1 どうしますか</h3><input type="radio" name="q1" value="A">')):
        why = unreadable(bad_html)
        fail += 0 if why else 1
        print(f"{'✅' if why else '❌'} 落ちる 読めない紙: {name}｜出た {why or '無し（素通し）'}")
    tc = jhtml.replace('"R": []', '"R": [],')
    n = len(mon_items_of_html(tc))
    fail += 0 if n == 1 else 1
    print(f"{'✅' if n == 1 else '❌'} 通る: 末尾のカンマ（JS では通る形）も読む｜当てた件 {n}・期待 1")
    plain = "<p>件の無い読むだけの紙</p>"
    fail += 0 if unreadable(plain) is None else 1
    print(f"{'✅' if unreadable(plain) is None else '❌'} 通る: 件の印の無い紙は読めない紙と数えない")
    sample = os.path.join(HONJIN, "09アーカイブ", "案件", "2026-12-01-棚-答えの紙の出す前の門6つを道具で数える",
                          "一次資料", "検体-JSONの形-支払いの見直し.html")
    if os.path.exists(sample):
        t = open(sample, encoding="utf-8").read()
        n = len(mon_items_of_html(t))
        fail += 0 if n == 21 else 1
        print(f"{'✅' if n == 21 else '❌'} 検体 支払いの見直し（JSON の形・21 件）: 当てた件 {n}・期待 21")
    else:
        print("（検体 支払いの見直し は棚に無い＝この機体では飛ばす）")
    return fail


# ---------- 確定の合図の門（K1） ----------
# 紙は送るボタンを書かない。選択肢の在る紙には、器（答えの紙の頁の側）が一番下に「確定して送る」を出し、押されると器が
# answers/done（choice:'sent'・note:'<答えた数>/<全部の数>'）を書いて持ち主の確定を知らせる。読む側は done か kakutei の
# どちらかが在れば「ここまでを読んでよい」とする（kakutei は前の作りの紙が自前のボタンで書いた合図）。
# 器は、紙が自前の押す物を持つと自分のボタンを出さない（二重にしない）＝紙が自前で持つと、器のボタンと知らせが消える。
# ⇒ 選択肢の在る紙が自前の押す物を持てば ⚠️。ボタンの無い紙は ❌ にしない（器が出す）。⚠️ は rc を変えない。
# 出所: 器の作りの正本は BlueLamp の答えの紙の器（紙の形の注意 sheetShapeWarnings ③「紙に送るボタンを書かない」）。
#   前の作り（紙がボタンを持ち kakutei を書く・ボタンが無ければ ❌）は、器が確定を出すようになって逆向きになった。
# 読むのは html の字面だけ（JS を走らせない）。選択肢を JS の文字列（`<input type="radio" …>`）で描く紙も拾う。md の紙は当てない。
# ⚠️ 形で数える: 器のボタンが本当に出るかは、出した紙を自分で開いて一番下を見て確かめる。
KAKUTEI_CHOICE_RX = re.compile(r"""type\s*=\s*\\?["']?(?:radio|checkbox)\b|\.type\s*=\s*["'](?:radio|checkbox)["']""", re.I)
KAKUTEI_PRESS_RX = re.compile(
    r"""<button\b"""
    r"""|createElement\(\s*\\?["']button\\?["']\s*\)"""
    r"""|role\s*=\s*\\?["']?button\b"""
    r"""|<input\b[^>]*\btype\s*=\s*\\?["']?(?:submit|button|image|reset)\b"""
    r"""|\.type\s*=\s*["'](?:submit|button|image|reset)["']""", re.I)
KAKUTEI_SIGNAL_RX = re.compile(r"""\.doc\(\s*\\?["'](?:done|kakutei)\\?["']\s*\)\s*\.set\s*\(""")


def kakutei_check(text):
    """答えの紙の html の字 → None（通る）か ⚠️ の理由。選択肢の無い紙（読むだけ）・自前の押す物の無い紙は当てない。"""
    if not KAKUTEI_CHOICE_RX.search(text) or not KAKUTEI_PRESS_RX.search(text):
        return None
    if KAKUTEI_SIGNAL_RX.search(text):
        return "紙が自前の送るボタンを持つ（器の『確定して送る』と知らせが出なくなる）"
    return "紙が自前の押す物を持ち、しかも押しても確定の合図（done／kakutei）を書かない（器のボタンも出ない＝確定が届かない）"


def kakutei_main(files):
    n_html = n_warn = 0
    for f in files:
        if not f.endswith(".html"):
            continue
        n_html += 1
        why = kakutei_check(open(f, encoding="utf-8").read())
        if why:
            n_warn += 1
            print(f"⚠️ {os.path.relpath(f, HONJIN)} 紙.K1: {why}＝紙から送るボタン（<button>・押す形の input）を外す。"
                  "確定して送るは器が紙の一番下に出し、器が answers/done を書く（sheet_publish の questions は done だけ）")
    print(f"確定の合図の門: 当てた紙 {n_html}・自前の押す物を持つ紙 {n_warn}（⚠️＝rc は変えない）")
    return n_warn


def kakutei_selftest():
    """ボタンの無い紙（器が出す）が必ず通り、自前の押す物を持つ紙が必ず ⚠️ に出るか。

    1 本目は、朝の便が出した紙（ボタン無しで出た版）の描き方をそのまま縮めた形（中身の文は架空）＝今は通る正の検体。
    """
    # 朝の便の紙の形: 件を JSON で持ち、JS の文字列で radio を描き、押した瞬間に doc(件id).set する。送るボタンは無い
    morning_no_button = (
        '<main><h1>朝廷の答えの紙</h1><div id="now"></div></main>\n<script>\n'
        'const D = {"NOW": [{"id": "n_x", "title": "検体の問い？", "what": "検体。", "opts": [["A", "する", "x"]]}]};\n'
        '</script>\n<script>\nconst NOW=D.NOW;\n'
        "let dbp=null;function getDb(){if(!dbp){dbp=(async()=>{try{return await window.claude.use('db')}catch(e){return null}})()}return dbp}\n"
        'document.getElementById("now").innerHTML=NOW.map(it=>{let h=`<div class="q"><h3>${it.title}</h3>`;\n'
        ' it.opts.forEach(o=>{h+=`<label class="opt"><input type="radio" name="${it.id}" value="${o[0]}"> <b>${o[1]}</b></label>`});\n'
        ' return h+"</div>"}).join("");\n'
        "async function save(id){const db=await getDb();await db.collection('answers').doc(id).set({choice:'A'})}\n"
        "</script>\n")
    # 前の作りの形: 紙の一番下に <button>、押すと doc('kakutei') を書く
    kakutei_btn = ('<div class="q"><button id="kk">確定して送る</button><p id="kkst"></p></div>'
                   "<script>document.getElementById('kk').addEventListener('click',async function(){const db=await getDb();"
                   "await db.collection('answers').doc('kakutei').set({choice:'確定',at:new Date().toISOString()})});</script>")
    with_button = morning_no_button.replace("</main>", kakutei_btn + "</main>")
    cases = [
        ("通る", "朝の便の紙の形（選択肢 radio・送るボタン無し＝器が出す）", morning_no_button),
        ("通る", "checkbox の紙でボタン無し", '<fieldset><label><input type="checkbox" name="q1" value="A">A</label></fieldset>'),
        ("通る", "JS で radio を作る紙でボタン無し", "<script>const r=document.createElement('input');r.type='radio';</script>"),
        ("通る", "選択肢の無い読むだけの紙は当てない（ボタンが在っても）",
         "<main><h1>読むだけ</h1><p>件の無い紙</p><button>開く</button></main>"),
        ("通る", "ひとこと欄（text の input）は押す物と数えない",
         morning_no_button.replace("</main>", '<input type="text" name="note"></main>')),
        ("出る", "前の作りの紙＋自前の確定ボタン（kakutei を書く）", with_button),
        ("出る", "自前のボタンが done を書く", morning_no_button.replace(
            "</main>", kakutei_btn.replace("doc('kakutei')", "doc('done')") + "</main>")),
        ("出る", "ボタンを JS で作る形", morning_no_button.replace(
            "</script>\n<script>", "</script>\n<script>const b=document.createElement('button');b.textContent='確定して送る';"
            "b.onclick=async()=>{const db=await getDb();await db.collection('answers').doc(\"kakutei\").set({choice:'確定'})};"
            "document.body.appendChild(b);\n", 1)),
        ("出る", "<input type=\"submit\"> の送る物（合図を書かない）",
         morning_no_button.replace("</main>", '<form><input type="submit" value="送る"></form></main>')),
        ("出る", "role=button の押す物", morning_no_button.replace("</main>", '<div role="button" tabindex="0">送る</div></main>')),
    ]
    fail = 0
    for want, name, html in cases:
        why = kakutei_check(html)
        ok = (why is not None) == (want == "出る")
        fail += 0 if ok else 1
        print(f"{'✅' if ok else '❌'} {want}（⚠️） K1: {name}｜出た {why or '無し'}")
    # rc の負制御: ⚠️ の紙だけを main に渡しても rc 0（ボタンを持つ紙を ❌ にしない・⚠️ は rc を変えない）
    import tempfile
    import contextlib
    import io
    with tempfile.TemporaryDirectory() as tmp:
        fp = os.path.join(tmp, "答えの紙.html")
        open(fp, "w", encoding="utf-8").write(with_button)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--only", "kakutei", fp])
        ok = rc == 0 and "⚠️" in buf.getvalue()
        fail += 0 if ok else 1
        print(f"{'✅' if ok else '❌'} 通る（rc 0） K1: 自前のボタンの紙を --only kakutei で撃つと ⚠️ を出して rc {rc}")
    return fail


# ---------- 負制御 ----------
def selftest():
    cases = [
        # (文, facts か, 落ちるべきか, 何を見るか)
        ("入金は 7〜9 月が 947 万円、10 月が 655 万円です。", False, True, "帳" + "簿 10002 の形＝数に括弧なし"),
        ("切り抜きの方は録画が実行席に届いていません。", False, True, "帳" + "簿 10003 の形＝言い切りに括弧なし"),
        ("この週は 14 件でした（帳" + "簿 10004）。", False, False, "帳簿 id の括弧で通る"),
        ("この週は 14 件でした（list_line_inquiries 11/09〜11/15）。", False, False, "撃った口の名で通る"),
        ("下書きは 4 本ある（00朝廷/2026-01-01-棚-この紙は無い.md）。", False, True,
         "棚に無い道は通さない（移した・書き間違えた道）"),
        ("下書きは 4 本ある（scripts/gate_demoto.py）。", False, False, "棚に在る道で通る"),
        ("下書きは 4 本ある（scripts/gate_demo…）。", False, False, "末尾 … の道は前方一致で通る"),
        ("下書きは 4 本ある（花子さ" + "んに聞いた）。", False, True, "印の無い括弧は通さない"),
        ("中身は取れなかった（取得不能（共有されていない））。", False, False, "取得不能は通す（X-4 の書き方）"),
        ("11/18（水）12:00〜13:00 に打ち合わせがある。", False, False, "日付と時刻だけは数えない"),
        ("決まりが単純になります。", False, False, "数も言い切りも無い文は数えない"),
        ("道具: scripts/kiroku.py", True, False, "facts は括弧の外の道で通る"),
        ("会員の状態の一覧: 田中" + "様は expired・残り -1 日", True, True, "facts でも印が無ければ落とす"),
        ("Bトークで聞いた返事が来ていない（会話 7ada4c48 seq 13）。", False, False, "会話の id と seq で通る"),
        ("台本は scripts/kiroku.py にあり 3 本です。", False, False, "本文で名指した棚の道で通る"),
        ("評定は週 1 回の会で、q3 は h2 と同じ根です。", False, False, "件の鍵と週 1 回は数えない"),
        ("カレンダーに 12:00 の予定が無い（カレンダーで見た）。", False, True, "口の名の無い『見た』は通さない"),
        ("日付を 1 日でも早く取る。", False, False, "『1 日でも』の言い回しは数えない"),
    ]
    fail = 0
    for s, facts, should_fail, what in cases:
        got = judge(s, facts) is not None
        mark = "✅" if got == should_fail else "❌"
        if got != should_fail:
            fail += 1
        print(f"{mark} {'落ちる' if should_fail else '通る'}: {what}｜{s}")
    # 紙ごとの負制御: html の件と md の決裁待ちの材料を、括弧の有る物と無い物で 1 枚ずつ
    html_bad = '{ id:"x1", what:"返事は届いていません。", rec:"A。", facts:["箱が 3 つ"] },'
    html_ok = ('{ id:"x1", what:"返事は届いていません（search_emails 11/17）。", rec:"A。",'
               ' facts:["門が 3 つ（scripts/kiroku.py）"] },')
    md_bad = "---\n手番: 主君｜x｜🔬 y\n---\n## 決裁待ちの材料\n- **問い**: 3 行を止めるか\n- 推奨: 7 行は破られた。\n- 選択肢: A 3 つ\n"
    md_ok = "---\n手番: 主君｜x｜🔬 y\n---\n## 決裁待ちの材料\n- 推奨: 7 行は破られた（帳" + "簿 10005）。\n- 選択肢: A 3 つ\n"
    md_other = "---\n手番: 孔明｜x\n---\n## 決裁待ちの材料\n- 推奨: 7 行は破られた。\n"
    for name, rows, want in (("html 括弧なし", items_of_html(html_bad), 2), ("html 括弧あり", items_of_html(html_ok), 0),
                             ("md 括弧なし", items_of_md(md_bad), 1), ("md 括弧あり", items_of_md(md_ok), 0),
                             ("md 手番が主君でない", items_of_md(md_other), 0)):
        n = sum(1 for _, _, s, f in rows if judge(s, f))
        ok = n == want
        fail += 0 if ok else 1
        print(f"{'✅' if ok else '❌'} {name}: 落ちた文 {n}（期待 {want}）")
    # 墓標へ移った箱の道（箱 n=6740）: 一時の棚に 09アーカイブ/案件/<箱>/ だけを置き、08プロジェクト/<箱>/ の道で引く
    import tempfile
    global HONJIN, ROOT
    keep = (HONJIN, ROOT)
    with tempfile.TemporaryDirectory() as tmp:
        box = "2000-01-01-棚-検体の閉じた箱"
        os.makedirs(os.path.join(tmp, "09アーカイブ", "案件", box, "一次資料"))
        open(os.path.join(tmp, "09アーカイブ", "案件", box, "一次資料", "検体.md"), "w", encoding="utf-8").write("検体\n")
        os.makedirs(os.path.join(tmp, "08プロジェクト"))
        HONJIN = ROOT = tmp
        try:
            for s, should_fail, what in (
                    (f"下書きは 4 本ある（08プロジェクト/{box}/一次資料/検体.md）。", False, "墓標へ移った箱の道は通る"),
                    ("下書きは 4 本ある（08プロジェクト/2000-01-01-棚-どこにも無い箱/一次資料/検体.md）。", True,
                     "どちらにも無い箱の道は落ちる"),
                    (f"下書きは 4 本ある（09アーカイブ/案件/{box}/一次資料/無い紙.md）。", True, "墓標の中でも無い紙は落ちる")):
                got = judge(s) is not None
                fail += 0 if got == should_fail else 1
                print(f"{'✅' if got == should_fail else '❌'} {'落ちる' if should_fail else '通る'}: {what}｜{s}")
        finally:
            HONJIN, ROOT = keep
    print("--- 出す前の門 6 つ ---")
    fail += mon_selftest()
    print("--- 確定の合図の門 ---")
    fail += kakutei_selftest()
    print(f"selftest: {'緑' if not fail else f'赤 {fail} 件'}")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
