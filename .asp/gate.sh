#!/usr/bin/env bash
# ⚠️ 由 `asp render gate` 產生 — 勿手改(單一事實源:asp-gate.yaml)
# source sha256: 2d0071e3a1c0440d6b40ad1c6bacf77470d11a90b6f7cd5dfb76d0c8773e5f91
# renderer sha256: 79afcad25c856c7376762fa998fa81a161cd81254a629e7b1d17560d665ec0b6
# ↑ 渲染器座標(#605):src/asp_cli/render.py+schema.py 的內容雜湊——asp-gate.yaml 沒動而渲染器動了時,只有這一行會變
# gate 子集:lint, gitleaks, commit-format, render-drift, vendor-verify
set -u
if [ -n "${ASP_GATE_MARKERS:-}" ] && [ -z "${ASP_GATE_NONCE_FILE:-}" ]; then
  _nf="$(mktemp "${TMPDIR:-/tmp}/asp-gate-nonce.XXXXXX" 2>/dev/null)" || _nf="${TMPDIR:-/tmp}/asp-gate-nonce.$$"
  if printf '%s' "${ASP_GATE_MARKERS}" > "$_nf" 2>/dev/null; then
    unset ASP_GATE_MARKERS
    export ASP_GATE_NONCE_FILE="$_nf"
    _sh="${BASH:-}"
    case "$_sh" in /*) ;; *) _sh="/bin/bash" ;; esac
    exec "$_sh" "$0" "$@"
  fi
  rm -f "$_nf" 2>/dev/null || true
  if [ "${ASP_GATE_REQUIRE_NONDUMPABLE:-}" != "1" ]; then echo "⚠️  標記 nonce 搬不進一次性檔(TMPDIR 寫不進?),本趟降級回 environ 投遞——標記照印、判定不變,而會執行受檢卷內容的檢查這一趟讀得回它(#1618 已記的邊界)"; fi
fi
_GATE_NONCE="${ASP_GATE_MARKERS:-}"
if [ -n "${ASP_GATE_NONCE_FILE:-}" ]; then
  _nfd="${ASP_GATE_NONCE_FILE%/*}"
  _nfb="${ASP_GATE_NONCE_FILE##*/}"
  if [ "$_nfd" = "${TMPDIR:-/tmp}" ] && [ "${_nfb#asp-gate-nonce.}" != "$_nfb" ]; then
    _GATE_NONCE="$(cat "${ASP_GATE_NONCE_FILE}" 2>/dev/null || true)"
    rm -f "${ASP_GATE_NONCE_FILE}" 2>/dev/null || true
  else
    echo "⚠️  標記 nonce 的一次性檔那一格指到本渲染物的命名空間之外(不是 TMPDIR 下帶 asp-gate-nonce. 前綴的那一份),故**不讀**它——那個檔的內容不進 gate 的輸出;本趟標記一行都不印,判定與退出碼不變(#1701)"
  fi
fi
_GATE_NONDUMP_REQ="${ASP_GATE_REQUIRE_NONDUMPABLE:-}"
unset ASP_GATE_REQUIRE_NONDUMPABLE
_GATE_REFUSE=0
_GATE_REFUSE_CAUSE=""
_GATE_REFUSE_FORM=""
if [ -n "$_GATE_NONCE" ] && [ "$_GATE_NONDUMP_REQ" = "1" ]; then
  if [ "$EUID" = "0" ]; then
    _GATE_REFUSE=1; _GATE_REFUSE_CAUSE="gate 以 root 跑,受檢步驟也是 root(#1710)"
    _GATE_REFUSE_FORM="root"
    echo "⛔ gate 以 root(EUID 0)跑——受檢步驟同樣是 root,讀得到 gate 的一切;本趟一支檢查都不跑(#1710)"
  elif [ "$$" != "1" ]; then
    _GATE_REFUSE=1; _GATE_REFUSE_CAUSE="gate 不是容器的 PID 1(例如帶了 --init;#1710)"
    _GATE_REFUSE_FORM="not-pid1"
    echo "⛔ gate 不是容器的 PID 1(例如 --init)——PID 1 那一支可被同 uid 讀取、收尾的 kill 也不會發動;本趟一支檢查都不跑(#1710)"
  elif [ ! -e "/proc/$$/mem" ] || [ -O "/proc/$$/mem" ]; then
    _GATE_REFUSE=1; _GATE_REFUSE_CAUSE="gate 行程可被同 uid 讀取(dumpable;#1710)"
    _GATE_REFUSE_FORM="dumpable"
    echo "⛔ gate 行程可被同 uid 讀取(dumpable)——受檢步驟讀得到 nonce、寫得進 gate 的 stdout;本趟一支檢查都不跑(#1710:入口不是 root 擁有的 0111 bash,或宿主 suid_dumpable=1)"
  elif [ -n "${ASP_GATE_MARKERS:-}" ]; then
    _GATE_REFUSE=1; _GATE_REFUSE_CAUSE="nonce 仍在 environ 裡(降級投遞;#1710)"
    _GATE_REFUSE_FORM="degraded-nonce"
    echo "⛔ 標記 nonce 走了降級投遞(仍在 environ 裡),gate exec 出去的子行程讀得到它;容器路徑在這一形下一支檢查都不跑(#1710)"
  fi
fi
STRICT="${ASP_GATE_STRICT:-0}"
WARNINGS=0
UNRUN_BLOCKERS=0
UNRUN_IDS=""
RED_BLOCKERS=0
RED_IDS=""
UNRUN_FAILCLOSED=0
ALL_CHECKS=('lint:yaml' 'lint:markdown' 'gitleaks' 'commit-format' 'render-drift' 'vendor-verify')
_SUM_SEEN=" "

# ---- 可觀測性(全部 env-guarded;未設 GITHUB_* 時本機輸出逐字不變)----
_on_actions() { [ "${GITHUB_ACTIONS:-}" = "true" ]; }
_group()    { if _on_actions; then echo "::group::$1"; fi; }
_endgroup() { if _on_actions; then echo "::endgroup::"; fi; }
_ann() {  # level id message —— 失敗浮到 PR conversation 與 Checks 分頁
  if _on_actions; then printf '::%s title=%s::%s\n' "$1" "$2" "$3"; fi
}
_sum() {  # id 結果 —— 同一 id 只記一列
  case "$_SUM_SEEN" in *" $1 "*) return 0 ;; esac
  _SUM_SEEN="$_SUM_SEEN$1 "
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    printf '| %s | %s |\n' "$1" "$2" >> "$GITHUB_STEP_SUMMARY"
  fi
}
_sum_open() {
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    { echo "### gate 檢查"; echo; echo "| check | 結果 |"; echo "| --- | --- |"; } >> "$GITHUB_STEP_SUMMARY"
  fi
}
_sum_close() {  # 整份沒跑完時,剩下沒跑的那幾支要在表格裡看得見
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    for _c in "${ALL_CHECKS[@]}"; do
      case "$_SUM_SEEN" in *" $_c "*) continue ;; esac
      printf '| %s | ⛔ 未執行(gate 未跑完) |\n' "$_c" >> "$GITHUB_STEP_SUMMARY"
    done
  fi
}
_sum_open
trap _sum_close EXIT

# ---- 機器標記(#683;僅在 ASP_GATE_MARKERS 非空時印;#1618:每一行帶該格的值 = 本次執行的 nonce)----
_marks_on() { [ -n "$_GATE_NONCE" ]; }
_mark() {  # id sev rc status —— 代發路徑據此答出「哪一支紅」
  if _marks_on; then printf 'asp:gate-check/%s id=%s sev=%s rc=%s status=%s\n' "$_GATE_NONCE" "$1" "$2" "$3" "$4"; fi
}
# 該支檢查的原始輸出夾在兩行之間——diagnostics 本身是多行且不受控,沒有邊界就只能猜它在哪裡結束。
_out_begin() { if _marks_on; then printf 'asp:gate-out-begin/%s %s\n' "$_GATE_NONCE" "$1"; fi; }
_out_end() { if _marks_on; then printf 'asp:gate-out-end/%s %s\n' "$_GATE_NONCE" "$1"; fi; }
_refuse_mark() {  # form —— 拒跑的實際成因(#1762;四形各一個碼)
  if _marks_on; then printf 'asp:gate-refuse/%s form=%s\n' "$_GATE_NONCE" "$1"; fi
}

_run_untrusted() {  # 受檢方控制的命令 —— 一律在 nonce 之外執行(#1618)
  ( unset ASP_GATE_MARKERS ASP_GATE_NONCE_FILE; "$@" )
}

_reap_untrusted() {  # id —— 受檢步驟留下的行程一律收掉(#1710;只在容器形)
  if [ "$_GATE_NONDUMP_REQ" = "1" ] && [ -n "$_GATE_NONCE" ] && [ "$$" = "1" ] && [ "$PPID" = "0" ]; then
    local p n=0
    for p in /proc/[0-9]*; do
      case "${p#/proc/}" in 1) ;; *) n=$((n+1)) ;; esac
    done
    kill -KILL -1 2>/dev/null || true
    if [ "$n" -gt 0 ]; then
      echo "⚠️  $1:收掉受檢步驟留下的 $n 個行程(#1710)"
      printf 'asp:gate-reap/%s id=%s n=%s\n' "$_GATE_NONCE" "$1" "$n"
    fi
  fi
}

skip() { echo "⏭  $1: 略過($2)"; _sum "$1" "⏭ 略過"; }

_blocker_red() {  # id —— 一支 blocker 判紅:記帳,不早退(#1139)
  RED_BLOCKERS=$((RED_BLOCKERS+1))
  RED_IDS="$RED_IDS $1"
}

_unrun_blocker() {  # id 成因 failclosed —— 一支 blocker 級檢查沒跑成(#654)
  # 「沒跑」與「跑了、通過」在判定上不等價,故不得共用結論行與退出碼。
  # 本函式是**唯一**的入口:缺工具那條、前置條件缺席那條都走它,
  # 新增一支宣告了前置條件的 blocker 因此不必再登記一次。
  UNRUN_BLOCKERS=$((UNRUN_BLOCKERS+1))
  UNRUN_IDS="$UNRUN_IDS $1"
  _sum "$1" "⛔ 未執行(blocker)"
  if [ "$3" = "1" ]; then
    UNRUN_FAILCLOSED=1
    _ann error "$1" "blocker 未執行($2)——已宣告前置條件,整份不放行"
  else
    _ann warning "$1" "blocker 未執行($2)——gate 對這個面向什麼都沒保證"
  fi
}

missing_blocker() {  # id 腳本路徑 —— blocker 級檢查不得因缺檔而停用
  _ann error "$1" "檢查腳本缺席($2)——blocker 級檢查不得因缺檔而停用"
  _sum "$1" "❌ 檢查腳本缺席"
  _mark "$1" blocker 1 missing
  echo "❌ BLOCKER $1: 檢查腳本缺席($2)——blocker 級檢查不得因缺檔而停用"
  _blocker_red "$1"
}

# asp 側設定的絕對路徑(#805):`workdir: proj` 的支在 `in_proj` 的 `cd`
# 之後執行,相對路徑那時落在**受檢工作卷**——故在換目錄之前解析一次。
ASP_GATE_HOME_ABS="$(cd "${ASP_GATE_HOME:-.}" 2>/dev/null && pwd)" || ASP_GATE_HOME_ABS=""
if [ -z "$ASP_GATE_HOME_ABS" ]; then
  echo "❌ 進不去 gate home(ASP_GATE_HOME=${ASP_GATE_HOME:-.})——asp 側設定的絕對路徑解不出來,fail-closed(退回相對路徑等於改讀受檢方自己那一份)"
  exit 1
fi

require_inputs() {  # id severity 前置條件... —— 缺席即依 severity 處置(路徑 #587;cmd:<工具> #631)
  local id="$1" sev="$2"; shift 2
  if [ "$_GATE_REFUSE" = "1" ]; then return 0; fi
  local p missing=""
  for p in "$@"; do
    case "$p" in
      cmd:*) if ! command -v "${p#cmd:}" >/dev/null 2>&1; then missing="$missing ${p#cmd:}(工具未安裝)"; fi ;;
      *) if [ ! -e "$p" ]; then missing="$missing $p"; fi ;;
    esac
  done
  if [ -z "$missing" ]; then return 0; fi
  if [ "$sev" = "blocker" ]; then
    _unrun_blocker "$id" "前置條件缺席(${missing# })" 1
    _mark "$id" "$sev" 1 missing
    echo "⛔ BLOCKER $id: 前置條件缺席(${missing# })——規則庫缺席是該有的東西不見了,工具缺席是這台機器沒裝;blocker 級兩者皆不得略過(略過等於這支檢查在這台機器上不存在),故本支**未執行**且整份不放行(結論行與退出碼說出來,不在這裡早退)"
    return 1
  fi
  skip "$id" "前置條件缺席(${missing# })"
  _mark "$id" "$sev" 200 missing
  return 1
}

_esc_untrusted() {  # 受檢方控制的字串 → 單行形(#901):目錄名帶換行即可偽造一行機器標記
  local q
  q="$(printf '%q' "$1")"
  q="${q//$'\u0085'/\\u0085}"
  q="${q//$'\u2028'/\\u2028}"
  q="${q//$'\u2029'/\\u2029}"
  printf '%s' "$q"
}

_trusted_target() {  # id 工具 ref 相對路徑 角色 [缺席時多說一句] —— 回 0 = 與 base 逐位元組相同
  local id="$1" tool="$2" ref="$3" rel="$4" role="$5" hint="${6:-}"
  local f="${ASP_GATE_PROJ:-.}/$rel" erel blob rc
  erel="$(_esc_untrusted "$rel")"
  if [ ! -e "$f" ]; then
    echo "❌ $id: 受檢物裡找不到 $erel——$tool 的$role指不出一份看得到的檔"
    if [ -n "$hint" ]; then echo "   $hint"; fi
    return 1
  fi
  if [ -L "$f" ] || [ ! -f "$f" ]; then
    echo "❌ $id: 受檢物的 $erel 是連結或不是一般檔——不跟隨連結去讀宿主的檔,也不去讀一個會卡住的 FIFO"
    return 1
  fi
  if ! GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 git -C "${ASP_GATE_PROJ:-.}" cat-file -e "${ref}:${rel}" 2>/dev/null; then
    echo "❌ $id: 受檢物多了一份 base($ref)沒有的 $tool $role:$erel"
    return 1
  fi
  blob="$(mktemp "${TMPDIR:-/tmp}/asp-gate-base-blob.XXXXXX" 2>/dev/null)" || blob=""
  if [ -z "$blob" ]; then
    echo "❌ $id: 取不出 base($ref)那一份 $erel——暫存檔造不出來(TMPDIR 寫不進?),fail-closed 判紅"
    return 1
  fi
  GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 git -C "${ASP_GATE_PROJ:-.}" show "${ref}:${rel}" > "$blob" 2>/dev/null; rc=$?
  if [ "$rc" -ne 0 ]; then
    rm -f "$blob"
    echo "❌ $id: 取不出 base($ref)那一份 $erel(show 子命令退出碼 $rc)——取不出來不等於相同,fail-closed 判紅"
    return 1
  fi
  if ! cmp -s "$blob" "$f"; then
    rm -f "$blob"
    echo "❌ $id: 受檢物的 $erel 與 base($ref)那一份不同——那是受檢方自己寫的$role"
    return 1
  fi
  rm -f "$blob"
  return 0
}

_config_refs() {  # 受檢卷 設定相對路徑 引用欄位 —— 引用面剖析器(#900)
  local py
  for py in "${ASP_GATE_PYTHON:-}" "${ASP_GATE_HOME_ABS:-.}/.venv/bin/python3" "${ASP_GATE_HOME_ABS:-.}/.venv/bin/python" python3; do
    [ -n "$py" ] || continue
    if [ "$py" != python3 ]; then
      case "$py" in /*) ;; *) continue ;; esac
      [ -x "$py" ] || continue
    fi
    "$py" -I -c 'import sys' >/dev/null 2>&1 || continue
    "$py" -I - "$1" "$2" "$3" <<'ASP_CONFIG_REFS_PY'
import json
import os
import sys

_BANNED_RANGES = (
    (0x200B, 0x200B), (0x2060, 0x2060), (0xFEFF, 0xFEFF),
    (0x202A, 0x202E), (0x2066, 0x2069), (0x2061, 0x2064),
    (0x180E, 0x180E), (0x115F, 0x1160), (0x3164, 0x3164),
    (0xE0000, 0xE007F), (0xE0100, 0xE01EF), (0x200E, 0x200F),
    (0x061C, 0x061C), (0x034F, 0x034F), (0x206A, 0x206F),
    (0xFFF9, 0xFFFB), (0x0600, 0x0605), (0x06DD, 0x06DD),
    (0x070F, 0x070F), (0x0890, 0x0891), (0x08E2, 0x08E2),
    (0x17B4, 0x17B5), (0x180B, 0x180D), (0x180F, 0x180F),
    (0x2065, 0x2065), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8),
    (0x110BD, 0x110BD), (0x110CD, 0x110CD), (0x13430, 0x1343F),
    (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0xE0080, 0xE00FF),
    (0xE01F0, 0xE0FFF),
)
_BANNED = frozenset(cp for lo, hi in _BANNED_RANGES for cp in range(lo, hi + 1))


def printable_safe(c):
    # 「這個字元印出去人讀得到嗎」(#1627)。兩族一次問完:`str.isprintable()`
    # 為假的(Cc / Cf / Zl / Zp / Zs …),與 **`_BANNED` 上的隱形碼位**。
    # 後者是必要的第二半:Python 的「可列印」問的是 general category,而判紅的
    # 那一族裡有 251 個碼位是 `Mn` / `Lo`(U+17B4–17B5、U+180B–180D、U+180F、
    # U+FFA0、U+3164、U+115F–1160、U+034F、VS17–256)——它們在 Python 眼中
    # 可列印,修前因此原樣穿過本片段的兩個出口而渲染時人眼看不到(#1615 同族)。
    # `_BANNED_RANGES` 是**渲染期**自 `.asp/checks/unicode_safety.py` 的
    # `BANNED_RANGES` 展開寫進來的(2026-11-19 使用者裁定 ①(a)):本片段以
    # `python3 -I` 自 stdin 跑,import 不到 asp_cli,故事實源留在那一份檔、
    # 這裡只放它的渲染期複本,漂移由 `render-drift` 與逐位元組的渲染物測試承接。
    return c.isprintable() and ord(c) not in _BANNED


def esc(s):
    # 嵌進本片段**自己寫的散文**裡的受檢方字串(#901 × #900):人讀不到的字元
    # (`printable_safe` 為假——含 `str.splitlines()` 切行的全部十個與判紅的隱形
    # 碼位)一律轉成 `\xNN` / `\uNNNN`。
    # 片段吐出的**每一行**都經它(`emit()` 的最後一道,#912 複審 F1):`ref` /
    # `remote` 的值若含這類字元,`emit()` 先改判 `bad` 再以它印出,值裡的 `\n`
    # 因此切不出假的協定行;bash 端印純值時另過 `_esc_untrusted`(兩層互為備援)。
    # 散文不整句過 `%q`:那樣每個空白都多一條反斜線,讀不下去。
    return "".join(c if printable_safe(c) else ascii(c)[1:-1] for c in str(s))


def emit(kind, text):
    # **協定行的唯一出口**(#901 × #900 複審 F1)。協定是逐行的:bash 以 `read`
    # 按 `\n` 切,gate 輸出的下游以 `str.splitlines()` 切。一行帶不可列印字元,
    # 就能被切出一行**假的協定行**(`ref d\nbad \v<標記>` → bash 讀到一行 `bad`)
    # 或一行假的機器標記。故在這裡一次守住,不靠每個呼叫點各自記得:
    # `ref` / `remote` 的值(含解析後的路徑——設定檔所在目錄也會帶進來)含任何
    # 不可列印字元 → 改判 `bad`(fail-closed,值以 esc() 印);每一行最後再過一次
    # esc()(對已處置的散文是 no-op)。之後每一行都只含可列印字元。
    if kind != "bad" and not text.isprintable():
        kind, text = "bad", ("%s 含不可列印字元(分行字元等)——協定是逐行的,這種值會被切成"
                             "別的行,判不了" % esc(text))
    # 第二族(#1627):Python 判「可列印」而本 repo 判紅的隱形碼位。與上面那一道
    # **分開兩句**:病不同(那一句說的是「這個值會被切成別的行」,這一句說的是
    # 「這個值裡有人眼讀不到的字元」),補救動作也不同,合成一句會讓兩種下一步
    # 讀起來像同一件事。同樣 fail-closed 改判 `bad`,值以 esc() 印成可見形。
    if kind != "bad" and any(ord(c) in _BANNED for c in text):
        kind, text = "bad", ("%s 含人眼讀不到的隱形碼位(unicode-safety 判紅的那一族)"
                             "——比對得出的結論沒有人驗得了,判不了" % esc(text))
    print(kind + " " + esc(text))


proj, rel = sys.argv[1], sys.argv[2]
fields = {}
for item in sys.argv[3].split(","):
    if item:
        name, _, mode = item.partition(":")
        fields[name] = mode or "path"
path = os.path.join(proj, rel)
try:
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
except (OSError, UnicodeDecodeError) as exc:
    sys.stderr.write("   %s 讀不出來或不是 UTF-8 文字:%s\n" % (esc(rel), esc(exc)))
    raise SystemExit(1)

if rel.endswith((".yaml", ".yml")):
    try:
        import yaml
    except ImportError:
        sys.stderr.write("   剖析 YAML 設定要 pyyaml,這支直譯器沒有\n")
        raise SystemExit(1)
    try:
        doc = yaml.safe_load(text)
    except Exception as exc:
        sys.stderr.write("   %s 的 YAML 剖析失敗:%s\n" % (esc(rel), esc(exc)))
        raise SystemExit(1)
else:
    # JSONC:逐字元掃過去。字串裡的 `//`、`/*` 與 `,]` 都不是語法,故註解與尾逗號
    # 走同一支掃描,不用 regex 一刀切(regex 會把字串值裡的 `,]` 也吃掉,於是比對
    # 的是另一個檔名)。尾逗號的判法:記住上一個有意義的字元若是逗號,它在 `out`
    # 裡的位置;下一個有意義的字元是 `}` / `]` 就把那個逗號拿掉。
    out = []
    comma = None
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    break
                j += 1
            out.append(text[i:j + 1])
            comma = None
            i = j + 1
            continue
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                sys.stderr.write("   %s 的 JSONC 註解沒有結束\n" % esc(rel))
                raise SystemExit(1)
            i = j + 2
            continue
        if ch in "}]" and comma is not None:
            out[comma] = ""
        if not ch.isspace():
            comma = len(out) if ch == "," else None
        out.append(ch)
        i += 1
    try:
        doc = json.loads("".join(out))
    except Exception as exc:
        sys.stderr.write("   %s 的 JSON/JSONC 剖析失敗:%s\n" % (esc(rel), esc(exc)))
        raise SystemExit(1)

values = []


def collect(node, mode):
    if isinstance(node, str):
        values.append((node, mode))
    elif isinstance(node, list):
        for item in node:
            collect(item, mode)
    elif isinstance(node, dict):
        for item in node.values():
            collect(item, mode)


def walk(node):
    # **遞迴找欄位名**而不只看頂層:markdownlint-cli2 的 `extends` 住在 `config` /
    # `overrides[].config` 底下。多收幾個同名欄位只會更嚴,不會放行。
    if isinstance(node, dict):
        for key, item in node.items():
            if key in fields:
                collect(item, fields[key])
            else:
                walk(item)
    elif isinstance(node, list):
        for item in node:
            walk(item)


walk(doc)
projabs = os.path.abspath(proj)
cfgdir = os.path.dirname(os.path.join(projabs, rel))
for value, mode in dict.fromkeys(values):
    # 值**不修剪**:工具拿到的就是這個字串,`"./x.js "` 指的是名字帶空白的那個檔,
    # 修剪了就比到另一個檔。
    if not value.strip():
        emit("bad", "引用欄位裡有一筆空白或空字串")
        continue
    if "\n" in value or "\r" in value:
        emit("bad", "引用值含換行,判不了")
        continue
    if value.startswith(("http://", "https://")):
        emit("remote", value)
        continue
    if "://" in value or value.startswith(("npm:", "jsr:", "data:")):
        emit("bad", "%s 不是本機路徑——npm / jsr / file 這類 specifier 自受檢卷的"
              " node_modules 或絕對路徑解析,受檢方寫得到那裡" % esc(value))
        continue
    if value.startswith("~"):
        emit("bad", "%s 指向執行者的家目錄(宿主的檔),不在受檢卷內" % esc(value))
        continue
    if mode == "module" and not value.startswith(("./", "../", "/")):
        # node 的 require.resolve 對不以 ./ ../ / 開頭的值走 node_modules 查找,
        # 找到就不再看 `<設定檔目錄>/<值>`(#900 合併前複審 F1)。
        emit("bad", "%s 是裸 specifier——這一欄先走 node 的模組查找(先找 node_modules/%s,"
              "找不到才退回相對路徑),受檢方在 node_modules 放一份同名檔就換掉被載入的碼;"
              "要比對請寫成 ./ 開頭的相對路徑" % (esc(value), esc(value)))
        continue
    cand = value
    at = value.rfind("@")
    if mode == "checksum" and at > 0 and value[:at].endswith((".wasm", ".json")):
        cand = value[:at]   # dprint 的 `<路徑>@<checksum>`(parse_checksum_path_or_url)
    cand = cand if os.path.isabs(cand) else os.path.join(cfgdir, cand)
    inside = os.path.relpath(os.path.normpath(cand), projabs)
    if inside == os.pardir or inside.startswith(os.pardir + os.sep) \
            or os.path.isabs(inside):
        emit("bad", "%s 解析後落在受檢卷外(%s)——比不了" % (esc(value), esc(cand)))
        continue
    emit("ref", inside)
ASP_CONFIG_REFS_PY
    return $?
  done
  echo "   取不到可信的剖析器(ASP_GATE_PYTHON / gate home 的 .venv / PATH 的 python3 皆不可用)——受檢卷的直譯器刻意不進候選(#797)" >&2
  return 1
}

_trusted_refs() {  # id 工具 ref 設定相對路徑 引用欄位 —— 回 0 = 引用面乾淨
  local id="$1" tool="$2" ref="$3" fields="$5"
  local proj="${ASP_GATE_PROJ:-.}" bad=0 cur out line kind payload seen=" $4 "
  local -a queue=("$4")
  if [ -z "$fields" ]; then return 0; fi
  while [ "${#queue[@]}" -gt 0 ]; do
    cur="${queue[0]}"; queue=("${queue[@]:1}")
    case "$cur" in *.json|*.jsonc|*.yaml|*.yml) ;; *) continue ;; esac
    if ! out="$(_config_refs "$proj" "$cur" "$fields")"; then
      echo "❌ $id: 讀不出受檢物的 $(_esc_untrusted "$cur") 裡的引用欄位($fields)——fail-closed 判紅(成因見上一行)"
      echo "   驗不了不等於通過:宣告了受檢面卻算不出來時不冒充放行(同 require_inputs 對規則庫缺席的處置,#587)"
      bad=1; continue
    fi
    while IFS= read -r line; do
      kind="${line%% *}"; payload="${line#"$kind"}"; payload="${payload# }"
      [ -n "$kind" ] || continue
      case "$kind" in
        ref)
          if ! _trusted_target "$id" "$tool" "$ref" "$payload" "設定引用的本機檔" \
              "引用值指到的檔不在受檢卷裡時,markdownlint 的 extends 會退回 node 的模組查找(受檢卷的 node_modules,受檢方寫得到),故一律判紅並交人"; then
            bad=1
          else
            case "$seen" in
              *" $payload "*) ;;
              *) seen="$seen$payload "; queue+=("$payload") ;;
            esac
          fi
          ;;
        remote)
          echo "⚠️  $id: 未比對 $tool 設定 $(_esc_untrusted "$cur") 的遠端引用:$(_esc_untrusted "$payload")"
          echo "   遠端引用下載的東西不住在受檢卷裡(受檢方改不動),不是本票的面;gate 對它什麼都沒保證,處置見 docs/support-scope.md §6 K19"
          ;;
        bad)
          case "$payload" in *[[:cntrl:]]*|*$'\xc2\x85'*|*$'\xe2\x80\xa8'*|*$'\xe2\x80\xa9'*)
            payload="$(_esc_untrusted "$payload")" ;;
          esac
          echo "❌ $id: 受檢物的 $tool 設定 $(_esc_untrusted "$cur") 有一筆比不了的引用:$payload"
          bad=1 ;;
        *)
          echo "❌ $id: 剖析器回了認不出的種類($(_esc_untrusted "$kind"))——fail-closed 判紅"
          bad=1 ;;
      esac
    done <<< "$out"
  done
  return "$bad"
}

require_trusted_config() {  # id 工具 引用欄位 設定檔名... —— 受檢物裡的工具設定不採信(#805;引用面 #900)
  local id="$1" tool="$2" reffields="$3"; shift 3
  if [ "$_GATE_REFUSE" = "1" ]; then return 0; fi
  local proj="${ASP_GATE_PROJ:-.}" base="" from="" ref="" f rel erel n bad=0
  local -a fargs=() found=()
  for n in "$@"; do
    if [ "${#fargs[@]}" -gt 0 ]; then fargs+=(-o); fi
    fargs+=(-name "$n")
  done
  while IFS= read -r -d '' f; do
    found+=("$f")
  done < <(find "$proj" -path "$proj/.git" -prune -o \( "${fargs[@]}" \) -print0 2>/dev/null)
  if [ "${#found[@]}" -eq 0 ]; then return 0; fi
  local gb="${ASP_GATE_HOME_ABS:-.}/.asp/lib/gate-base.sh" gb_rc=2
  if [ -f "$gb" ]; then
    # shellcheck source=/dev/null
    . "$gb"; asp_gate_base "${ASP_GATE_PROJ:-.}"; gb_rc=$?
    base="${ASP_BASE_DECL:-}"; from="${ASP_BASE_FROM:-}"; ref="${ASP_BASE_REF:-}"
  elif [ -n "${ASP_GATE_BASE_SHA:-}${ASP_GATE_BASE:-}${GITHUB_BASE_REF:-}" ]; then
    base="${ASP_GATE_BASE_SHA:-${ASP_GATE_BASE:-${GITHUB_BASE_REF:-}}}"
    from="缺 .asp/lib/gate-base.sh,判不了範圍"; gb_rc=1
  fi
  if [ "$gb_rc" -eq 2 ]; then
    echo "⚠️  $id: 本輪未驗 $tool 的設定信任面——受檢物裡有 ${#found[@]} 份該工具會讀的設定,而沒有人宣告 base"
    for f in "${found[@]}"; do echo "   未比對:$(_esc_untrusted "$f")"; done
    echo "   base 的來源是 ASP_GATE_BASE(broker 代發)或 GITHUB_BASE_REF(CI PR),兩者皆未設;"
    echo "   那不是判不出來,是本來就沒有範圍(同 .asp/checks/gitleaks.sh 情境 3)——本機 gate 綠不等於代發綠"
    return 0
  fi
  if [ -z "$ref" ]; then
    echo "❌ $id: 宣告了 base($from=$base)卻解不出 ref——不以名字退而求其次(#880)"
    echo "   fail-closed:宣告了受檢範圍卻算不出來時不冒充通過(同 commit-format 的 PR 情境,#583)"
    bad=1
  else
    for f in "${found[@]}"; do
      rel="${f#"$proj"/}"; rel="${rel#./}"
      if ! _trusted_target "$id" "$tool" "$ref" "$rel" "設定"; then
        bad=1
        continue
      fi
      erel="$(_esc_untrusted "$rel")"
      case "$rel" in
        *.cjs|*.mjs)
          echo "❌ $id: 受檢物的 $erel 是**可執行格式**的 $tool 設定(與 base 相同的那一份也算)——設定本身就是程式,它會載入什麼無從列舉(欄位名可動態組、require/import 寫在任何一行)"
          echo "   故不解析而判紅並交人(#900 AC-4 的退路):要讓這支檢查跑起來,把設定改成資料格式(jsonc/yaml/json),或由人知情處置"
          bad=1 ;;
        *.json|*.jsonc|*.yaml|*.yml)
          if ! _trusted_refs "$id" "$tool" "$ref" "$rel" "$reffields"; then bad=1; fi ;;
        *)
          echo "❌ $id: 受檢物的 $erel 判不出設定格式(副檔名既不在資料格式也不在可執行格式的名單上)——fail-closed 判紅"
          bad=1 ;;
      esac
    done
  fi
  if [ "$bad" -eq 0 ]; then return 0; fi
  echo "   $tool 的設定探索關不掉、或設定格式可執行程式/下載外掛,故 gate 不採信受檢物裡的那一份:"
  echo "   只認 base 上人 merge 過的那一份(與 #783 對 .gitleaksignore 同型);要改設定請開 PR 讓人看過"
  echo "   設定**引用**的本機檔同理(#900):設定沒動而被引用的檔動了,那把尺一樣被換掉了"
  echo "   本支**未呼叫** $tool——可執行的設定與停用規則的設定屬信任面,不是品質面,故預檢判紅一律以 blocker 處置"
  _sum "$id" "❌ BLOCKER(設定信任面)"
  _ann error "$id" "受檢物裡的 $tool 設定不可採信——預檢判紅,未呼叫工具(#805)"
  _mark "$id" blocker 1 blocker
  echo "❌ BLOCKER $id: 受檢物裡的 $tool 設定不可採信(預檢判紅,未呼叫工具)"
  _blocker_red "$id"
  return 1
}

run_check() {  # id severity required_bin own cmd...
  local id="$1" sev="$2" req="$3" own="$4"; shift 4
  if [ "$_GATE_REFUSE" = "1" ]; then
    if [ "$sev" = "blocker" ]; then
      _unrun_blocker "$id" "$_GATE_REFUSE_CAUSE" 1
      _mark "$id" "$sev" 1 missing
      skip "$id" "$_GATE_REFUSE_CAUSE"
      return 0
    fi
    skip "$id" "$_GATE_REFUSE_CAUSE"
    _mark "$id" "$sev" 200 skip
    return 0
  fi
  if ! command -v "$req" >/dev/null 2>&1; then
    if [ "$sev" = "blocker" ]; then
      _unrun_blocker "$id" "工具未安裝:$req" "$STRICT"
      _mark "$id" "$sev" 1 missing
      skip "$id" "工具未安裝:$req(vendoring 由 P2 base image 落地)"
      return 0
    fi
    skip "$id" "工具未安裝:$req(vendoring 由 P2 base image 落地)"
    _mark "$id" "$sev" 200 skip
    return 0
  fi
  # 輸出捕捉後透傳(issue #33):失敗必印診斷。退出碼契約(200 = 沒跑、
  # 201 = 跑了但依設計不判紅)**僅 ASP 自有檢查(builtin-script)適用**
  # ——第三方工具若回這兩個數應依 severity 處置(own=0),否則 blocker 會
  # 靜默 fail-open(issue #46;新增的 201 有完全相同的風險,故同一個閘)
  local out rc
  out="$(_run_untrusted "$@" 2>&1)"; rc=$?
  _reap_untrusted "$id"
  out="${out//asp:gate-/asp:gate⟨中和⟩-}"
  _group "$id"
  if [ "$rc" -eq 200 ] && [ "$own" = "1" ]; then
    _out_begin "$id"
    [ -n "$out" ] && printf "%s\n" "$out" || skip "$id" "子檢查自報跳過"
    _out_end "$id"
    _sum "$id" "⏭ 略過"
    _mark "$id" "$sev" "$rc" skip
  elif [ "$rc" -eq 201 ] && [ "$own" = "1" ]; then
    _out_begin "$id"
    if [ -n "$out" ]; then printf "%s\n" "$out"; fi
    _out_end "$id"
    echo "⚠️  $id(已判定未擋)"
    _sum "$id" "⚠️ 已判定未擋"
    _ann warning "$id" "已判定但依設計不擋(rc=$rc)——跑了、有發現,不判紅"
    _mark "$id" "$sev" "$rc" judged-not-blocking
  elif [ "$rc" -eq 0 ]; then
    echo "✅ $id"; _sum "$id" "✅ 通過"
    _mark "$id" "$sev" "$rc" ok
  else
    _out_begin "$id"
    [ -n "$out" ] && printf "%s\n" "$out"
    _out_end "$id"
    case "$sev" in
      blocker) _sum "$id" "❌ BLOCKER"; _ann error "$id" "blocker 檢查失敗(rc=$rc)"
               _mark "$id" "$sev" "$rc" blocker
               echo "❌ BLOCKER $id"; _blocker_red "$id" ;;
      warning) _sum "$id" "⚠️ warning"; _ann warning "$id" "warning 檢查失敗(rc=$rc)"
               _mark "$id" "$sev" "$rc" warning
               echo "⚠️  $id(warning)"; WARNINGS=$((WARNINGS+1)) ;;
      *)       _sum "$id" "ℹ️ info"; _mark "$id" "$sev" "$rc" info
               echo "ℹ️  $id(info)" ;;
    esac
  fi
  _endgroup
}

_conclude() {  # 結論行 —— 「通過」要說得起(#654);紅燈一次看全(#1139)
  if [ "$_GATE_REFUSE" = "1" ]; then
    _refuse_mark "$_GATE_REFUSE_FORM"
    if [ "$UNRUN_BLOCKERS" -gt 0 ]; then
      echo "⛔ 有 $UNRUN_BLOCKERS 支 blocker 未執行(${UNRUN_IDS# })——這幾個面向本輪什麼都沒保證"
    fi
    echo "gate 未完整執行(warnings=$WARNINGS)——$_GATE_REFUSE_CAUSE,一支檢查都沒跑,不放行"
    exit 202
  fi
  if [ "$RED_BLOCKERS" -gt 0 ]; then
    if [ "$UNRUN_BLOCKERS" -gt 0 ]; then
      echo "⛔ 有 $UNRUN_BLOCKERS 支 blocker 未執行(${UNRUN_IDS# })——這幾個面向本輪什麼都沒保證"
    fi
    echo "❌ gate 未通過:有 $RED_BLOCKERS 支 blocker 判紅(${RED_IDS# });warnings=$WARNINGS"
    exit 1
  fi
  if [ "$UNRUN_BLOCKERS" -eq 0 ]; then
    echo "gate 通過(warnings=$WARNINGS)"
    exit 0
  fi
  echo "⛔ 有 $UNRUN_BLOCKERS 支 blocker 未執行(${UNRUN_IDS# })——這幾個面向本輪什麼都沒保證"
  if [ "$UNRUN_FAILCLOSED" = "1" ]; then
    echo "gate 未完整執行(warnings=$WARNINGS)——未執行者之中有已宣告 requires 的 blocker,不放行"
    exit 202
  fi
  echo "gate 通過但不完整(warnings=$WARNINGS)——未執行者皆未宣告 requires,依宣告式刀口(#631)不翻紅;要它擋就在 asp-gate.yaml 上替它宣告"
  exit 0
}

if require_inputs 'lint:yaml' warning "${ASP_GATE_HOME_ABS}/.asp/yamllint.yaml"; then
  run_check 'lint:yaml' warning 'yamllint' 0 'yamllint' '-c' "${ASP_GATE_HOME_ABS}/.asp/yamllint.yaml" '.'
fi
if require_trusted_config 'lint:markdown' 'markdownlint-cli2' 'customRules:module,markdownItPlugins:module,outputFormatters:module,modulePaths,extends' '.markdownlint-cli2.jsonc' '.markdownlint-cli2.yaml' '.markdownlint-cli2.cjs' '.markdownlint-cli2.mjs' '.markdownlint.jsonc' '.markdownlint.json' '.markdownlint.yaml' '.markdownlint.yml' '.markdownlint.cjs' '.markdownlint.mjs'; then
  run_check 'lint:markdown' warning 'markdownlint-cli2' 0 'markdownlint-cli2' '**/*.md'
fi
run_check 'gitleaks' blocker 'gitleaks' 0 'gitleaks' 'protect' '--staged' '--config' '.asp/gitleaks.toml'
_check_commit_format() {  # PR 情境驗範圍內所有非 merge commit;非 PR 情境驗最近一筆
  local range msgs bad=0 n=0 m
  if [ -n "${GITHUB_BASE_REF:-}" ]; then
    # PR 情境:範圍判定與 .asp/checks/test-mutex.sh 同一種
    range="origin/${GITHUB_BASE_REF}..HEAD"
    if ! msgs="$(GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 git -C "${ASP_GATE_PROJ:-.}" log --no-merges --format=%s "$range" 2>/dev/null)"; then
      echo "PR 情境(GITHUB_BASE_REF=${GITHUB_BASE_REF})判不出範圍 ${range}——取不到 base ref(檢出深度不足?)"
      echo '   fail-closed:驗不到 PR 自己的 commit 時不冒充通過(#583)'
      return 1
    fi
    if [ -z "$msgs" ]; then
      echo "PR 情境(GITHUB_BASE_REF=${GITHUB_BASE_REF})的 ${range} 內零筆非 merge commit——無受檢物"
      echo '   fail-closed:驗不到 PR 自己的 commit 時不冒充通過(#583)'
      return 1
    fi
  else
    # 非 PR 情境:行為不變
    msgs="$(GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 git -C "${ASP_GATE_PROJ:-.}" log -1 --no-merges --first-parent --format=%s 2>/dev/null)"
  fi
  while IFS= read -r m; do
    [ -n "$m" ] || continue
    n=$((n + 1))
    if ! printf '%s' "$m" | grep -qE '^(feat|fix|docs|refactor|test|chore|report|ci)(\([a-z0-9-]+\))?: .+'; then
      echo "❌ commit 訊息不合慣例:$m"
      bad=1
    fi
  done <<< "$msgs"
  if [ "$bad" -ne 0 ]; then
    echo '   慣例(asp-gate.yaml commit-format pattern):^(feat|fix|docs|refactor|test|chore|report|ci)(\([a-z0-9-]+\))?: .+'
    return 1
  fi
  echo "$n 筆非 merge commit 訊息合慣例"
}
if [ -z "${GITHUB_BASE_REF:-}" ] && [ -z "$(GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 git -C "${ASP_GATE_PROJ:-.}" log -1 --no-merges --first-parent --format=%s 2>/dev/null)" ]; then
  skip 'commit-format' '無非 merge commit 可驗(淺 clone;非 PR 情境)'
else
  run_check 'commit-format' blocker git 0 _check_commit_format
fi
if [ -f "${ASP_GATE_HOME:-.}/.asp/checks/render-drift.sh" ]; then
  run_check 'render-drift' blocker bash 1 bash "${ASP_GATE_HOME:-.}/.asp/checks/render-drift.sh"
else
  missing_blocker 'render-drift' '.asp/checks/render-drift.sh'
fi
if [ -f "${ASP_GATE_HOME:-.}/.asp/checks/vendor-verify.sh" ]; then
  run_check 'vendor-verify' blocker bash 1 bash "${ASP_GATE_HOME:-.}/.asp/checks/vendor-verify.sh"
else
  missing_blocker 'vendor-verify' '.asp/checks/vendor-verify.sh'
fi

_conclude
