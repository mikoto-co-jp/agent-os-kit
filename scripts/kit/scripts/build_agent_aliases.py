#!/usr/bin/env python3
"""席のエイリアス箱を建てる（06エージェント資産/_便/ と _孔明起動/）

何をするか: 台帳 2 本を読んで、**symlink だけ**の箱を 2 つ作り直す。
  _便/      … 便（時計＝routine〔皆伝の機体なら scheduler も〕が回す物）。名前の頭に時刻（HHMM）を付ける＝開いた瞬間に
               何時に何が回るか見える。台帳 06エージェント資産/_台帳-便.csv
  _孔明起動/ … 孔明が起動したら一緒に起きる席。時刻が無いので名前だけ。
               台帳 06エージェント資産/_台帳-孔明起動.csv

⛔ この 2 つの箱に実体を置かない。中身は symlink（相対）だけ。⛔ 絶対パスを焼かない。

🔑 便の正本は時計で、その控えは **時計自身が持つ JSON**（routine の `~/.claude/routine/routines.json`＝初伝から使える
   既定の時計。皆伝の機体で scheduler も使っていれば `~/.claude/scheduler/schedules.json` も。在る方を全部読んで合わせる。
   環境変数 `SCHEDULER_STATE` か `--schedules` で 1 本に差し替え可）。**この紙はそれを自分で読む**＝
   席が `schedule_list` を撃って JSON に落とす手番は要らない（2026-09-20・実測で
   `schedule_list` の戻りと同じ 16 件・同じ id/cron/paused であることを確かめた）。
   このスクリプトは cron・label・状態 を台帳へ書き戻し、`正本`（どの紙がその便の手順か）は
   台帳に既に在る値をそのまま残す＝**人が決める列**。
   ⚠️ 新しい便は `正本` が空で足される。空のままなら link は張らず、検査が数える。
   ⛔ **控えが無いときは 0 件として扱わない**（「取れなかった」が「便が 1 本も無い」に化けると、
     台帳の全行が `消えた` に書き換わる）。取得不能として終了コード 2 で落ちる。

使い方:
    python3 scripts/build_agent_aliases.py --write         # 時計の控え（routine・在れば scheduler も）→ 台帳 → 箱（台帳を書き戻す）
    python3 scripts/build_agent_aliases.py --write --schedules s.json  # 控えの代わりにこの JSON を読む
    python3 scripts/build_agent_aliases.py --no-refresh    # 台帳だけで箱を作り直す（控えを読まない・台帳は書かない）
    python3 scripts/build_agent_aliases.py --check         # 検査だけ（終了コード 0/1）。引数なしも同じ＝読むだけ
    python3 scripts/build_agent_aliases.py --drift         # 台帳の 状態・cron と時計の控えのずれだけ数える（書かない・0/1/2）
    python3 scripts/build_agent_aliases.py --fix-cron      # 台帳の cron の欄だけを時計に合わせる（直す行の物理行だけ作り直す・ずれ 0 なら書かない・0/2）
    python3 scripts/build_agent_aliases.py --selftest      # 負制御（検査が落ちるか）

🩸 2026-10-19: 引数なしで撃つと台帳を時計の控えで書き戻していた＝門のつもりで撃った席が、別の機体の予約 50 本を台帳に
   書き込みかけた。⇒ 台帳を書くのは `--write` だけ。
   引数なし・`--check` は台帳も箱も触らない（`--selftest` の E が台帳の差 0 を確かめる）。

終了コード: 0 = 正常 ／ 1 = 検査に落ちた ／ 2 = 台帳か時計の控え（routine・scheduler のどちらも）が読めない
"""
import argparse, csv, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(os.environ.get("MIKOTO_OS_ROOT") or Path(__file__).resolve().parents[1])
# 棚の親に総本部の箱が在る形（親に 08プロジェクト/ が在る）では、正本が docs/ を指す行は親から引く。無ければ棚そのもの
HONJIN = ROOT.parent if (ROOT.parent / "08プロジェクト").is_dir() else ROOT


def _at(tgt):
    return ROOT / tgt if (ROOT / tgt).exists() or not (HONJIN / tgt).exists() else HONJIN / tgt
SHELF = "06エージェント資産"
BIN_BOX, KOMEI_BOX = "_便", "_孔明起動"
BIN_LEDGER, KOMEI_LEDGER = "_台帳-便.csv", "_台帳-孔明起動.csv"

KOMEI_README = """# _孔明起動 — 孔明が起動したら一緒に起きる席

ここに在るのは **エイリアスだけ**（実体は `06エージェント資産/` の箱に在る）。⛔ 実体をここに置かない。

| 何 | 中身 |
|---|---|
| 何がここに入るか | 孔明が起動したときに、時刻に依らず一緒に起きる席 |
| 誰が入れるか | 孔明（台帳 `_台帳-孔明起動.csv` に 1 行足して `scripts/build_agent_aliases.py --no-refresh` を撃つ） |
| `_便/` との違い | `_便/` は時計（routine・皆伝なら scheduler も）が時刻で起こす物。⛔ **同じ席を両方に置かない**（二重起動）。検査が数える |

⚠️ この紙は生成器が**無いときだけ**書く。ここに棚ごとの事情（1 号は誰か・いつ建てたか）を足してよい。
"""


def read_ledger(path: Path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def hhmm(cron: str) -> str:
    """cron の 分 時 から HHMM。読めなければ空。N 分おき（`*/N *`）は `00NN`（例 `*/2` → `0002`）。"""
    p = (cron or "").split()
    if len(p) >= 2 and p[1] == "*" and re.fullmatch(r"\*/\d{1,2}", p[0]):
        return f"00{int(p[0][2:]):02d}"
    if len(p) < 2 or not p[0].isdigit() or not p[1].isdigit():
        return ""
    return f"{int(p[1]):02d}{int(p[0]):02d}"


def safe(name: str) -> str:
    return re.sub(r"[/\x00]", "-", (name or "").strip())


def clock_states() -> list:
    """時計自身が持つ控えの道（在る物だけ）。routine は初伝から使える既定の時計、scheduler は皆伝の機体だけに在る。
    在る方を全部返す＝routine だけの機体でも、両方在る機体でも便を取りこぼさない。SCHEDULER_STATE が在ればその 1 本。
    両方無ければ空（呼び手が「取得不能」で落ちる）。⛔ 機体固有の値を焼かない（$HOME から組む）。"""
    env = os.environ.get("SCHEDULER_STATE")
    if env:
        return [Path(env)] if Path(env).exists() else []
    home = Path.home() / ".claude"
    return [p for p in (home / "routine" / "routines.json", home / "scheduler" / "schedules.json") if p.exists()]


def read_clock(sched_json: Path) -> list:
    """控え 1 本 → 便の list。形が読めなければ ValueError（⛔ 0 件に化けさせない）。"""
    data = json.loads(sched_json.read_text(encoding="utf-8"))
    scheds = (data.get("routines", data.get("schedules", data.get("result", data)))
              if isinstance(data, dict) else data)
    if not isinstance(scheds, list):
        raise ValueError(f"時計の控えの形が読めない（list でない）: {sched_json}")
    return scheds


def refresh_from_schedules(shelf: Path, sources: list):
    """時計の控え（routine の routines.json・scheduler の schedules.json）で 台帳-便 の
    cron・時刻・便・agent・状態 を書き戻す。正本 は触らない。routine には agent が無い（空で書く）。
    🔑 時刻 は人の列でもある（2026-11-18 会員の報告）。cron から作れない便（30 分ごとに起こして最初の 1 回だけ走る朝の時計など）は
    人が時刻を書く。⇒ 上書きしてよいのは「空」か「前の cron から機械が作った値のまま」の行だけ。それ以外（人が書いた値）は残す。
    新しい行・空の行は hhmm() で埋め、読めなければ空のまま（検査が数える）。"""
    scheds = [s for src in sources for s in read_clock(src)]
    led = shelf / BIN_LEDGER
    rows = read_ledger(led)
    by_id = {r["id"]: r for r in rows}
    fields = ["id", "cron", "時刻", "便", "正本", "agent", "状態", "備考"]
    added, gone = [], []
    for s in scheds:
        sid = str(s.get("id", ""))[:8]
        r = by_id.get(sid)
        if r is None:
            r = {k: "" for k in fields}
            r["id"] = sid
            r["便"] = safe(str(s.get("label", ""))).split("（")[0].split("(")[0].strip()
            rows.append(r); by_id[sid] = r; added.append(sid)
        old_cron, new_cron = r.get("cron", ""), str(s.get("cron", ""))
        cur = (r.get("時刻") or "").strip()
        if not cur or cur == hhmm(old_cron):          # 機械が作った値（か空）だけ cron に追随させる
            r["時刻"] = hhmm(new_cron)
        r["cron"] = new_cron
        r["agent"] = str(s.get("agent", ""))
        r["状態"] = "止まっている" if s.get("paused") else "稼働"
    live = {str(s.get("id", ""))[:8] for s in scheds}
    for r in rows:
        # 「退役」＝消えた訳を帳簿か予約の記録で確かめた「消えた」（人が書く・この道具は書き戻さない）
        if r["id"] not in live and r["状態"] not in ("消えた", "退役"):
            r["状態"] = "消えた"; gone.append(r["id"])
    rows.sort(key=lambda r: (r["時刻"] or "9999", r["便"]))
    with led.open("w", encoding="utf-8", newline="") as f:
        # 行末は LF。⛔ 既定の CRLF にしない（棚の他の台帳は全部 LF・差分が毎回出る）
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n"); w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return added, gone


def _norm_cron(c) -> str:
    """空白の並びだけ揃えた cron（比べる形）。"""
    return " ".join(str(c or "").split())


def cron_drift(shelf: Path, sources: list):
    """台帳と時計で cron が食い違う行 [(id, 便, 台帳の cron, 時計の cron)]（書かない・空白の並びだけ揃えて比べる）。
    時計に居ない行は数えない（状態 のずれとして drift が数える）。⛔ cron のずれを数える口はここ 1 つ（--drift と --fix-cron が読む）。"""
    clock = {str(s.get("id", ""))[:8]: str(s.get("cron", "")) for src in sources for s in read_clock(src)}
    out = []
    for r in read_ledger(shelf / BIN_LEDGER):
        c = clock.get(r["id"])
        if c is not None and _norm_cron(r.get("cron", "")) != _norm_cron(c):
            out.append((r["id"], r.get("便", "?"), r.get("cron", ""), c))
    return out


def fix_cron(shelf: Path, sources: list):
    """台帳の cron の欄だけを時計に合わせる（箱 n=6877）。直す行の物理行だけを作り直し、他の行は元のバイトのまま。
    戻り (rc, 文)＝0 直した／0 ずれ 0（1 バイトも書かない）／2 書かない（欄の中に改行が在る・cron の列が無い）。
    🔑 --write は時刻・行の足し外し・並びまで書き換える＝cron だけ直す手はこれ。"""
    import io
    led = shelf / BIN_LEDGER
    fix = {i: c for i, _, _, c in cron_drift(shelf, sources)}
    if not fix:
        return 0, "✅ cron のずれ 0 件（台帳は書かない）"
    raw = led.read_bytes()
    text = raw.decode("utf-8")
    lines = text.splitlines(keepends=True)
    recs = list(csv.reader(io.StringIO(text)))
    if len(recs) != len(lines) or any("\n" in v or "\r" in v for rec in recs for v in rec):
        return 2, "❌ 書かない: 台帳の欄の中に改行が在る（物理行と行が 1 対 1 でない）＝--write か手で直す"
    head = recs[0]
    if "id" not in head or "cron" not in head:
        return 2, "❌ 書かない: 台帳の頭に id か cron の列が無い"
    ii, ci = head.index("id"), head.index("cron")
    done = []
    for n in range(1, len(lines)):
        rec = recs[n]
        if len(rec) > max(ii, ci) and rec[ii] in fix:
            rec = list(rec); rec[ci] = fix[rec[ii]]
            body = lines[n].rstrip("\r\n"); end = lines[n][len(body):]
            buf = io.StringIO(); csv.writer(buf, lineterminator="").writerow(rec)
            lines[n] = buf.getvalue() + end
            done.append(rec[ii])
    led.write_bytes("".join(lines).encode("utf-8"))
    return 0, f"✅ cron を時計に合わせた {len(done)} 行: {'・'.join(done)}（他の行・他の欄は元のまま）"


def drift(shelf: Path, sources: list):
    """台帳の 状態 と時計の控えのずれ（書かない）。🩸 巡回の便が一時停止のまま台帳だけ「稼働」と言い続けた＝書き戻しを撃たないと
    台帳は腐る。この口は毎朝の門で撃つ物。戻りはずれの行の list（空＝合っている）。"""
    want = {}
    for s in (s for src in sources for s in read_clock(src)):
        want[str(s.get("id", ""))[:8]] = "止まっている" if s.get("paused") else "稼働"
    bad = []
    for r in read_ledger(shelf / BIN_LEDGER):
        w = want.get(r["id"], "消えた")
        if r.get("状態", "") != w and not (w == "消えた" and r.get("状態", "") == "退役"):
            bad.append(f"❌ {r['id']} {r.get('便','?')}: 台帳は「{r.get('状態','')}」・時計は「{w}」")
    for i, name, lc, cc in cron_drift(shelf, sources):
        bad.append(f"❌ {i} {name}: 台帳の cron「{lc}」・時計の cron「{cc}」（直すなら --fix-cron＝cron の欄だけ書く）")
    return bad


def rebuild(shelf: Path, quiet=False):
    """台帳 2 本 → 箱 2 つの symlink を作り直す。戻りは (張った数, 張れなかった行)。"""
    plans, skipped = {BIN_BOX: [], KOMEI_BOX: []}, []

    for r in read_ledger(shelf / BIN_LEDGER):
        if r.get("状態", "") != "稼働":
            continue
        tgt, t = (r.get("正本") or "").strip(), (r.get("時刻") or "").strip()
        if not tgt:
            skipped.append(f"{BIN_BOX}: {r.get('便','?')}（正本が空: {r.get('備考','') or '未定'}）"); continue
        if not _at(tgt).exists():
            skipped.append(f"{BIN_BOX}: {r.get('便','?')}（正本が実在しない: {tgt}）"); continue
        plans[BIN_BOX].append((f"{t or '____'}-{safe(r['便'])}.md", tgt))

    for r in read_ledger(shelf / KOMEI_LEDGER):
        tgt = (r.get("正本") or "").strip()
        if not tgt:
            skipped.append(f"{KOMEI_BOX}: {r.get('席','?')}（正本が空）"); continue
        if not _at(tgt).exists():
            skipped.append(f"{KOMEI_BOX}: {r.get('席','?')}（正本が実在しない: {tgt}）"); continue
        plans[KOMEI_BOX].append((f"{safe(r['席'])}.md", tgt))

    made = 0
    for box, items in plans.items():
        d = shelf / box
        d.mkdir(parents=True, exist_ok=True)
        for f in d.iterdir():                       # 古い link だけ消す（実体は消さない）
            if f.is_symlink():
                f.unlink()
            elif f.name not in ("README.md",):
                skipped.append(f"{box}: 実体が居座っている（消していない）: {f.name}")
        for name, tgt in sorted(items):
            rel = os.path.relpath(_at(tgt), d)    # 相対だけ。⛔ 絶対パスを焼かない
            (d / name).symlink_to(rel)
            made += 1
            if not quiet:
                print(f"  {box}/{name} → {rel}")
    rm = shelf / KOMEI_BOX / "README.md"
    if not rm.exists():                              # 人が足した棚ごとの事情を消さない
        rm.write_text(KOMEI_README, encoding="utf-8")
    return made, skipped


def check(shelf: Path):
    """🔑 検査。二値で返す（0 = 合格）。"""
    bad, seen = [], {}
    for box in (BIN_BOX, KOMEI_BOX):
        d = shelf / box
        if not d.is_dir():
            bad.append(f"箱が無い: {box}"); continue
        for f in sorted(d.iterdir()):
            if f.name == "README.md":
                continue
            if not f.is_symlink():
                bad.append(f"❌ 実体が居る（symlink だけの箱）: {box}/{f.name}"); continue
            if not f.resolve().exists():             # 1. 切れた symlink ＝ 迷子
                bad.append(f"❌ 迷子（先が実在しない）: {box}/{f.name} → {os.readlink(f)}")
                continue
            seen.setdefault(str(f.resolve()), []).append(f"{box}/{f.name}")
    for tgt, where in seen.items():                  # 2. 両方の箱に同じ席＝二重起動
        boxes = {w.split("/")[0] for w in where}
        if len(boxes) > 1:
            bad.append(f"❌ 二重起動（{' と '.join(sorted(boxes))} に同じ席）: {tgt}")
    for r in read_ledger(shelf / BIN_LEDGER):        # 3. 稼働の便に時刻が無い＝別名が ____- に崩れる
        if r.get("状態", "") == "稼働" and not (r.get("時刻") or "").strip():
            bad.append(f"❌ 時刻が空（稼働の便）: {r.get('id','?')} {r.get('便','?')}（cron {r.get('cron','')}・台帳の 時刻 に人が書く）")
    d = shelf / BIN_BOX
    if d.is_dir():                                   # 4. 頭が ____ の別名＝時刻の無い便が張られている
        for f in sorted(d.iterdir()):
            if f.name.startswith("____"):
                bad.append(f"❌ 別名の頭に時刻が無い: {BIN_BOX}/{f.name}")
    return bad


def selftest():
    """🔬 負制御: わざと切れた symlink を 1 本作り、検査 1 がそれを検出することを確かめる。"""
    tmp = Path(tempfile.mkdtemp())
    try:
        shelf = tmp / SHELF; (shelf / BIN_BOX).mkdir(parents=True); (shelf / KOMEI_BOX).mkdir()
        real = shelf / "00マイエージェント"; real.mkdir(); (real / "x.md").write_text("x")
        (shelf / BIN_BOX / "0545-生きている.md").symlink_to("../00マイエージェント/x.md")
        if check(shelf):
            print("❌ selftest A: 健全な箱で落ちた"); return 1
        (shelf / BIN_BOX / "0600-迷子.md").symlink_to("../00マイエージェント/無い.md")
        b = check(shelf)
        if not any("迷子" in x for x in b):
            print("❌ selftest B: 切れた symlink を検出しなかった＝落ちない検査"); return 1
        (shelf / BIN_BOX / "0600-迷子.md").unlink()
        (shelf / KOMEI_BOX / "二重.md").symlink_to("../00マイエージェント/x.md")
        (shelf / BIN_BOX / "0700-二重.md").symlink_to("../00マイエージェント/x.md")
        b = check(shelf)
        if not any("二重起動" in x for x in b):
            print("❌ selftest C: 両方の箱に同じ席が居るのを検出しなかった"); return 1
        (shelf / KOMEI_BOX / "二重.md").unlink(); (shelf / BIN_BOX / "0700-二重.md").unlink()
        (shelf / BIN_BOX / "実体.md").write_text("これは symlink ではない")
        if not any("実体が居る" in x for x in check(shelf)):
            print("❌ selftest D: 実体の居座りを検出しなかった"); return 1
        (shelf / BIN_BOX / "実体.md").unlink()
        (shelf / BIN_BOX / "____-時刻なし.md").symlink_to("../00マイエージェント/x.md")
        (shelf / BIN_LEDGER).write_text("id,cron,時刻,便,正本,agent,状態,備考\nabcd0001,\"0,30 * * * *\",,時刻なし,,,稼働,\n", encoding="utf-8")
        b = check(shelf)
        if not any("時刻が空" in x for x in b) or not any("頭に時刻が無い" in x for x in b):
            print("❌ selftest G: 稼働の便の時刻が空・頭が ____ の別名を数えなかった"); return 1
        for e in (_selftest_readonly(tmp), _selftest_keep_human_time(tmp), _selftest_fix_cron(tmp)):
            if e:
                print(e); return 1
        print("✅ selftest 8 段（A 健全で通る・B 迷子で落ちる・C 二重起動で落ちる・D 実体で落ちる・"
              "E 引数なしと --check は台帳を書かず --write だけが書く・F 人の書いた時刻が --write の後も残る・"
              "G 時刻が空の稼働の便と ____ の別名を数える・"
              "H cron のずれた行だけを --drift が出し、--fix-cron が cron の欄だけを直し、ずれの無い台帳と欄に改行の在る台帳は書かない）")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _selftest_readonly(tmp: Path):
    """E: 台帳と食い違う時計の控えを置いて、引数なし・--check で台帳の差が 0、--write で差が出る（陽性対照）ことを確かめる。
    別プロセスで撃つ（ROOT は起動時に決まるので MIKOTO_OS_ROOT で検体の棚へ向ける）。戻りは失敗の文か None。"""
    root = tmp / "E"; shelf = root / SHELF
    (shelf / BIN_BOX).mkdir(parents=True); (shelf / KOMEI_BOX).mkdir()
    led = shelf / BIN_LEDGER
    led.write_text("id,cron,時刻,便,正本,agent,状態,備考\n", encoding="utf-8")
    clock = tmp / "clock.json"
    clock.write_text(json.dumps({"schedules": [{"id": "0c0ffee1", "label": "検体の便", "cron": "5 6 * * *"}]}), encoding="utf-8")
    env = {**os.environ, "MIKOTO_OS_ROOT": str(root), "SCHEDULER_STATE": str(clock)}
    before = led.read_bytes()
    for args in ([], ["--check"]):
        subprocess.run([sys.executable, __file__, *args], env=env, capture_output=True)
        if led.read_bytes() != before:
            return f"❌ selftest E: {' '.join(args) or '引数なし'} で台帳が書き換わった＝門が読むだけでない"
    subprocess.run([sys.executable, __file__, "--write"], env=env, capture_output=True)
    if b"0c0ffee1" not in led.read_bytes():
        return "❌ selftest E: --write で台帳が書かれなかった＝E の差 0 は何も測っていない（陽性対照が落ちた）"
    return None


def _selftest_keep_human_time(tmp: Path):
    """F: 人が書いた時刻（cron から作れない 0830・2330・毎15分）は --write の後も残り、機械が作った時刻（2100）は cron の変更に
    追随し、新しい便は hhmm() で埋まる。別名は ____- にならない。戻りは失敗の文か None。"""
    root = tmp / "F"; shelf = root / SHELF
    (shelf / BIN_BOX).mkdir(parents=True); (shelf / KOMEI_BOX).mkdir()
    (shelf / "x.md").write_text("x", encoding="utf-8")
    led = shelf / BIN_LEDGER
    led.write_text(
        "id,cron,時刻,便,正本,agent,状態,備考\n"
        "aaaa0001,\"0,30 8-22 1-3,15-17 * *\",0830,朝の時計,06エージェント資産/x.md,,稼働,\n"
        "aaaa0002,\"0,30 * * * *\",2330,夜の時計,06エージェント資産/x.md,,稼働,\n"
        "aaaa0003,*/15 9-23 * * *,毎15分,見張り,06エージェント資産/x.md,,稼働,\n"
        "aaaa0004,0 21 * * *,2100,夜の便,06エージェント資産/x.md,,稼働,\n", encoding="utf-8")
    clock = tmp / "clockF.json"
    clock.write_text(json.dumps({"schedules": [
        {"id": "aaaa0001", "label": "朝の時計", "cron": "0,30 8-22 1-3,15-17 * *"},
        {"id": "aaaa0002", "label": "夜の時計", "cron": "0,30 * * * *"},
        {"id": "aaaa0003", "label": "見張り", "cron": "*/15 9-23 * * *"},
        {"id": "aaaa0004", "label": "夜の便", "cron": "0 22 * * *"},
        {"id": "aaaa0005", "label": "新しい便", "cron": "5 6 * * *"}]}), encoding="utf-8")
    env = {**os.environ, "MIKOTO_OS_ROOT": str(root), "SCHEDULER_STATE": str(clock)}
    subprocess.run([sys.executable, __file__, "--write"], env=env, capture_output=True)
    got = {r["id"]: r["時刻"] for r in read_ledger(led)}
    want = {"aaaa0001": "0830", "aaaa0002": "2330", "aaaa0003": "毎15分", "aaaa0004": "2200", "aaaa0005": "0605"}
    if got != want:
        return f"❌ selftest F: --write の後の時刻が違う（期待 {want}・実際 {got}）＝人の書いた時刻を上書きした"
    if any(f.name.startswith("____") for f in (shelf / BIN_BOX).iterdir()):
        return "❌ selftest F: 別名が ____- に崩れた"
    return None


def _selftest_fix_cron(tmp: Path):
    """H: cron のずれた 1 本だけを drift が出す（空白の並びだけ違う行・合っている行は出さない）→ fix_cron が cron の欄だけを直す
    （他の行のバイトは同じ）→ drift 0 → ずれの無い台帳には 1 バイトも書かない → 欄の中に改行が在る台帳は書かない。戻りは失敗の文か None。"""
    shelf = tmp / "H" / SHELF; shelf.mkdir(parents=True)
    led = shelf / BIN_LEDGER
    head = "id,cron,時刻,便,正本,agent,状態,備考\n"
    keep1 = "aaaa0001,5  6 * * *,0605,朝の便,06エージェント資産/x.md,,稼働,人の備考\n"
    keep3 = "aaaa0003,\"0,30 * * * *\",毎30分,見張り,,,稼働,\n"
    led.write_bytes((head + keep1 + "aaaa0002,0 6 * * *,0600,夜の便,06エージェント資産/x.md,,稼働,\n" + keep3).encode("utf-8"))
    clock = tmp / "clockH.json"
    clock.write_text(json.dumps({"schedules": [{"id": "aaaa0001", "cron": "5 6 * * *"}, {"id": "aaaa0002", "cron": "15 7 * * *"},
                                               {"id": "aaaa0003", "cron": "0,30 * * * *"}]}), encoding="utf-8")
    b = drift(shelf, [clock])
    if len(b) != 1 or "aaaa0002" not in b[0] or "15 7 * * *" not in b[0]:
        return f"❌ selftest H: --drift が cron のずれた 1 本だけを出さない（{b}）"
    rc, _ = fix_cron(shelf, [clock])
    got = led.read_bytes().decode("utf-8")
    if rc != 0 or got != head + keep1 + "aaaa0002,15 7 * * *,0600,夜の便,06エージェント資産/x.md,,稼働,\n" + keep3:
        return f"❌ selftest H: --fix-cron が cron の欄だけを直さない（rc {rc}）"
    if drift(shelf, [clock]):
        return "❌ selftest H: --fix-cron の後も --drift が 0 にならない"
    m = led.stat().st_mtime_ns
    if fix_cron(shelf, [clock])[0] != 0 or led.stat().st_mtime_ns != m:
        return "❌ selftest H: ずれの無い台帳に --fix-cron が書いた"
    bad = (head + "aaaa0002,0 6 * * *,0600,夜の便,,,稼働,\"2 行の\n備考\"\n").encode("utf-8")
    led.write_bytes(bad)
    if fix_cron(shelf, [clock])[0] != 2 or led.read_bytes() != bad:
        return "❌ selftest H: 欄の中に改行が在る台帳に --fix-cron が書いた"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schedules", help="時計の控えの代わりに読む JSON（schedules.json か routines.json。既定は自分で見つける）")
    ap.add_argument("--no-refresh", action="store_true", help="控えを読まず、台帳だけで箱を作り直す")
    ap.add_argument("--check", action="store_true", help="検査だけ（引数なしも同じ・何も書かない）")
    ap.add_argument("--write", action="store_true", help="時計の控えで台帳を書き戻し、箱を作り直す（台帳を書くのはこれだけ）")
    ap.add_argument("--selftest", action="store_true", help="負制御")
    ap.add_argument("--drift", action="store_true", help="台帳の 状態・cron と時計の控えのずれだけ数える（書かない）")
    ap.add_argument("--fix-cron", action="store_true", help="台帳の cron の欄だけを時計に合わせる（直す行の物理行だけ・ずれ 0 なら書かない）")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    shelf = ROOT / SHELF
    if not shelf.is_dir():
        print(f"❌ 棚が無い: {shelf}"); return 2
    if a.check or not (a.write or a.no_refresh or a.drift or a.fix_cron):
        if a.schedules:
            print("⚠️ --schedules は --write と一緒のときだけ読む（今は検査だけ）")
        bad = check(shelf)
        print("\n".join(bad) if bad else "✅ 検査 0 件（迷子なし・二重起動なし・実体の居座りなし・稼働の便の時刻の空なし）")
        return 1 if bad else 0
    if a.drift or a.fix_cron:
        srcs = ([Path(a.schedules)] if Path(a.schedules).exists() else []) if a.schedules else clock_states()
        if not srcs:
            print("❌ 取得不能（時計の控えが無い）"); return 2
        try:
            if a.fix_cron:
                rc, msg = fix_cron(shelf, srcs)
                print(msg); return rc
            bad = drift(shelf, srcs)
        except (ValueError, json.JSONDecodeError) as e:
            print(f"❌ 取得不能（時計の控えが読めない: {'・'.join(map(str, srcs))}）: {e}"); return 2
        print("\n".join(bad) if bad else f"✅ ずれ 0 件（台帳の 状態・cron が時計の控え {'・'.join(map(str, srcs))} と一致）")
        return 1 if bad else 0
    if not a.no_refresh:
        srcs = ([Path(a.schedules)] if Path(a.schedules).exists() else []) if a.schedules else clock_states()
        if not srcs:
            # ⛔ ここで 0 件として続けない。台帳の全行が「消えた」に書き換わる。
            want = (a.schedules or os.environ.get("SCHEDULER_STATE")
                    or f"{Path.home() / '.claude' / 'routine' / 'routines.json'}・{Path.home() / '.claude' / 'scheduler' / 'schedules.json'}")
            print(f"❌ 取得不能（時計の控えが無い: {want}）")
            print("   便が本当に 0 本なのか、控えが読めないだけなのか、ここでは区別できない。")
            print("   控えの道が違うなら SCHEDULER_STATE か --schedules で渡す（routines.json もそのまま渡せる）。")
            print("   控えを読まずに箱だけ作り直すなら --no-refresh。")
            return 2
        try:
            added, gone = refresh_from_schedules(shelf, srcs)
        except (ValueError, json.JSONDecodeError) as e:
            print(f"❌ 取得不能（時計の控えが読めない: {'・'.join(map(str, srcs))}）: {e}")
            return 2
        print(f"台帳-便 を更新（出所 {'・'.join(map(str, srcs))}）: 足した {len(added)} 件 {added} / 消えた {len(gone)} 件 {gone}")
    made, skipped = rebuild(shelf)
    print(f"張った link {made} 本")
    for s in skipped:
        print(f"  ⚠️ 張らなかった: {s}")
    bad = check(shelf)
    print("\n".join(bad) if bad else "✅ 検査 0 件")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
