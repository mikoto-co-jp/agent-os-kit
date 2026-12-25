#!/bin/bash
# make-kit.sh — 生きている棚から「器だけ」を切り出す 1 本（AOS設置が撃つ）。
#
# 🔑 何を配るか: 地図（CLAUDE.md）・規則の紙 3 枚（.claude/rules/・固有値は {名前} の穴）・空の箱（.gitkeep。README を置いた 3 箱だけ .gitkeep なし）・
#   道具（scripts/kit/scripts/ に固定した写し＝kiroku.py ほか 4 本・make-kit.sh・git-hooks/・kit-ingest/・sms/）・.gitignore・docs/SCOPE_PROGRESS.md の芯 1 枚。**中身は 1 行も入れない**（決まり「社内の判断を配る物に写さない」）。
#   🔑 配る版は棚から切り離して固定してある（2026-10-13 主君「弊社は弊社なりの進化を遂げているんで、配布用のキットと常に同期させる必要はない」）。
#      棚の scripts/ をいくら直しても配る版には流れない。配る版を新しくするのは、主君が決めて scripts/kit/ を直したときだけ。
#   docs/SCOPE_PROGRESS.md は「9 節の見出しと『まだ作られていません』の 1 行」だけの芯を入れる（⛔ 空の紙にしない＝「全体像」と名乗って何も言わない紙は嘘になる）。
#   中身は生成器が最初に撃たれたとき（`python3 scripts/build_scope_progress.py`）にまるごと書き直す。
#   ⛔ docs/定期便-手順/ は配らない（2026-09-20 主君裁定「便という種類をやめて席に一本化する」で箱ごと畳んだ。
#      中身＝全体像の作り方は セカンドブレイン設置の「終わったら」の節と 孔明の起動の手へ、走った記録の書き方は メモリシステム「記録は、どこに書くか」へ継いだ）。
# 🔑 雛形の置き場: scripts/kit/（規則の紙・地図・道具の写し。固有値・件数・日付つきの社内事故を抜いた物）。雛形も出力に入れる（建てた棚が自分で門を撃ち、次の棚を切り出せる）。
#   棚の紙や道具と揃っているかは照合しない（--drift は 2026-10-13 に退役。互換のため撃っても何もせず exit 0）。
#
# 使い方:
#   bash scripts/make-kit.sh <出力先>                       出力先は空か存在しない dir。門（固有値 0 件）を通れば exit 0
#   bash scripts/make-kit.sh --fill <棚> 名前=… 呼ばれ方=… 事業名=… 棚の名前=… 棚の置き場=… "git remote=…"
#                                                          雛形の {名前} を埋める（冪等。無い穴は何もしない。埋めない穴は残る）
#                                                          ⛔ 埋めるのは「その人の棚の紙」だけ。**どの深さの** scripts/・.git/ にも触れない（道具自身と scripts/kit/ の雛形の写し）
#                                                             （触れると次の切り出しと --selftest の門が固有値で落ちる＝2026-09-20 の通しの試験の節）
#                                                          🔑 撃つ所は一番上（本陣の形なら本陣・上げる前なら棚）。本陣で撃つと中の OS の紙まで埋まり、中の OS の scripts/ は残る
#   bash scripts/make-kit.sh --drift                        退役（配る版は棚から切り離した。撃っても照合せず exit 0）
#   bash scripts/make-kit.sh --numbers <道…>                 配る物が指す X-n・H-n・§n が雛形の規矩に実在するか（exit 0/1）
#                                                          dir は .md だけを舐める。道具（.sh・.py）は道を 1 本ずつ名指しすれば読む
#   bash scripts/make-kit.sh --selftest                     空の一時 git リポに切り出して門を全部撃つ。exit 0＝合格／1＝壊れている／3＝負制御が落ちなかった
#                                                          ffprobe が無い機体では 4-2（引き上げの門の selftest）だけ ⏭ で飛ばす（初日に動画は無い。飛ばした事実は 1 行出す）
#
# ⚠️ bash 3.2（macOS 既定）は "$f（" の全角を変数名に取り込む。日本語の前の変数は必ず ${f} で囲む
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KIT="$ROOT/scripts/kit"
GATE="$ROOT/scripts/check-distributable.sh"

# ============================== 配る物（固定リスト。`scripts/*` を舐めない）==============================
# 当社固有の生成器（course/・register/・経理/・mirror_*.py・build_distribution_ledgers.py ほか）は入れない。足すならここに 1 行
KIT_TOOLS="kiroku.py build_scope_progress.py build_agent_aliases.py check-distributable.sh make-kit.sh honjin.py honjin_boxes.py box_store.py test_honjin_boxes.py test_build_scope_progress_kigen.py test_build_scope_progress_bin.py test_build_scope_progress_runname.py test_build_scope_progress_resume.py test_build_scope_progress_local.py test_build_scope_progress_council.py test_kiroku_kit.py test_kiroku_reply_place.py test_hazushita_okiba.py gate_demoto.py mcplib.py _mcp.py"
KIT_HOOKS="pre-commit-secret.sh pre-commit-pii.sh pre-commit-deadpath.sh pre-commit-box.sh pre-commit-box-table.sh"
# 資産の引き上げ席が呼ぶ道具（下の 2 行で合わせて 11 本＝kit-ingest 10 ＋ sms 1。無いとその席は配っても最初の門で止まる）
KIT_INGEST="verify_complete.py verify_pages.py fetch_one.py transcribe_loop.py drive_put.py build_ledger.py manifest_add.py inventory_youtube.py verify_cards.py gate.py"
KIT_SMS="read_code.sh"
KIT_BOXES="00朝廷 01商品資産 02マーケティング資産 03セールス資産 04オペレーション資産 05バックオフィス資産 06エージェント資産 06エージェント資産/_便 06エージェント資産/_孔明起動 07学習資産 08プロジェクト
09アーカイブ/案件 09アーカイブ/裁定 コンテクスト銀行 10私用 11一時ファイル"
# ==================================================================================================

die() { echo "🚨 $*" >&2; exit "${2:-1}"; }

# ---------- 時計の門: 配る紙で scheduler が既定として出てこないか ----------
# 🔑 時計は routine（初伝から使える）が既定。scheduler は皆伝向けの選択肢（主君裁定 2026-09-30）。
#   紙（scripts/ の道具を除く）で scheduler に触れてよいのは ①`seki` の規則（記録の語で時計の種類ではない）②「皆伝」の 1 行 だけ。
#   それ以外に 1 行でも出たら初伝の会員の機体に無い物を指す ⇒ exit 1。皆伝の行が 2 行以上でも落とす
clock_gate() {
  local hits bad jin
  hits=$(cd "$1" && grep -rn scheduler . --exclude-dir=scripts 2>/dev/null)
  bad=$(printf '%s\n' "$hits" | grep -v -e '^$' -e 'seki' -e '皆伝' || true)
  jin=$(printf '%s\n' "$hits" | grep -v 'seki' | grep -c '皆伝' || true)
  if [ -n "$bad" ] || [ "${jin:-0}" -gt 1 ]; then
    echo "❌ 時計の門: scheduler が既定として出ている（seki の規則と皆伝の 1 行だけ許す・皆伝 ${jin:-0} 行）"; [ -n "$bad" ] && printf '%s\n' "$bad" | command cut -c1-160 | sed 's/^/   /'
    return 1
  fi
  echo "✅ 時計の門: scheduler は seki の規則と皆伝の 1 行だけ（皆伝 ${jin:-0} 行）"
}

# ---------- 秘密の門の双子: 器の写しが棚の門と 1 バイトも違わず・両方の --selftest が通るか ----------
# 🔑 配る版は棚から切り離して固定（2026-10-13）だが、秘密の門（pre-commit-secret.sh）だけは棚の門と器の写しを同じ中身に保つ。
#   正本は scripts/kit/scripts/git-hooks/pre-commit-secret.sh。器の提供元の棚では棚の門がそこへの別名、切り出した器では両方がその写し。
#   出所: 2026-11-26 会員からの直しの提案（器の入れ替えで手元の門が古い型の門に戻り、門の --selftest はどこからも撃たれていなかった）
#   ⚠️ --selftest を持たない古い門は引数を見ずに台の紙だけ当てて 0 で終わる＝終了の番号だけでなく ✅ の行を見る
secret_twin() {
  local live="$1" copy="$2" n g out
  { [ -f "$live" ] && [ -f "$copy" ]; } || { echo "❌ 秘密の門の双子: 紙が無い（${live} / ${copy}）"; return 1; }
  if ! cmp -s "$live" "$copy"; then
    n=$(diff "$live" "$copy" | grep -c '^[<>]')
    echo "❌ 秘密の門の双子: 器の写しが棚の門と違う（差 ${n} 行）: diff ${live} ${copy}"; return 1
  fi
  for g in "$live" "$copy"; do
    out=$(sh "$g" --selftest 2>&1); n=$?
    { [ "$n" = 0 ] && printf '%s\n' "$out" | grep -q '^✅ selftest:'; } || { printf '%s\n' "$out" | tail -3; echo "❌ 秘密の門の双子: ${g} の --selftest が通らない（終了 ${n}・古い門か型が死んでいる）"; return 1; }
  done
  echo "✅ 秘密の門の双子: 器の写しと棚の門は差 0 行・両方の --selftest が通った"
}

# ---------- --drift: 雛形の骨が生きている紙と一致するか ----------
drift() {
  echo "ℹ️ drift: 退役（2026-10-13）。配る版は scripts/kit/ に固定してあり、棚の紙・道具とは照合しない"
  return 0
}

# ---------- --fill: {名前} を埋める（冪等） ----------
# ⛔ scripts/ 配下は埋めない: 道具のコメントに書かれた {名前} と scripts/kit/ の雛形の写しは「穴のまま」が正しい
#   （埋めると check-distributable が固有値と数え、建てた棚の --selftest と次の切り出しが落ちる）。飛ばした事実は 1 行出す
# 🔑 飛ばすのは**どの深さの** scripts/・.git/ も（2026-11-10 会員の報告）。一番上だけを飛ばすと、本陣の形（規則の紙が一番上・
#   道具と雛形の写しが一段下の中の OS）で一番上から撃ったとき、中の OS の scripts/kit/ の雛形まで埋まった
fill() {
  local out="$1"; shift
  [ -d "$out" ] || die "棚が無い: $out" 2
  python3 - "$out" "$@" <<'PY'
import os, sys
out, pairs = sys.argv[1], sys.argv[2:]
rep = {}
for p in pairs:
    k, _, v = p.partition("=")
    if not k or not v: sys.exit(f"🚨 --fill の書式は キー=値: {p!r}")
    rep["{" + k + "}"] = v
n = 0
SKIP_DIRS = (".git", "scripts")
for d, ds, fs in os.walk(out):
    for sd in SKIP_DIRS:   # どの深さでも飛ばす（一番上だけではない）
        if sd in ds: ds.remove(sd); print(f"  \u23ed {os.path.relpath(os.path.join(d, sd), out)}/ は埋めない（{'道具と雛形の写し' if sd == 'scripts' else 'git の中身'}）")
    for f in fs:
        p = os.path.join(d, f)
        if not f.endswith((".md", ".sh", ".py", ".gitignore")) and f != ".gitignore": continue
        s = open(p, encoding="utf-8").read(); t = s
        for k, v in rep.items(): t = t.replace(k, v)
        if t != s: open(p, "w", encoding="utf-8").write(t); n += 1; print(f"  ~ {os.path.relpath(p, out)}")
print(f"== fill: {n} 本を埋めた（{', '.join(rep)}）")
PY
}

# ---------- 切り出し ----------
cut() {
  local OUT="$1"
  [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ] && die "出力先が空でない: $OUT" 2
  mkdir -p "$OUT" || exit 2
  cd "$ROOT" || exit 2
  copy() { mkdir -p "$OUT/$(dirname "$2")"; cp "$1" "$OUT/$2"; echo "  + ${2}"; }
  # maybe_copy <元> <先> … 固有値 0 件の物だけ配る。1 件でもあれば配らず落とす（⛔ 黙って落とさない）
  maybe_copy() {
    local h; h=$(bash "$GATE" "$1" 2>/dev/null | sed -n 's/^-- 合計 \([0-9]*\) 件$/\1/p')
    if [ "${h:-0}" != "0" ]; then echo "  🚨 ${1}（固有値 ${h} 件・配らない）"; return 1; else copy "$1" "$2"; fi
  }
  echo "== make-kit: $ROOT → $OUT"
  local rc=0 f b
  # 1) 雛形（地図・規則 3 枚・全体像の芯 1 枚・箱の README 3 枚）
  # ⛔ __pycache__/・*.pyc は拾わない（道具を 1 度 import すると生まれ、中の機体の道を門が固有値と数えて切り出しが落ちる・箱 n=5093）
  for f in $(cd "$KIT" && find . -type f -not -name '.DS_Store' -not -path '*/__pycache__/*' -not -name '*.pyc' | sed 's#^\./##' | sort); do
    # scripts/皆伝/ は皆伝の機体にだけ置く道具（席ごとの作業場所）＝器の写し（scripts/kit/）にだけ入れ、置くのは honjin.py kaiden
    case "$f" in scripts/皆伝/*) maybe_copy "scripts/kit/$f" "scripts/kit/$f" || rc=1; continue;; esac
    maybe_copy "scripts/kit/$f" "$f" || rc=1
    copy "scripts/kit/$f" "scripts/kit/$f"        # 雛形も配る＝建てた棚が自分で --selftest を撃て、次の棚を切り出せる
  done
  # 2) 道具は 1) で雛形の写し（scripts/kit/scripts/）から配った。⛔ 棚の scripts/ からは写さない（2026-10-13 に切り離した）。ここでは揃っているかだけ見る
  for b in $KIT_TOOLS; do [ -f "$OUT/scripts/$b" ] || { echo "  🚨 scripts/${b} が器に無い（scripts/kit/scripts/ に写しが無い）"; rc=1; }; done
  for b in $KIT_HOOKS; do [ -f "$OUT/scripts/git-hooks/$b" ] || { echo "  🚨 scripts/git-hooks/${b} が器に無い"; rc=1; }; done
  for b in $KIT_INGEST; do [ -f "$OUT/scripts/kit-ingest/$b" ] || { echo "  🚨 scripts/kit-ingest/${b} が器に無い"; rc=1; }; done
  for b in $KIT_SMS; do [ -f "$OUT/scripts/sms/$b" ] || { echo "  🚨 scripts/sms/${b} が器に無い"; rc=1; }; done
  # pre-commit の親は書き下ろす（生きている方は当社固有の門を 1 本余分に撃つため）
  cat > "$OUT/scripts/git-hooks/pre-commit" <<'SH'
#!/bin/sh
# pre-commit（配線: git config core.hooksPath scripts/git-hooks）
# 4 本を順に撃ち、続けて会員の門（scripts/local/git-hooks/*.sh）を撃つ。1 本でも落ちたら commit しない。強行は --no-verify
#   秘密（鍵・接続文字列）／PII（口座・カード・個人番号）／死んだ参照（改訂される紙が指す実在しないパス）／箱（08プロジェクト/ の status.md が語彙表に合うか）
D=$(dirname "$0"); FAIL=0
for h in pre-commit-secret.sh pre-commit-pii.sh pre-commit-deadpath.sh pre-commit-box.sh; do sh "$D/$h" || FAIL=1; done
# 会員の門の差し込み口: scripts/local/git-hooks/*.sh が在れば名前の順に撃つ（1 本でも落ちたら commit しない）。
#   🔑 器のこのファイルを直さずに自分の門を足す口（scripts/local は会員の物＝取り込みで替えない）。無ければ今と同じ
L="$D/../local/git-hooks"
if [ -d "$L" ]; then
  for h in "$L"/*.sh; do
    [ -f "$h" ] || continue
    sh "$h" || { echo "❌ 会員の門で落ちた: scripts/local/git-hooks/$(basename "$h")" >&2; FAIL=1; }
  done
fi
# 箱と受付の正本を会社の表へ移した本陣だけ: 上の門が全部通ってから表へ書く（1 本でも落ちたら表へは出さない）。移していなければ何もしない
[ $FAIL = 0 ] && [ -f "$D/pre-commit-box-table.sh" ] && { sh "$D/pre-commit-box-table.sh" || FAIL=1; }
exit $FAIL
SH
  chmod +x "$OUT"/scripts/git-hooks/* "$OUT"/scripts/*.sh "$OUT"/scripts/sms/*.sh; echo "  + scripts/git-hooks/pre-commit（書き下ろし）"
  # 🔑 書き下ろした pre-commit を器の写し（scripts/kit/scripts/git-hooks/）にも置く＝取り込み（honjin.py update）の 3 方向の元になる。
  #   🩸 2026-12-18（会員の報告）: 写しが無く、会員の pre-commit は直していなくても「元なし」＝器の直しが届かなかった
  if [ -d "$OUT/scripts/kit/scripts/git-hooks" ]; then cp "$OUT/scripts/git-hooks/pre-commit" "$OUT/scripts/kit/scripts/git-hooks/pre-commit"; fi
  # 3) .gitignore
  cat > "$OUT/.gitignore" <<'GI'
# 見せない物。ここに置いた物は git に載らない
10私用/
.env
.env.local
.env*.local
# 途中物。プロジェクトと一緒に消える
**/一時ファイル/
# プロジェクトに属さない途中物
11一時ファイル/
# 生成物。再生成できる
.venv/
node_modules/
__pycache__/
.DS_Store
.obsidian/
GI
  echo "  + .gitignore"
  # 4) 空の箱
  # 雛形が README を置いた箱（06エージェント資産 とその下の 2 箱）は README が git に載せる ⇒ .gitkeep を足さない
  for b in $KIT_BOXES; do
    mkdir -p "$OUT/$b"
    if [ -n "$(ls -A "$OUT/$b" 2>/dev/null)" ]; then echo "  = ${b}/（README 在り・.gitkeep なし）"
    else : > "$OUT/$b/.gitkeep"; echo "  + ${b}/.gitkeep"; fi
  done
  # 5) ⛔ 運用ログ（docs/_Operations-Log.md）は配らない（2026-09-20 主君裁定）。
  #   同じ物を帳簿が持てる（領域＝棚・種別＝判定）。紙は書く人が居なくなると止まり、止まったことに誰も気づかない。
  # 門: 出力の全ファイルに固有値の検査を当てる
  echo "== 門: check-distributable（出力の全ファイル）"
  local files; files=$(find "$OUT" -type f -not -name '.gitkeep' | sort)
  # shellcheck disable=SC2086
  bash "$GATE" $files || rc=1
  echo "== 門: 時計（routine が既定・scheduler は皆伝の 1 行）"
  clock_gate "$OUT" || rc=1
  [ $rc = 0 ] && echo "✅ 器は配れる（固有値 0 件・落とした物 0）" || echo "🚨 配れない（上の 🚨／❌ を直す）"
  return $rc
}

# ---------- --numbers: 配る物が指す番号が雛形の規矩に実在するか ----------
# 🔑 雛形は生きている紙から行を落として番号を振り直してある ⇒ 主君が器から行を落とした後、
#   生きている側の番号で書いた配る紙は、会員の棚では別の行を指す（2026-09-20 に 8 箇所で実際に起きた）。
numbers() {
  [ $# -gt 0 ] || die "--numbers <道…>（ファイルか dir）" 2
  python3 - "$KIT/.claude/rules/規矩.md" "$@" <<'PY'
import os, re, sys
tmpl, targets = sys.argv[1], sys.argv[2:]
ID_RE   = re.compile(r"^\|\s*[*`]*\s*([XH]-\d+'?)\s*[*`]*\s*\|")
HEAD_RE = re.compile(r"^#{1,6}\s+(.*)$")
NUM_RE  = re.compile(r"§?\s?(\d+(?:-[0-9A-Za-z]+)?)")
REF_ID  = re.compile(r"(?<![0-9A-Za-z])([XH]-\d+'?)")
REF_SEC = re.compile(r"§\s?(\d+(?:-[0-9A-Za-z]+)?)")
def parents(n): return {n, n.split("-")[0]} if "-" in n else {n}
def anchors(lines, heads_only):
    ids, secs = set(), set()
    for l in lines:
        m = HEAD_RE.match(l)
        if m:
            for n in NUM_RE.findall(m.group(1)): secs |= parents(n)
        if not heads_only:
            m = ID_RE.match(l)
            if m: ids.add(m.group(1))
    return ids, secs
def read(p): return open(p, encoding="utf-8").read().splitlines()
t_ids, t_secs = anchors(read(tmpl), False)
if not t_ids or not t_secs:
    print(f"🚨 雛形の規矩から番号を拾えなかった: {tmpl}"); sys.exit(1)
# 🔑 README は「器に無い番号」を名前で挙げる説明文なので、検査すると必ず誤検出になる。
#   ⛔ 撃ち方を紙に書くだけでは守られない（次に撃つ席が README を読まずに *.md と撃つ）⇒ 機械で飛ばす。
#   飛ばした事実は必ず 1 行出す（黙って飛ばさない）。飛ばした結果 0 本になったら落ちる（何も検査しないのを成功と呼ばせない）。
SKIP = ("README.md",)
# 🔑 道具（.sh・.py）も読む。名指しでも、dir の中でも（2026-11-21 孔明 K-1: dir では .md しか読まず、器の道具の 9 か所の番号の指しが名指ししないと当たらなかった）。
#   道具の注釈で別の紙の節を指すときは番号でなく名で書く（「全体像の『便』の節」）。selftest がわざと持つ検体の行は下の印で外す。
#   道具の注釈には見出しが無い＝自分の見出しで § を解決しない（# の注釈を見出しと読まない）。負制御は --selftest の 8 段の H。
TOOL = (".sh", ".py")
# 🔑 検体の印（2026-11-21 孔明 裁定 A）: 道具の selftest がわざと持つ「雛形に無い番号」（X-99・§98-7）の行は、行に印 〔番号の検体〕 を付けたときだけ数えない。
#   ⛔ 印が効くのは道具（.sh・.py）の、印の付いたその行だけ。印の無い行の同じ番号は今までどおり落ちる。.md（配る紙）には効かない＝紙は言葉に開いて揃える。
#   数えなかった行の数は必ず 1 行出す（黙って飛ばさない）。負制御は --selftest の 8 段の G。
MARK = "\u3014番号の検体\u3015"
files, skipped = [], []
for t in targets:
    if os.path.isdir(t):
        for d, _, fs in os.walk(t):
            if "/.git" in d or d.endswith("/.git"): continue
            for f in fs:
                if f.endswith(TOOL): files.append(os.path.join(d, f)); continue
                if not f.endswith(".md"): continue
                (skipped if f in SKIP else files).append(os.path.join(d, f))
    elif t.endswith(".md"):
        (skipped if os.path.basename(t) in SKIP else files).append(t)
    elif t.endswith(TOOL):
        files.append(t)
    else:
        print(f"\u23ed {t}: .md・.sh・.py でないので検査しない")
files.sort()
for q in sorted(skipped):
    print(f"\u23ed {q}: README は説明文（器に無い番号を名前で挙げる紙）なので検査しない")
if not files:
    print("\U0001f6a8 番号: 検査する紙が 0 本だった（README だけを渡していないか）"); sys.exit(1)
bad = 0
for p in files:
    lines = read(p)
    _, own = (set(), set()) if p.endswith(TOOL) else anchors(lines, True)   # § は自分の節への参照にも使われる ⇒ 自分の見出しでも解決してよい（道具は見出しを持たない）
    marked = 0
    for i, l in enumerate(lines, 1):
        if p.endswith(TOOL) and MARK in l:
            marked += 1; continue
        for r in REF_ID.findall(l):
            if r not in t_ids:
                bad += 1; print(f"❌ {p}:{i}: 規矩 {r} は器の雛形に無い（雛形に在るのは {' '.join(sorted(t_ids))}）")
        for r in REF_SEC.findall(l):
            if r not in t_secs and r not in own:
                bad += 1; print(f"❌ {p}:{i}: §{r} はこの紙にも器の雛形の規矩にも無い")
    if marked:
        print(f"\u23ed {p}: 検体の印 {MARK} の付いた行 {marked} 行は数えない（印の無い行は数える）")
print(f"✅ 番号: 配る物 {len(files)} 本が指す X-n・H-n・§n は全部、器の雛形の側に在る" if bad == 0
      else f"🚨 番号: {bad} 箇所が雛形に無い行を指している（配ると会員の棚で別の行を指す）")
sys.exit(1 if bad else 0)
PY
}

# ---------- --selftest ----------
selftest() {
  local t; t=$(mktemp -d) || exit 2
  local kit="$t/kit"
  step() { echo "🔬 $*"; }
  step "1 素の切り出し"; bash "$0" "$kit" > "$t/cut.log" 2>&1 || { cat "$t/cut.log"; die "selftest: 切り出しが exit 0 にならない"; }
  step "1-1 道具を import して __pycache__ ができた写しでも切り出しが通る（.pyc を配らない・負制御こみ）"
  local kp="$t/kit-pyc"; cp -R "$kit" "$kp" || die "selftest: 器の写しが作れない"
  ( cd "$kp/scripts/kit/scripts/kit-ingest" && python3 -c 'import verify_complete' ) || die "selftest: kit-ingest/verify_complete を import できない"
  mkdir -p "$kp/scripts/kit/scripts/__pycache__" && printf '%s\n' "$HOME/検体の機体の道" > "$kp/scripts/kit/scripts/__pycache__/検体.cpython-0.pyc"
  bash "$GATE" "$kp/scripts/kit/scripts/__pycache__/検体.cpython-0.pyc" > /dev/null 2>&1 && die "selftest: 機体の道を入れた .pyc を門が数えない（1-1 の負制御が組めない）"
  # 🐧 ホームの道は機体の OS を問わず数える＝この機体の $HOME に頼らず、Mac・Linux・root の 3 つの形を 1 本ずつ門に当てる（どの機体で撃っても同じ負制御）
  local hp; for hp in Users/検体 home/検体 root; do
    printf '%s\n' "/$hp/検体の道" > "$t/home-path.md"
    bash "$GATE" "$t/home-path.md" > /dev/null 2>&1 && die "selftest: ホームの道 /${hp}/ を入れた行を門が数えない（1-1 の負制御）"
  done
  printf '%s\n' "/homepage/検体" > "$t/home-path.md"
  bash "$GATE" "$t/home-path.md" > /dev/null 2>&1 || die "selftest: ホームの道でない /homepage/ を門が数えた（陰性の対照）"
  bash "$kp/scripts/make-kit.sh" "$t/kit-pyc-out" > "$t/cut-pyc.log" 2>&1 || { cat "$t/cut-pyc.log"; die "selftest: __pycache__ の在る写しから切り出すと落ちる（.pyc を拾った）"; }
  [ -z "$(find "$t/kit-pyc-out" \( -name '__pycache__' -o -name '*.pyc' \) -print)" ] || die "selftest: 切り出した器に __pycache__ か .pyc が入った"
  step "3 fill（{名前} を埋める・冪等・scripts/ には触れない）"
  ( cd "$kit" && find scripts -type f -exec shasum {} + | sort ) > "$t/scripts.before"
  bash "$0" --fill "$kit" 名前=検体 呼ばれ方=主君 事業名=検体商店 棚の名前=検体の棚 棚の置き場="$kit" "git remote=検体remote" > /dev/null || die "selftest: fill が落ちた"
  grep -rlE '\{(名前|呼ばれ方|事業名|棚の名前|棚の置き場|git remote)\}' "$kit" --include='*.md' --exclude-dir=scripts && die "selftest: fill の後に穴が残った"
  grep -qrl '{名前}' "$kit/scripts/kit/.claude/rules" || die "selftest: fill が scripts/kit/ の雛形の写しまで埋めた（次の切り出しが固有値で落ちる）"
  ( cd "$kit" && find scripts -type f -exec shasum {} + | sort ) > "$t/scripts.after"
  cmp -s "$t/scripts.before" "$t/scripts.after" || { diff "$t/scripts.before" "$t/scripts.after"; die "selftest: fill が scripts/ 配下（道具）を書き換えた"; }
  bash "$0" --fill "$kit" 名前=検体 > /dev/null || die "selftest: fill を 2 回撃つと落ちる（冪等でない）"
  step "4 空の git リポで道具が走る"
  ( cd "$kit" && git init -q && git config core.hooksPath scripts/git-hooks ) || die "selftest: git init"
  mkdir -p "$t/sched"
  ( cd "$kit" && SCHEDULER_DIR="$t/sched" ROUTINE_DIR="$t/sched" python3 scripts/build_scope_progress.py 2> "$t/gen.err" ) || { cat "$t/gen.err"; die "selftest: build_scope_progress.py が落ちた"; }
  [ -s "$kit/docs/SCOPE_PROGRESS.md" ] || die "selftest: docs/SCOPE_PROGRESS.md が書かれていない"
  # ⏳ 全体像の期限の節（金庫の鍵）: 検体 2 件で近い順・🔴／一覧なしは「取得不能」／15 日先に印なし／期限の無い項目は出ない／棚の差分の節の後ろ（陰性対照つき）
  python3 "$kit/scripts/test_build_scope_progress_kigen.py" > "$t/kigen.log" 2>&1 || { cat "$t/kigen.log"; die "selftest: 期限の節の試し（test_build_scope_progress_kigen.py）が赤"; }
  echo "🔬 selftest: ✅ 全体像の期限の節は検体で近い順・🔴 を付け、一覧なしは「取得不能」と出す"
  # ⏱ 全体像の Routine の節（便）の数え方: fail は error／timeout だけ・窓の便名を括弧の頭の英語名と routine の name でも引く・check だけ／未発火は実行未記録と別の欄（陰性対照つき）
  python3 "$kit/scripts/test_build_scope_progress_bin.py" > "$t/bin.log" 2>&1 || { cat "$t/bin.log"; die "selftest: 便の数え方の試し（test_build_scope_progress_bin.py）が赤"; }
  echo "🔬 selftest: ✅ Routine の節の便は落ちた周だけ fail・英語名と name で窓を引き・席が立たない便を別の欄に出す"
  # 🕘 実行の列の窓の読み方: 括弧の外の英語の語で面の英語名の便を引く（2 本の便に出る語・括弧の途中では引かない）・+0900 と Z を同じ時差で並べる（箱 n=6349）
  python3 "$kit/scripts/test_build_scope_progress_runname.py" > "$t/runname.log" 2>&1 || { cat "$t/runname.log"; die "selftest: 窓の便名と時差の試し（test_build_scope_progress_runname.py）が赤"; }
  echo "🔬 selftest: ✅ 窓の便名を括弧の外の英語名でも引き、+0900 と Z を同じ時差で並べる"
  # 🔁 再開の合図: 1 枚物の墓標（09アーカイブ/案件/<箱>.md）の resume も読む・名前は .md 無し・空の物と墓標でない物は出ない（箱 n=6871）
  python3 "$kit/scripts/test_build_scope_progress_resume.py" > "$t/resume.log" 2>&1 || { cat "$t/resume.log"; die "selftest: 再開の合図の試し（test_build_scope_progress_resume.py）が赤"; }
  echo "🔬 selftest: ✅ 再開の合図はフォルダと 1 枚物の墓標の resume を読み、空の物・墓標でない物は出さない"
  # 🔌 会員の差し込み口（scripts/local/build_scope_progress_local.py）: 無ければ何も替えない・表の 4 つだけ差し替える・壊れた物は落ちる（箱 n=6875）・runs_dirs で窓を 1 か所にでき、置き場の外を指せば落ちる（箱 n=6886）
  python3 "$kit/scripts/test_build_scope_progress_local.py" > "$t/local.log" 2>&1 || { cat "$t/local.log"; die "selftest: 会員の差し込み口の試し（test_build_scope_progress_local.py）が赤"; }
  # ⚖️ 裁定表の節: 席・CTO・他の箱・先方 の紙は差し戻しに数えず「ほかの人の番」に出す（箱 n=7629）
  python3 "$kit/scripts/test_build_scope_progress_council.py" > "$t/council.log" 2>&1 || { cat "$t/council.log"; die "selftest: 差し戻しとほかの人の番の試し（test_build_scope_progress_council.py）が赤"; }
  echo "🔬 selftest: ✅ 全体像の生成器は scripts/local の読み方を表の 4 つだけ差し替え（runs_dirs で便の実行の窓を絞れ、置き場の外は落ちる）、壊れた物・表に無い関数で落ちる（無ければ今のまま）"
  # ⏰ 便の台帳の道具: 8 段（H＝cron のずれを --drift が出し、--fix-cron が cron の欄だけ直す・ずれ 0 と欄に改行の在る台帳は書かない・箱 n=6877）
  python3 "$kit/scripts/build_agent_aliases.py" --selftest > "$t/aliases.log" 2>&1 || { cat "$t/aliases.log"; die "selftest: 便の台帳の道具の試し（build_agent_aliases.py --selftest）が赤"; }
  echo "🔬 selftest: ✅ 便の台帳の道具は 8 段（cron のずれを数え、cron の欄だけを直す）"
  # 🗝 kiroku.py: kotae を箱の slug でも結ぶ・主君の手番の頭 決める:／やる:／見る:（会員の頼みの対照 4 つ・2026-12-18）
  python3 "$kit/scripts/test_kiroku_kit.py" > "$t/kiroku-kit.log" 2>&1 || { cat "$t/kiroku-kit.log"; die "selftest: kiroku.py の slug の結び方と頭の門の試し（test_kiroku_kit.py）が赤"; }
  python3 "$kit/scripts/test_kiroku_reply_place.py" > "$t/kiroku-reply.log" 2>&1 || { cat "$t/kiroku-reply.log"; die "selftest: kiroku.py の任意の鍵 返事の場所 の試し（test_kiroku_reply_place.py）が赤"; }
  echo "🔬 selftest: ✅ kotae が箱の slug でも結び（前方一致・焼き先・日付の陰性こみ）・頭の無い主君の手番を新しい箱だけ赤にする"
  # 📑 出どころの門（孔明が答えの紙を出す前に撃つ）: 器の中で selftest が緑（墓標へ移った箱の道は通る・どちらにも無い道は落ちる を含む・箱 n=6740）
  ( cd "$kit" && python3 -I scripts/gate_demoto.py --selftest > "$t/demoto.log" 2>&1 ) || { cat "$t/demoto.log"; die "selftest: 器の中で出どころの門（gate_demoto.py）の selftest が赤"; }
  grep -q '09アーカイブ/案件/' "$kit/scripts/gate_demoto.py" || die "selftest: 器の gate_demoto.py が墓標（09アーカイブ/案件/）を引かない"
  echo "🔬 selftest: ✅ 器の中で出どころの門の selftest が緑（墓標へ移った箱の道も引く）"
  ( cd "$kit" && python3 scripts/kiroku.py box --slug 2000-01-01-検体 --title 検体 --state 起案 --owner AOS設置 --absorb なし > /dev/null ) || die "selftest: kiroku.py box が落ちた"
  ( cd "$kit" && python3 scripts/kiroku.py --check 08プロジェクト > /dev/null ) || die "selftest: kiroku.py --check が正しい箱で落ちる"
  step "4-0 箱と受付を会社の表へ移す道具と保存の門（偽の口・移さない／落ちる／一巡／2 台／戻す）"
  python3 "$kit/scripts/test_honjin_boxes.py" > "$t/boxes.log" 2>&1 || { cat "$t/boxes.log"; die "selftest: 箱と受付を会社の表へ移す道具の試し（test_honjin_boxes.py）が落ちた"; }
  step "4-1 routine だけの機体（~/.claude/scheduler/ が無く ~/.claude/routine/ だけ）で生成器 2 本が走る（負制御こみ）"
  # 🔑 ストアの routine で時計を回す会員の機体の形。HOME を一時 dir に向けて、この機体の控えを読まない（⛔ 本物の時計に触れない）
  local kr="$t/kit-r"; cp -R "$kit" "$kr" || die "selftest: 器の写しが作れない"
  mkdir -p "$t/home0" "$t/home/.claude/routine"
  # 負制御: 時計の控えが両方無い → build_agent_aliases は取得不能で 2（0 件として台帳を「消えた」に書き換えない）
  # ⚠️ 台帳を書くのは --write だけ（引数なしは読むだけ＝selftest E）。ここは書き戻しの口を試すので --write で撃つ
  ( cd "$kr" && env -u SCHEDULER_STATE -u SCHEDULER_DIR -u ROUTINE_DIR HOME="$t/home0" python3 scripts/build_agent_aliases.py --write > "$t/al0.out" 2>&1 )
  if [ $? -ne 2 ]; then cat "$t/al0.out"; echo "🚨 selftest: 時計の控えが無いのに build_agent_aliases.py が 2 で落ちない（取得不能が 0 件に化ける）"; rm -rf "$t"; exit 3; fi
  ( cd "$kr" && env -u SCHEDULER_STATE -u SCHEDULER_DIR -u ROUTINE_DIR HOME="$t/home0" python3 scripts/build_scope_progress.py --out "$t/sp0.md" 2> /dev/null ) || die "selftest: 控えが無いと build_scope_progress.py が落ちる"
  grep -q '検体の便' "$t/sp0.md" && { echo "🚨 selftest: routine の控えが無いのに Routine の節に検体の便が出た（どこか別の控えを読んでいる）"; rm -rf "$t"; exit 3; }
  # 陽性対照: routines.json と runs.log だけを置く
  printf '%s\n' '{"version":1,"routines":[{"id":"0c0ffee1","name":"kentai","label":"検体の便","cron":"5 6 * * *","paused":false}]}' > "$t/home/.claude/routine/routines.json"
  printf '%s\n' '{"ts":"2000-01-01T06:05:00+09:00","routine_id":"0c0ffee1","trigger":"os","result":"ok"}' > "$t/home/.claude/routine/runs.log"
  ( cd "$kr" && env -u SCHEDULER_STATE -u SCHEDULER_DIR -u ROUTINE_DIR HOME="$t/home" python3 scripts/build_agent_aliases.py --write > "$t/al1.out" 2>&1 ) || { cat "$t/al1.out"; die "selftest: routine だけの機体で build_agent_aliases.py が exit 0 にならない"; }
  grep -q '^0c0ffee1,5 6 \* \* \*,0605,検体の便,' "$kr/06エージェント資産/_台帳-便.csv" || { cat "$kr/06エージェント資産/_台帳-便.csv"; die "selftest: routine の便が _台帳-便.csv に出ない"; }
  ( cd "$kr" && env -u SCHEDULER_STATE -u SCHEDULER_DIR -u ROUTINE_DIR HOME="$t/home" python3 scripts/build_scope_progress.py --out "$t/sp1.md" 2> "$t/sp1.err" ) || { cat "$t/sp1.err"; die "selftest: routine だけの機体で build_scope_progress.py が落ちた"; }
  sed -n '/^## 5\. /,/^## 6\. /p' "$t/sp1.md" | grep -q '| 06:05 | 検体の便 | — | routine | 稼働 | .* ok |' || { sed -n '/^## 5\. /,/^## 6\. /p' "$t/sp1.md"; die "selftest: routine の便が SCOPE_PROGRESS の Routine の節に出ない（か runs.log の最終発火を読まない）"; }
  # 会員の全体像に当社の機体の事情（機体名）を焼かない
  sed -n '/^## 5\. /,/^## 6\. /p' "$t/sp1.md" | grep -qiw 'ami' && { sed -n '/^## 5\. /,/^## 6\. /p' "$t/sp1.md"; die "selftest: Routine の節に当社の機体名が出た（配る生成器に固有の行が焼かれている）"; }
  # 陽性対照: 皆伝の機体（routine に加えて scheduler の控えも在る）では両方の便が合わさって出る＝scheduler の機体を壊していない
  mkdir -p "$t/home/.claude/scheduler"
  printf '%s\n' '{"schedules":[{"id":"5c4ed01e","label":"検体の皆伝便","cron":"30 7 * * *","agent":"検体席","paused":false}]}' > "$t/home/.claude/scheduler/schedules.json"
  printf '%s\n' '{"ts":"2000-01-01T07:30:00+09:00","schedule_id":"5c4ed01e","result":"spawned"}' > "$t/home/.claude/scheduler/fires.log"
  ( cd "$kr" && env -u SCHEDULER_STATE -u SCHEDULER_DIR -u ROUTINE_DIR HOME="$t/home" python3 scripts/build_agent_aliases.py --write > "$t/al2.out" 2>&1 ) || { cat "$t/al2.out"; die "selftest: 両方の控えが在る機体で build_agent_aliases.py が exit 0 にならない"; }
  { grep -q '^0c0ffee1,' "$kr/06エージェント資産/_台帳-便.csv" && grep -q '^5c4ed01e,30 7 \* \* \*,0730,検体の皆伝便,,検体席,稼働,' "$kr/06エージェント資産/_台帳-便.csv"; } || { cat "$kr/06エージェント資産/_台帳-便.csv"; die "selftest: 両方の控えが在る機体で _台帳-便.csv に片方しか出ない"; }
  ( cd "$kr" && env -u SCHEDULER_STATE -u SCHEDULER_DIR -u ROUTINE_DIR HOME="$t/home" python3 scripts/build_scope_progress.py --out "$t/sp2.md" 2> "$t/sp2.err" ) || { cat "$t/sp2.err"; die "selftest: 両方の控えが在る機体で build_scope_progress.py が落ちた"; }
  { sed -n '/^## 5\. /,/^## 6\. /p' "$t/sp2.md" | grep -q '| 06:05 | 検体の便 | — | routine | 稼働 | .* ok |' \
    && sed -n '/^## 5\. /,/^## 6\. /p' "$t/sp2.md" | grep -q '| 07:30 | 検体の皆伝便 | 検体席 | scheduler | 稼働 | .* spawned |'; } || { sed -n '/^## 5\. /,/^## 6\. /p' "$t/sp2.md"; die "selftest: 両方の控えが在る機体で Routine の節に片方しか出ない"; }
  step "4-1b 時計の門（配る紙で scheduler が既定として出てこない・負制御こみ）"
  # 🔑 切り出した直後の紙で撃つ（生成器が書いた全体像は Routine の節の注記で皆伝に触れるので、$kit ではなく素の切り出し）
  local kc="$t/kit-c"; bash "$0" "$kc" > /dev/null 2>&1 || die "selftest: 時計の門の検体が切り出せない"
  clock_gate "$kc" > /dev/null || { clock_gate "$kc"; die "selftest: 切り出した紙に scheduler が既定として出ている"; }
  printf '\n- 便は時計（scheduler か routine）が起こす\n' >> "$kc/06エージェント資産/README.md"
  if clock_gate "$kc" > /dev/null; then echo "🚨 selftest: scheduler を既定として 1 行戻したのに時計の門が通った（門が死んでいる）"; rm -rf "$t"; exit 3; fi
  rm -rf "$kc"
  step "4-2 引き上げの門が器の中で走る（負制御こみ）"
  # 🔑 gate.py --selftest は検体の音声の尺を ffprobe で測る。素の Mac には無い＝初日に動画は無いので、この段だけ ⏭（黙って飛ばさない・道具が器に在ることは下で見る）
  if command -v ffprobe > /dev/null 2>&1; then
    ( cd "$kit" && python3 scripts/kit-ingest/gate.py --selftest > /dev/null 2>&1 ) || die "selftest: kit-ingest/gate.py --selftest が exit 0 にならない" 3
  else
    echo "⏭ ffprobe 無し: 引き上げの門の selftest（gate.py --selftest）は飛ばした。動画を引き上げる日までに ffmpeg を入れれば撃てる"
  fi
  for b in $KIT_INGEST; do
    [ -f "$kit/scripts/kit-ingest/$b" ] || die "selftest: 器に scripts/kit-ingest/${b} が入っていない"
  done
  # ページの面の門は ffprobe が要らない＝毎回撃つ（<body・見える文字・題・拡張子と中身・対応表 の負制御 8 本）
  ( cd "$kit" && python3 scripts/kit-ingest/verify_pages.py --selftest > /dev/null 2>&1 ) || die "selftest: kit-ingest/verify_pages.py --selftest が exit 0 にならない" 3
  # カードの検品は ffprobe が要らない＝毎回撃つ（_ で始まる紙を数えない・壊れたカードは落ちる の両方）
  ( cd "$kit" && python3 scripts/kit-ingest/verify_cards.py --selftest > /dev/null 2>&1 ) || die "selftest: kit-ingest/verify_cards.py --selftest が exit 0 にならない" 3
  # 全数の台帳の生成器（列 12 本・面の台帳の 仕訳しない種類 を数える／列が空なら 0 の負制御こみ）
  ( cd "$kit" && python3 scripts/kit-ingest/build_ledger.py --selftest > /dev/null 2>&1 ) || die "selftest: kit-ingest/build_ledger.py --selftest が exit 0 にならない" 3
  for b in $KIT_SMS; do
    [ -x "$kit/scripts/sms/$b" ] || die "selftest: 器に scripts/sms/${b} が入っていない（か実行できない）"
  done
  step "5 門の正の対照（正しい物を stage して pre-commit が通る）"
  ( cd "$kit" && git add -- CLAUDE.md .gitignore .claude/rules/規矩.md .claude/rules/メモリシステム.md .claude/rules/主君.md docs/SCOPE_PROGRESS.md 08プロジェクト/2000-01-01-検体/status.md \
      && sh scripts/git-hooks/pre-commit ) || die "selftest: 正しい物で pre-commit が落ちる（門が壊れている）"
  step "5-2 秘密の門の双子（器の写しと棚の門の差を数え・両方の --selftest を撃つ）"
  secret_twin "$ROOT/scripts/git-hooks/pre-commit-secret.sh" "$KIT/scripts/git-hooks/pre-commit-secret.sh" || die "selftest: 秘密の門の器の写しが棚の門と違うか、--selftest が通らない" 3
  secret_twin "$kit/scripts/git-hooks/pre-commit-secret.sh" "$kit/scripts/kit/scripts/git-hooks/pre-commit-secret.sh" > /dev/null || die "selftest: 切り出した器の秘密の門と、その中の器の写しが違う" 3
  step "5-3 会員の門の差し込み口（scripts/local/git-hooks/*.sh・無い／rc 0／rc 1）"
  mkdir -p "$kit/scripts/local/git-hooks"
  printf '#!/bin/sh\nexit 0\n' > "$kit/scripts/local/git-hooks/a-通る.sh"
  ( cd "$kit" && sh scripts/git-hooks/pre-commit > /dev/null 2>&1 ) || die "selftest: rc 0 の会員の門 1 本で pre-commit が落ちる"
  printf '#!/bin/sh\nexit 1\n' > "$kit/scripts/local/git-hooks/b-落ちる.sh"
  if ( cd "$kit" && sh scripts/git-hooks/pre-commit > /dev/null 2> "$t/local-hook.err" ); then
    echo "🚨 selftest: rc 1 の会員の門を置いたのに pre-commit が通った（差し込み口が死んでいる）"; rm -rf "$t"; exit 3
  fi
  grep -q 'b-落ちる.sh' "$t/local-hook.err" || die "selftest: 会員の門で落ちたとき、どの .sh で落ちたかを出さない"
  rm -rf "$kit/scripts/local"
  ( cd "$kit" && sh scripts/git-hooks/pre-commit > /dev/null 2>&1 ) || die "selftest: 会員の門を消した後（無い＝今と同じ）に pre-commit が落ちる"
  echo "🔬 selftest: ✅ 会員の門の差し込み口（無い＝今と同じ・rc 0 は通る・rc 1 は落ちてどの .sh かを出す）"
  cmp -s "$kit/scripts/git-hooks/pre-commit" "$kit/scripts/kit/scripts/git-hooks/pre-commit" || die "selftest: 器の写しに書き下ろしの pre-commit が無いか違う（取り込みの 3 方向で元なしになる）"
  step "6 門の負制御 A（語彙外の state で pre-commit が落ちる）"
  mkdir -p "$kit/08プロジェクト/2000-01-02-悪い箱"
  printf -- '---\ntitle: 悪い箱\nstate: 未着手\nowner: x\nask: \nlever: \nuntil: \nresume: \nnext: \nabsorb: x\ndue: \ntmp_ttl: \nupdated: 2000-01-02\n---\n# 悪い箱\n' > "$kit/08プロジェクト/2000-01-02-悪い箱/status.md"
  if ( cd "$kit" && git add -- 08プロジェクト/2000-01-02-悪い箱/status.md && sh scripts/git-hooks/pre-commit > /dev/null 2>&1 ); then
    echo "🚨 selftest: 語彙外の state なのに pre-commit が通った（門が死んでいる）"; rm -rf "$t"; exit 3
  fi
  step "7 門の負制御 B（固有値を入れて check-distributable が落ちる）"
  local bad; bad="/Use""rs/someone/Desk""top/thing"   # 検体はこの道具自身が門に当たらないよう割って作る
  printf '\n- 検体（固有値）: %s\n' "$bad" >> "$kit/CLAUDE.md"
  if bash "$GATE" "$kit/CLAUDE.md" > /dev/null 2>&1; then
    echo "🚨 selftest: 固有値を入れたのに門が通った（門が死んでいる）"; rm -rf "$t"; exit 3
  fi
  step "8 配る物の番号が雛形の規矩に実在する（負制御こみ）"
  numbers "$kit" || die "selftest: 器の中の紙が、雛形の規矩に無い番号を指している"
  mkdir -p "$t/nc"
  printf -- '# 負制御\n\n⛔ X-99 と §98-7 を見よ（雛形に無い番号）\n' > "$t/nc/負制御.md"  # 〔番号の検体〕
  if numbers "$t/nc" > /dev/null 2>&1; then
    echo "🚨 selftest: 雛形に無い番号（X-99・§98-7）を入れたのに番号の門が通った（門が死んでいる）"; rm -rf "$t"; exit 3  # 〔番号の検体〕
  fi
  # 負制御 D: README を飛ばすようにしたせいで、同じ箱の本物の紙のずれを見逃していないか
  mkdir -p "$t/nc2"
  printf -- '# 説明\n\nこの紙は X-99 が器に無いことを説明している\n' > "$t/nc2/README.md"  # 〔番号の検体〕
  printf -- '# 配る紙\n\n⛔ X-99 を見よ\n' > "$t/nc2/配る紙.md"  # 〔番号の検体〕
  # ⛔ 「落ちたか」だけを見てはいけない——README ごと全部飛ばして 0 本になっても落ちるので、区別がつかない。
  #   ⇒ 本物の紙の名前と番号が出力に出ていることを確かめる（🪤 2026-09-20 に実際にこれで素通りした）
  local d_out; d_out=$(numbers "$t/nc2" 2>&1)
  if ! printf '%s' "${d_out}" | grep -q '配る紙\.md:.*X-99'; then  # 〔番号の検体〕
    echo "🚨 selftest: README を飛ばしたせいで、同じ箱の本物の紙の X-99 を見逃した"; echo "${d_out}"; rm -rf "$t"; exit 3  # 〔番号の検体〕
  fi
  # 負制御 F: 名指しの道具（.sh・.py）も読む（雛形に無い番号で落ち・正しい番号と番号なしで通る）
  mkdir -p "$t/nc4"
  printf '#!/bin/bash\n# 検体: 規矩 X-99 と §98-7 を見よ\necho ok\n' > "$t/nc4/負制御.sh"  # 〔番号の検体〕
  printf '# 検体: 規矩 X-99 を見よ\nprint(1)\n' > "$t/nc4/負制御.py"  # 〔番号の検体〕
  printf '#!/bin/bash\n# 規矩 X-1 と §1 を見よ\necho ok\n' > "$t/nc4/正.sh"
  printf 'print(1)\n' > "$t/nc4/正.py"
  local f_out; f_out=$(numbers "$t/nc4/負制御.sh" "$t/nc4/負制御.py" 2>&1) && { echo "🚨 selftest: 雛形に無い番号を入れた .sh・.py が番号の門を通った（道具を読んでいない）"; echo "${f_out}"; rm -rf "$t"; exit 3; }
  { printf '%s' "${f_out}" | grep -q '負制御\.sh:2:.*X-99' && printf '%s' "${f_out}" | grep -q '負制御\.py:1:.*X-99'; } || { echo "🚨 selftest: .sh・.py の負制御が名前と番号つきで出ない"; echo "${f_out}"; rm -rf "$t"; exit 3; }  # 〔番号の検体〕
  numbers "$t/nc4/正.sh" "$t/nc4/正.py" > /dev/null 2>&1 || die "selftest: 正しい番号と番号なしの .sh・.py で番号の門が落ちる"
  # 負制御 G: 検体の印は印の付いたその行だけを外す（印の無い同じ番号は今までどおり落ちる・印だけなら通る・.md には効かない）
  mkdir -p "$t/nc5"
  printf '#!/bin/bash\necho "X-99 §98-7"  # 〔番号の検体〕\n# 規矩 X-99 と §98-7 を見よ\n' > "$t/nc5/印と印なし.sh"  # 〔番号の検体〕
  printf '#!/bin/bash\necho "X-99 §98-7"  # 〔番号の検体〕\n' > "$t/nc5/印だけ.sh"  # 〔番号の検体〕
  printf -- '# 配る紙\n\n⛔ X-99 を見よ  〔番号の検体〕\n' > "$t/nc5/印.md"  # 〔番号の検体〕
  local g_out; g_out=$(numbers "$t/nc5/印と印なし.sh" 2>&1) && { echo "🚨 selftest: 印の無い行の雛形に無い番号が、同じ道具の印の行のせいで通った（印が行を越えて効いている）"; echo "${g_out}"; rm -rf "$t"; exit 3; }
  { printf '%s' "${g_out}" | grep -q '印と印なし\.sh:3:.*X-9' && printf '%s' "${g_out}" | grep -q '印と印なし\.sh:3:.*§98' && ! printf '%s' "${g_out}" | grep -q '印と印なし\.sh:2:'; } || { echo "🚨 selftest: 負制御 G が印の無い 3 行目だけを名前と番号つきで出さない"; echo "${g_out}"; rm -rf "$t"; exit 3; }  # 〔番号の検体〕
  numbers "$t/nc5/印だけ.sh" > /dev/null 2>&1 || die "selftest: 検体の印の付いた行だけの道具で番号の門が落ちる（印が効いていない）"
  numbers "$t/nc5/印.md" > /dev/null 2>&1 && { echo "🚨 selftest: 配る紙（.md）で検体の印が効いた（紙は言葉に開く決まり）"; rm -rf "$t"; exit 3; }
  echo "🔬 selftest: ✅ 番号の門は検体の印の付いた道具の行だけを外し、印の無い同じ番号と .md は今までどおり落とす"
  # 負制御 H: dir を渡したときも .sh・.py を読む（名指ししなくても当たる・印の行は数えない・.md は今までどおり）
  mkdir -p "$t/nc6/scripts"
  printf '# 検体: 規矩 X-99 を見よ\nprint(1)\n' > "$t/nc6/scripts/印なし.py"  # 〔番号の検体〕
  printf '#!/bin/bash\n# 全体像 §98-7 を見よ\necho ok\n' > "$t/nc6/scripts/印なし.sh"  # 〔番号の検体〕
  printf '#!/bin/bash\necho "X-99"  # 〔番号の検体〕\n' > "$t/nc6/scripts/印だけ.sh"  # 〔番号の検体〕
  printf -- '# 配る紙\n\n⛔ X-99 を見よ\n' > "$t/nc6/配る紙.md"  # 〔番号の検体〕
  local h_out; h_out=$(numbers "$t/nc6" 2>&1) && { echo "🚨 selftest: dir の中の .py・.sh に雛形に無い番号を入れたのに番号の門が通った（dir で道具を読んでいない）"; echo "${h_out}"; rm -rf "$t"; exit 3; }
  { printf '%s' "${h_out}" | grep -q '印なし\.py:1:.*X-99' && printf '%s' "${h_out}" | grep -q '印なし\.sh:2:.*§98' && printf '%s' "${h_out}" | grep -q '配る紙\.md:3:.*X-99' && ! printf '%s' "${h_out}" | grep -q '印だけ\.sh:[0-9]*:'; } || { echo "🚨 selftest: 負制御 H が dir の .py・.sh・.md の当たりを名前と番号つきで出さない（か印の行を数えた）"; echo "${h_out}"; rm -rf "$t"; exit 3; }  # 〔番号の検体〕
  rm -f "$t/nc6/scripts/印なし.py" "$t/nc6/scripts/印なし.sh" "$t/nc6/配る紙.md"
  numbers "$t/nc6" > /dev/null 2>&1 || die "selftest: 印の行だけの道具が在る dir で番号の門が落ちる（dir で印が効いていない）"
  echo "🔬 selftest: ✅ 番号の門は dir を渡しても .sh・.py を読み、印の行だけを外す"
  # 負制御 E: README しか渡されなければ「0 本を検査して合格」にしない
  mkdir -p "$t/nc3"
  printf -- '# 説明\n\nX-99 の話\n' > "$t/nc3/README.md"  # 〔番号の検体〕
  if numbers "$t/nc3" > /dev/null 2>&1; then
    echo "🚨 selftest: README だけを渡したのに合格した（0 本を検査して通っている）"; rm -rf "$t"; exit 3
  fi
  step "9 本陣の形（切り出し → fill → honjin.py lift で本陣＋中の OS・道具が本陣の箱を読む・門が 2 か所で効く）"
  python3 "$KIT/scripts/honjin.py" selftest > "$t/hj.log" 2>&1 || { cat "$t/hj.log"; die "selftest: honjin.py selftest が exit 0 にならない"; }
  local hj="$t/hj/本陣" os1; os1="$hj/検体OS"
  mkdir -p "$hj" && bash "$0" "$os1" > /dev/null 2>&1 || die "selftest: 本陣の中へ切り出せない"
  bash "$0" --fill "$os1" 名前=検体 呼ばれ方=主君 事業名=検体商店 棚の名前=検体OS 棚の置き場="$os1" "git remote=なし（ローカルだけ）" > /dev/null || die "selftest: 本陣の中で fill が落ちた"
  python3 "$os1/scripts/honjin.py" lift "$os1" > /dev/null || die "selftest: lift が落ちた"
  ( cd "$os1" && git init -q && git config core.hooksPath scripts/git-hooks ) || die "selftest: 中の OS の git init"
  for x in CLAUDE.md .claude/rules/規矩.md 00朝廷 08プロジェクト 09アーカイブ/案件 docs/SCOPE_PROGRESS.md scripts/kiroku.py; do [ -e "$hj/$x" ] || die "selftest: 本陣に ${x} が無い"; done
  step "9-2 本陣の形で一番上から fill（本陣の紙は埋まり・入れ子の道具と雛形の写しと .git は 1 バイトも変わらない）"
  grep -q '{実体の置き場}' "$hj/.claude/rules/メモリシステム.md" || die "selftest: 本陣の紙に検体の穴 {実体の置き場} が無い（9-2 の陽性対照が組めない）"
  grep -q '{実体の置き場}' "$os1/scripts/kit/.claude/rules/メモリシステム.md" || die "selftest: 中の OS の雛形の写しに検体の穴 {実体の置き場} が無い（9-2 の負制御が組めない）"
  ( cd "$os1" && find scripts .git -type f -exec shasum {} + | sort ) > "$t/nest.before"
  bash "$0" --fill "$hj" 実体の置き場=検体の置き場 > "$t/fill-hj.log" 2>&1 || { cat "$t/fill-hj.log"; die "selftest: 本陣で fill が落ちた"; }
  grep -q '{実体の置き場}' "$hj/.claude/rules/メモリシステム.md" && die "selftest: 本陣で fill を撃っても本陣の紙が埋まらない"
  ( cd "$os1" && find scripts .git -type f -exec shasum {} + | sort ) > "$t/nest.after"
  cmp -s "$t/nest.before" "$t/nest.after" || { diff "$t/nest.before" "$t/nest.after" | head; echo "🚨 selftest: 本陣で fill を撃つと中の OS の scripts/（道具と雛形の写し）か .git が書き換わった"; rm -rf "$t"; exit 3; }
  for x in 01商品資産 06エージェント資産/README.md コンテクスト銀行 10私用 11一時ファイル scripts/make-kit.sh; do [ -e "$os1/$x" ] || die "selftest: 中の OS に ${x} が無い"; done
  [ -e "$os1/00朝廷" ] || [ -e "$os1/08プロジェクト" ] || [ -e "$os1/.claude/rules" ] && die "selftest: 中の OS に本陣の物が残った"
  ( cd "$hj" && python3 scripts/kiroku.py box --slug 2000-01-01-本陣の検体 --title 検体 --state 起案 --owner AOS設置 --absorb なし > /dev/null ) || die "selftest: 本陣で kiroku.py box が落ちた"
  [ -f "$hj/08プロジェクト/2000-01-01-本陣の検体/status.md" ] || die "selftest: kiroku.py box が本陣の 08プロジェクト に書かない"
  ( cd "$os1" && python3 scripts/kiroku.py box --slug 2000-01-01-中のOSから --title 検体 --state 起案 --owner AOS設置 --absorb なし > /dev/null ) || die "selftest: 中の OS で kiroku.py box が落ちた"
  { [ -f "$hj/08プロジェクト/2000-01-01-中のOSから/status.md" ] && [ ! -e "$os1/08プロジェクト" ]; } || die "selftest: 中の OS から撃つと箱を本陣の 08プロジェクト に書かない"
  ( cd "$hj" && python3 scripts/kiroku.py --check 08プロジェクト > /dev/null ) || die "selftest: 本陣の箱が --check で落ちる"
  ( cd "$hj" && SCHEDULER_DIR="$t/sched" ROUTINE_DIR="$t/sched" python3 scripts/build_scope_progress.py > /dev/null 2>&1 ) || die "selftest: 本陣で build_scope_progress.py が落ちた"
  grep -q '2000-01-01-本陣の検体' "$hj/docs/SCOPE_PROGRESS.md" || die "selftest: 全体像が本陣の箱を数えない"
  [ -e "$os1/docs" ] && die "selftest: 全体像を中の OS に書いた（本陣の docs/ に書く）"
  ( cd "$hj" && git add -- CLAUDE.md .gitignore scripts .claude/rules/規矩.md 08プロジェクト/2000-01-01-本陣の検体/status.md 08プロジェクト/2000-01-01-中のOSから/status.md && sh scripts/git-hooks/pre-commit ) || die "selftest: 本陣で正しい物の pre-commit が落ちる"
  ( cd "$os1" && git add -- CLAUDE.md 01商品資産/.gitkeep && sh scripts/git-hooks/pre-commit ) || die "selftest: 中の OS で正しい物の pre-commit が落ちる"
  mkdir -p "$hj/08プロジェクト/2000-01-02-悪い箱"
  printf -- '---\ntitle: 悪い箱\nstate: 未着手\nowner: x\nresume: \nnext: \nabsorb: x\ndue: \ntmp_ttl: \nupdated: 2000-01-02\n---\n# 悪い箱\n' > "$hj/08プロジェクト/2000-01-02-悪い箱/status.md"
  # 🔑 箱の門は commit が触る箱だけを検める（他の席の書きかけの箱で、箱に触れない保存を止めない）
  ( cd "$os1" && sh scripts/git-hooks/pre-commit > /dev/null 2>&1 ) || die "selftest: 中の OS の保存（箱に触れない）が本陣の語彙外の箱で止まった"
  ( cd "$hj" && git add -- 08プロジェクト/2000-01-02-悪い箱/status.md )
  if ( cd "$hj" && sh scripts/git-hooks/pre-commit > /dev/null 2>&1 ); then
    echo "🚨 selftest: 語彙外の箱を積んだ本陣の pre-commit が通った（門がその箱を見ていない）"; rm -rf "$t"; exit 3
  fi
  ( cd "$hj" && git rm -q --cached -- 08プロジェクト/2000-01-02-悪い箱/status.md )
  ( cd "$hj" && sh scripts/git-hooks/pre-commit > /dev/null 2>&1 ) || die "selftest: 本陣の保存（悪い箱に触れない）が語彙外の箱で止まった"
  mv "$hj/08プロジェクト/2000-01-02-悪い箱" "$t/悪い箱"
  step "10 器の更新（3 方向で混ぜる: 会員が足した行は残り・提供元の直しは入る・衝突は当てない）"
  local nk="$t/新しい器"; bash "$0" "$nk" > /dev/null 2>&1 || die "selftest: 新しい器が切り出せない"
  printf '\n- 検体: 提供元が足した行\n' >> "$nk/.claude/rules/規矩.md"
  printf '\n- 検体: 会員が足した行\n' >> "$hj/.claude/rules/メモリシステム.md"
  python3 "$os1/scripts/honjin.py" update "$hj" "$nk" > "$t/up.log" 2>&1 || { cat "$t/up.log"; die "selftest: update が落ちた"; }
  local ud; ud=$(ls -d "$os1"/11一時ファイル/器の更新-* | tail -1)
  grep -q '衝突 0（' "$ud/差分.md" || { cat "$ud/差分.md"; die "selftest: 混ぜられるはずの差分で衝突が出た"; }
  grep -q '提供元が足した行' "$ud/混ぜた紙/本陣/.claude/rules/規矩.md" || die "selftest: 提供元の直しが混ぜた紙に入らない"
  [ -e "$ud/混ぜた紙/本陣/.claude/rules/メモリシステム.md" ] && die "selftest: 器が変えていない紙（会員だけが足した）を当てようとした"
  python3 "$os1/scripts/honjin.py" update "$hj" "$ud" --apply-rules > /dev/null || die "selftest: apply-rules が落ちた"
  { grep -q '提供元が足した行' "$hj/.claude/rules/規矩.md" && grep -q '会員が足した行' "$hj/.claude/rules/メモリシステム.md"; } || die "selftest: 当てた後に提供元の行か会員の行が無い"
  # 負制御: 同じ行を会員と提供元が別々に直す → 衝突が出て、apply-rules は当てない
  local nk2="$t/新しい器2"; bash "$0" "$nk2" > /dev/null 2>&1 || die "selftest: 新しい器 2 が切り出せない"
  sed -i.bak '1s/.*/# 規矩（提供元が直した見出し）/' "$nk2/.claude/rules/規矩.md"; sed -i.bak '1s/.*/# 規矩（会員が直した見出し）/' "$hj/.claude/rules/規矩.md"
  python3 "$os1/scripts/honjin.py" update "$hj" "$nk2" > /dev/null 2>&1 || die "selftest: update（衝突）が落ちた"
  ud=$(ls -d "$os1"/11一時ファイル/器の更新-* | tail -1)
  if python3 "$os1/scripts/honjin.py" update "$hj" "$ud" --apply-rules > /dev/null 2>&1; then
    echo "🚨 selftest: 衝突の印が残るのに apply-rules が当てた（門が死んでいる）"; rm -rf "$t"; exit 3
  fi
  grep -q '会員が直した見出し' "$hj/.claude/rules/規矩.md" || die "selftest: 衝突で止まったはずなのに会員の紙が書き換わった"
  # 更新の最後は会社の道具を使えるかを見る＝試しは本物の口を撃たない
  echo '{}' > "$t/口なし.json"; export BL_MCP_STUB="$t/口なし.json"
  # refresh（箱 n=7000）: 器が新しくなったら取ってきて置き直す口。本陣に無い道具（古い器で建った本陣の形）が入り、器の写しも新しい版になる
  local gd=scripts/gate_demoto.py
  mv "$os1/$gd" "$t/gd-会員" && mv "$os1/scripts/kit/$gd" "$t/gd-写し" || die "selftest: 検体の道具を退けられない"
  if python3 "$os1/scripts/honjin.py" refresh "$hj" > /dev/null 2>&1; then
    echo "🚨 selftest: 取得元を渡さない refresh が通った"; rm -rf "$t"; exit 3
  fi
  if python3 "$os1/scripts/honjin.py" refresh "$hj" "$t/悪い箱" > /dev/null 2>&1 || [ -e "$os1/$gd" ]; then
    echo "🚨 selftest: 器でない取得元で refresh が通った（か道具を置いた）"; rm -rf "$t"; exit 3
  fi
  sleep 1                                               # 取得の置き場の名前は秒で分ける
  python3 "$os1/scripts/honjin.py" refresh "$hj" "$nk" > "$t/rf.log" 2>&1 || { cat "$t/rf.log"; die "selftest: refresh が落ちた"; }
  { cmp -s "$os1/$gd" "$nk/$gd" && cmp -s "$os1/scripts/kit/$gd" "$nk/scripts/kit/$gd"; } || { cat "$t/rf.log"; die "selftest: refresh の後に本陣の道具か器の写しが新しい器と違う"; }
  grep -q -- '--apply-rules' "$t/rf.log" || die "selftest: refresh が紙を当てる次の手（--apply-rules）を出さない"
  step "11 皆伝の道具（席ごとの作業場所: kaiden でだけ置く・外への写しが無いと撃たない・git の版の下限・open → push → close）"
  # 🔑 皆伝の道具は git merge-tree --write-tree（git 2.38 以上）を使う。macOS に元から在る Apple git 2.39 で足りる。それより古ければ先に測って言って止まる
  local gv; gv=$(git --version 2>/dev/null | sed -n 's/^git version \([0-9]*\)\.\([0-9]*\).*/\1 \2/p')
  set -- $gv
  { [ -n "${1:-}" ] && { [ "$1" -gt 2 ] || { [ "$1" -eq 2 ] && [ "${2:-0}" -ge 38 ]; }; }; } \
    || die "selftest: git 2.38 以上が要る（いま呼ばれる git: $(git --version 2>&1)）。新しい git を入れたら、素の窓（env -i HOME=\$HOME zsh -lc 'git --version'）でも新しい版が見えるか確かめてから撃ち直す"
  set --
  [ -e "$os1/scripts/honjin_wt.py" ] && die "selftest: 皆伝の道具が初めから置かれている（皆伝の機体にだけ置く）"
  python3 "$os1/scripts/honjin.py" kaiden "$hj" > /dev/null || die "selftest: kaiden が落ちた"
  if ( cd "$hj" && python3 scripts/honjin_wt.py open 0123abcd > /dev/null 2>&1 ); then
    echo "🚨 selftest: 外への写しが無いのに honjin_wt.py open が通った"; rm -rf "$t"; exit 3
  fi
  # 負制御: git の版を低く見せると「git 2.38 以上が要る」で止まる（途中の merge-tree で分からない落ち方をしない）
  mkdir -p "$t/oldgit" && printf '#!/bin/sh\necho "git version 2.37.1"\n' > "$t/oldgit/git" && chmod +x "$t/oldgit/git"
  ( cd "$hj" && PATH="$t/oldgit:$PATH" python3 scripts/honjin_wt.py open 0123abcd > "$t/oldgit.log" 2>&1 )
  if [ $? -eq 0 ] || ! grep -q 'git 2.38 以上が要る' "$t/oldgit.log"; then
    cat "$t/oldgit.log"; echo "🚨 selftest: git の版を 2.37 に見せても honjin_wt.py が「git 2.38 以上が要る」で止まらない"; rm -rf "$t"; exit 3
  fi
  (
    export GIT_AUTHOR_NAME=検体 GIT_AUTHOR_EMAIL=k@example.invalid GIT_COMMITTER_NAME=検体 GIT_COMMITTER_EMAIL=k@example.invalid
    for r in "$hj" "$os1"; do
      cd "$r" && git -c core.quotepath=false ls-files -z --others --exclude-standard | xargs -0 git add -- && git commit -q -m 検体 && \
        git init -q --bare "$r.git" && git remote add origin "$r.git" && git push -q origin HEAD:main || exit 1
    done
    w=$(cd "$hj" && python3 scripts/honjin_wt.py open 0123abcd | tail -1) || exit 1
    printf -- '- 検体の追記\n' >> "$w/検体OS/01商品資産/検体.md"
    ( cd "$w" && python3 scripts/kiroku.py box --slug 2000-01-03-席の作業木 --title 検体 --state 起案 --owner AOS設置 --absorb なし > /dev/null ) || exit 1
    ( cd "$w" && python3 scripts/honjin_wt.py push -m 検体 -- 検体OS/01商品資産/検体.md 08プロジェクト/2000-01-03-席の作業木/status.md > /dev/null ) || exit 1
    git -C "$hj.git" show main:08プロジェクト/2000-01-03-席の作業木/status.md > /dev/null || exit 1
    git -C "$os1.git" show main:01商品資産/検体.md > /dev/null || exit 1
    # 一時ファイルの門（箱 n=7000）: 置き場に紙が残れば close は rc 2 で畳まず紙も残す（負制御）→ 紙を退けると畳む
    mkdir -p "$w/検体OS/11一時ファイル" && printf '途中\n' > "$w/検体OS/11一時ファイル/途中.txt"
    ( cd "$w" && python3 scripts/honjin_wt.py close > /dev/null 2>&1 ); rc=$?
    { [ "$rc" = 2 ] && [ -f "$w/検体OS/11一時ファイル/途中.txt" ]; } || { echo "🚨 一時ファイルに紙が在るのに close が rc ${rc} で畳んだ"; exit 3; }
    mv "$w/検体OS/11一時ファイル/途中.txt" "$t/途中.txt" || exit 1
    ( cd "$w" && python3 scripts/honjin_wt.py close > /dev/null ) || exit 1
    [ ! -e "$w" ] || exit 1
  ) > "$t/wt.log" 2>&1 || { cat "$t/wt.log"; die "selftest: 席ごとの作業場所（open → push → close）が通らない"; }
  rm -rf "$t"
  echo "✅ selftest: 切り出し・fill・生成器（routine だけの機体と皆伝の機体こみ）・時計の門・kiroku・正の対照・秘密の門の双子（差 0 行・両方の --selftest）・負制御 A/B/C/D/E（番号・README）・本陣の形（lift・一番上からの fill で入れ子が変わらない・2 か所の門・負制御）・器の更新（3 方向・衝突の負制御・refresh の取得と置き直し）・皆伝の道具（置き方・外への写しと git の版の負制御・open/push/close・一時ファイルの門）・ページの面の門が全部通った"
  exit 0
}

case "${1:-}" in
  --selftest) selftest ;;
  --drift) drift ;;
  --numbers) shift; numbers "$@" ;;
  --fill) shift; fill "$@" ;;
  "") sed -n '2,19p' "$0"; exit 2 ;;
  *) cut "$1" ;;
esac
