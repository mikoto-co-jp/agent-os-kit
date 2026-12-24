#!/usr/bin/env python3
"""BlueLamp の口（クラウドの MCP）を道具から 1 回撃つ（箱 n=3381）。

`POST https://api.motohi.jp/api/bluelamp/mcp/<mcp_id>/call`（`{tool_name, arguments}`・`X-CLI-Token`）。
身元は機体に入っている BlueLamp CLI のトークン＝席と同じテナントの見え方で撃つ（Claude も口座も要らない）。
🔑 CLI トークンは同梱の `@bluelamp/cli-token` で node の中で読んで使い切る（⛔ 印字・argv・ログに出さない・復号をここへ写さない）。
⛔ 席の機体の口（ローカルの MCP）はここから撃てない（Worker が 404 を返す）。

🔑 `@bluelamp/cli-token` の在り処を決めるのはここ 1 か所（`cli_token_root()`・箱 n=4383）。node の片は env の `BL_CLI_TOKEN_ROOT` だけを読む。
   ⛔ `npm root -g` の 1 本だけで決めない: PATH の先頭の npm が bluelamp の無い node を指す機体が在る（nvm で入れた bluelamp・launchd の PATH）。
   シェルと .mjs からは `python3 scripts/_mcp.py cli-token-root`（bluelamp の置き場）か `cli-token-module`（cli-token そのもの）を撃って受け取る。

テスト用の差し替え: 環境変数 `BL_MCP_STUB=<JSON のファイル>` が在れば、API を撃たずに
`{"<mcp_id>/<tool>": {"status": 200, "text": "...", "error": false}}` から返す（無い鍵は status 0・誤り）。
`.py` なら偽の口として撃つ（標準入力に {mcp, tool, arguments}・標準出力に {status, text, error}）＝書いた物を読み戻す試験に使う。
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys

API = "https://api.motohi.jp/api/bluelamp/mcp/{mcp}/call"

_NODE = r"""
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
const mod = await import(pathToFileURL(createRequire(process.env.BL_CLI_TOKEN_ROOT).resolve("@bluelamp/cli-token")).href);
// 🔑 塊をつないでから文字列にする（`body += c` は塊ごとに文字列にする＝多バイト文字が塊の境目で割れて U+FFFD に化ける・箱 n=3904 で本文 2 か所が化けて保存された）
const parts = []; for await (const c of process.stdin) parts.push(c); const body = Buffer.concat(parts).toString("utf8");
const res = await fetch(process.env.BL_MCP_API, { method: "POST", signal: AbortSignal.timeout(Number(process.env.BL_MCP_TIMEOUT_MS)),
  headers: { "X-CLI-Token": mod.readCliTokenSync(), "Content-Type": "application/json" }, body });
const raw = await res.text();
let text = raw, isError = res.status !== 200;
try { const j = JSON.parse(raw); const c = j.content ?? j.data?.content; if (Array.isArray(c)) text = c.map((q) => q.text).join("\n");
      if (j.isError === true || j.data?.isError === true || j.success === false) isError = true; } catch {}
console.log(JSON.stringify({ status: res.status, text, isError }));
"""


class McpError(Exception):
    """口が撃てなかった（node が動かない・応答が読めない）。⛔ 撃てなかった物を「切れた」にも「生きている」にもしない。"""


_MOD = ("node_modules", "@bluelamp", "cli-token")


def _node_version(p: str) -> tuple:
    """versions/node/v20.19.0/… の版を数で返す（⛔ 文字の順だと v9 が v20 より新しくなる）。読めない名前は一番古い扱い。"""
    return _ver(p.split(os.sep)[-4])


def _candidates():
    """bluelamp の置き場の候補（順に試す）。⛔ 版番号・利用者のパスを書かない（expanduser と glob で引く）。"""
    if os.environ.get("BL_CLI_TOKEN_ROOT"):
        yield os.environ["BL_CLI_TOKEN_ROOT"]
    # 艦隊の機体なら必ず在る orchestrator 同梱の cli-token（箱 n=60）。launchd の最小の PATH でも、
    #   node を Homebrew・nvm 以外（volta・fnm・独自の npm prefix 等）で入れた機体でも見つかる。下の候補は残す（orchestrator の無い機体のため）
    yield os.path.expanduser("~/.claude/mcp-servers/monster-orchestrator")
    # PATH に在る node の 1 本ずつ＝<prefix>/bin/node の <prefix>/lib/node_modules（npm を起動しない）
    for d in os.environ.get("PATH", "").split(os.pathsep):
        n = os.path.join(d, "node")
        if d and os.access(n, os.X_OK):
            yield os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(n))), "lib", "node_modules", "bluelamp")
    nvm = os.environ.get("NVM_DIR") or os.path.expanduser("~/.nvm")
    yield from sorted(glob.glob(os.path.join(nvm, "versions", "node", "*", "lib", "node_modules", "bluelamp")), key=_node_version, reverse=True)
    for pre in ("/opt/homebrew", "/usr/local", "/usr"):
        yield os.path.join(pre, "lib", "node_modules", "bluelamp")
    # npm の prefix を書き替えた機体（~/.npm-global 等）＝最後に npm に聞く
    npm = shutil.which("npm")
    if npm:
        try:
            r = subprocess.run([npm, "root", "-g"], capture_output=True, text=True, timeout=20)
            if r.returncode == 0 and r.stdout.strip():
                yield os.path.join(r.stdout.strip(), "bluelamp")
        except (OSError, subprocess.TimeoutExpired):
            pass


def _ver(s: str) -> tuple:
    """"v22.11.0" を数で返す（⛔ 文字の順だと v9 が v22 より新しくなる）。読めない名前は一番古い扱い。"""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", s)
    return tuple(int(x) for x in m.groups()) if m else (-1,)


_NODE_FIXED = ("/opt/homebrew/bin/node", "/usr/local/bin/node")   # launchd の PATH にも並ぶ Mac の 2 か所


def node_bin(prefer: str | None = None) -> str:
    """撃つ node の絶対の道（箱 n=5219）。順: prefer（呼び手の設定）→ FLEET_OFFICE_NODE → MONSTER_NODE_BIN → PATH →
    /opt/homebrew/bin → /usr/local/bin → nvm の一番新しい版（NVM_DIR か ~/.nvm）。撃てる物の最初を返す。
    🔑 launchd・cron の素の PATH には nvm の置き場が無い＝名前だけで撃つと nvm だけの機体で FileNotFoundError（会員の報告）。
    見つからなければ "node"（名前のまま＝撃てば今までどおり落ちる・⛔ 隠さない）。"""
    nvm = os.environ.get("NVM_DIR") or os.path.expanduser("~/.nvm")
    nvms = sorted(glob.glob(os.path.join(nvm, "versions", "node", "*", "bin", "node")),
                  key=lambda n: _ver(n.split(os.sep)[-3]), reverse=True)
    for c in (prefer, os.environ.get("FLEET_OFFICE_NODE"), os.environ.get("MONSTER_NODE_BIN"), shutil.which("node"),
              *_NODE_FIXED, *nvms):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return "node"


def cli_token_root() -> str:
    """`@bluelamp/cli-token` を抱えた bluelamp の置き場（末尾 /）。見つからなければ McpError（試した数を添える）。"""
    tried = []
    for c in _candidates():
        c = os.path.abspath(os.path.expanduser(c))
        if c in tried:
            continue
        tried.append(c)
        if os.path.isfile(os.path.join(c, *_MOD, "package.json")):
            return c + os.sep
    raise McpError(f"@bluelamp/cli-token が見つからない（候補 {len(tried)} か所を試した・BL_CLI_TOKEN_ROOT で渡せる）")


def cli_token_module() -> str:
    """`@bluelamp/cli-token` そのものの置き場（require に渡す形）。"""
    return os.path.join(cli_token_root(), *_MOD)


def cli_token_env() -> dict:
    """他の道具の node の片に足す env。見つからなければ空＝片の中の createRequire が落ちて、呼び手が自分の「撃てない」の形で扱う。"""
    try:
        return {"BL_CLI_TOKEN_ROOT": cli_token_root()}
    except McpError:
        return {}


IDENTITY_DEFAULT = "既定"   # 名義を分ける前の札の置き場（~/.musuhi）を指す語。whoami の「🪪 名義: 既定」と同じ語
_IDENTITY_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")   # cli-token の IDENTITY_NAME と同じ字（パスを作る＝区切り・.. を通さない）


def identity_musuhi_dir(name: str) -> str:
    """名義（箱 n=5011 の名義の表の名前・または 既定）→ その札の置き場。置き場の決め方は cli-token の identity.js と同じ
    （HOME（Windows は USERPROFILE）の下の .musuhi・名義は .musuhi/identities/<名義>）。字が合わなければ McpError。"""
    home = os.environ.get("USERPROFILE" if os.name == "nt" else "HOME") or os.path.expanduser("~")
    base = os.path.join(home, ".musuhi")
    if name == IDENTITY_DEFAULT:
        return base
    if not _IDENTITY_NAME.match(name or ""):
        raise McpError(f"名義の名前の字が合わない（{IDENTITY_DEFAULT} か英数字と . _ - の 64 字まで）")
    return os.path.join(base, "identities", name)


def identity_env(name: str | None) -> dict:
    """node の片をその名義の札で撃つための env（箱 n=5217）。名義を書かない（None・空）なら空＝今どおり置き場（cwd）の名義。
    🔑 cli-token は env の BLUELAMP_MUSUHI_DIR を名義の表より先に見る＝ここで渡せば表に依らずその名義の札を読む。
    札の置き場が無ければ McpError（⛔ 黙って既定の名義へ落とさない＝落とすと分けた名義が混ざる）。⛔ 札の値はここで読まない。"""
    if not name:
        return {}
    d = identity_musuhi_dir(name)
    if not os.path.isdir(d):
        raise McpError(f"名義 {name} の札の置き場が無い（その名義で bluelamp にログインしていない）")
    return {"BLUELAMP_MUSUHI_DIR": d}


def node_env(**extra) -> dict:
    """node の片に渡す env（BL_CLI_TOKEN_ROOT を決めて入れる）。"""
    return {**os.environ, "BL_CLI_TOKEN_ROOT": cli_token_root(), **extra}


def call(mcp: str, tool: str, args: dict | None = None, timeout: int = 60) -> tuple[int, str, bool]:
    """(HTTP の status, 応答の本文, 口が誤りを返したか) を返す。本文は MCP の content の text を繋いだ物（JSON なら JSON の文字列）。
    誤り＝HTTP が 200 でない・MCP の isError・`success: false`。"""
    stub = os.environ.get("BL_MCP_STUB")
    if stub and stub.endswith(".py"):
        p = subprocess.run([sys.executable, stub], input=json.dumps({"mcp": mcp, "tool": tool, "arguments": args or {}}),
                           capture_output=True, text=True, encoding="utf-8")
        if p.returncode:
            raise McpError(f"偽の口が落ちた: {p.stderr[-300:]}")
        got = json.loads(p.stdout)
        return got["status"], got["text"], got["error"]
    if stub:
        with open(stub, encoding="utf-8") as f:
            got = json.load(f).get(f"{mcp}/{tool}")
        if got is None:
            return 0, "差し替えに無い", True
        return got.get("status", 200), got.get("text", ""), bool(got.get("error", got.get("status", 200) != 200))
    body = json.dumps({"tool_name": tool, "arguments": args or {}}, ensure_ascii=False)
    try:
        p = subprocess.run([node_bin(), "--input-type=module", "-e", _NODE], input=body, capture_output=True, text=True, encoding="utf-8",
                           timeout=timeout + 15, env=node_env(BL_MCP_API=API.format(mcp=mcp),
                                                                  BL_MCP_TIMEOUT_MS=str(timeout * 1000)))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise McpError(f"node が撃てない: {e}")
    if p.returncode:
        raise McpError(f"node rc={p.returncode}: {' '.join(p.stderr.split())[:200]}")
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise McpError(f"応答が読めない: {p.stdout.strip()[:200]}")
    return out["status"], out["text"], bool(out.get("isError"))


if __name__ == "__main__":
    # シェルと .mjs の呼び手へ置き場を渡す口（パスは秘密ではない・トークンは出さない）
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what not in ("cli-token-root", "cli-token-module"):
        print("使い方: python3 _mcp.py cli-token-root|cli-token-module", file=sys.stderr)
        sys.exit(2)
    try:
        print(cli_token_root() if what == "cli-token-root" else cli_token_module())
    except McpError as e:
        print(e, file=sys.stderr)
        sys.exit(1)
