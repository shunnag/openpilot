#!/usr/bin/env bash
# The runit launcher's wpa3_ functions (launcher-wpa3-runit.patch), extracted and run under strict bash with fake sudo,
# sv, mount, umount, install, pgrep and python over a scratch tree. Also runs the finish wrapper it installs.
# Usage: test_wpa3_networkd_override.sh [LAUNCHER WORKDIR]   (no arguments: the functions from the patch)
set -euo pipefail
if [ "$#" = 0 ]; then
  scratch=$(mktemp -d)
  trap 'rm -rf "$scratch"' EXIT
  sed -n '/^+function wpa3_.* {$/,/^+}$/p' "$(dirname "$0")/../patches/launcher-wpa3-runit.patch" | sed 's/^+//' > "$scratch/launcher.sh"
  set -- "$scratch/launcher.sh" "$scratch"
fi
work="$2/networkd tests"
mkdir -p "$work/stubs"
sed -n '/^function wpa3_.* {$/,/^}$/p' "$1" > "$work/functions.sh"
# shellcheck source=/dev/null
source "$work/functions.sh"
declare -F wpa3_networkd_override wpa3_networkd_finish wpa3_runit_running >/dev/null

export PATH="$work/stubs:$PATH"
export STUB_CALLS="$work/calls" STUB_STORE="$work/store" STUB_NOW="$work/now" STUB_SV_PID="$work/sv-pid"
export STUB_SV_START="$work/sv-start" STUB_SV_KIND="$work/sv-kind" STUB_PGREP="$work/pgrep" STUB_MARKER_STATE="$work/marker" STUB_FINISH_LOG="$work/finish-log"
export STUB_OVERRIDE_SRC="$work/override-source" STUB_SV_LAST="$work/sv-last" STUB_SUDO_HOOK_ARMED="$work/sudo-hook-armed"
export STUB_HOOK_OUT="$work/hook-output" STUB_VIOLATIONS="$work/violations" STUB_CLAIM="$work/run/wpa3/networkd.revert"
export WPA3_PROC_ROOT="$work/proc" WPA3_RUNIT_SERVICE_ROOT="$work/run/service" WPA3_SYSTEMD_RUN="$work/run/systemd/system"
# services.sh without a space in its path: like the generator, the stock finish line does not quote it
export WPA3_NETWORKD_SYS="$work/usr/comma/networkd.py" WPA3_SERVICES_SH="$2/services.sh"
export WPA3_NETWORKD_SERVICE="$work/run/service/networkd" WPA3_RUN_DIR="$work/run/wpa3"
export WPA3_NETWORKD_STATE="$work/run/wpa3_networkd_state" WPA3_NETWORKD_FAILED="$work/data/wpa3_networkd_failed"
export WPA3_NETWORKD_OFF="$work/data/wpa3_networkd_off" WPA3_SUPPLICANT_SYS="$work/usr/sbin/wpa_supplicant"
export WPA3_SUPPLICANT_FAILED="$work/data/wpa3_supplicant_failed" WPA3_NETWORKD_SOCKET="$work/run/networkd/socket"
export WPA3_MOUNTINFO="$work/mountinfo" WPA3_WLAN="$work/sys/class/net/wlan0" WPA3_PYTHON="$work/stubs/python"
export WPA3_NETWORKD_CLOCK=fake_clock WPA3_NETWORKD_SLEEP=fake_sleep
export DIR="$work/openpilot"

log_call() { printf '%s' "$1" >> "$STUB_CALLS"; shift; printf '|%s' "$@" >> "$STUB_CALLS"; printf '\n' >> "$STUB_CALLS"; }
export -f log_call

# The invariant of the revert claim (R1), for the stubs too. stub_mounted: mountinfo has $1. stub_records: the records of
# this boot (networkd's and wpa_supplicant's). check_invariant $1: if the revert is claimed, neither file is bound and the
# state is "inactive ..."; never more than one record in a boot. A breach goes to STUB_VIOLATIONS, named $1
stub_mounted() { grep -Fq " / ${1// /\\040} rw " "$WPA3_MOUNTINFO" 2>/dev/null; }
stub_records() {
  local f n=0
  for f in "$WPA3_NETWORKD_FAILED" "$WPA3_SUPPLICANT_FAILED"; do
    [ -f "$f" ] || continue
    while IFS= read -r _; do n=$(( n + 1 )); done < "$f"
  done
  echo "$n"
}
check_invariant() {
  local state="" records
  { read -r state < "$WPA3_NETWORKD_STATE"; } 2>/dev/null || state=""
  if [ -e "$STUB_CLAIM" ]; then
    if grep -Fq -e " / ${WPA3_NETWORKD_SYS// /\\040} rw " -e " / ${WPA3_SUPPLICANT_SYS// /\\040} rw " "$WPA3_MOUNTINFO" 2>/dev/null; then
      echo "$1: claimed, but still bound" >> "$STUB_VIOLATIONS"
    fi
    case "$state" in "inactive "*) ;; *) echo "$1: claimed, but the state is '$state'" >> "$STUB_VIOLATIONS" ;; esac
  fi
  records=$(stub_records)
  [ "$records" -le 1 ] || echo "$1: $records records in one boot" >> "$STUB_VIOLATIONS"
}
# crash_now CODE SIGNAL $3: networkd exits so now; runsv runs its finish and starts networkd again from whatever is at
# networkd.py. When the process was the override (started from the bind, STUB_SV_KIND), still bound, and runsv wanted it
# up, the exit leaves both files unbound and either one new record or a claim that was there before it (named $3 in
# STUB_VIOLATIONS). The stock process that ran before the launcher's restart is not the override, bind or not
crash_now() {
  # $4: for an exit the sweep injects, a log that gets what it ended: bound (the override, bound), stock (another
  # process) or none (no process: nothing exits). Such an exit must come while runsv wants the service up
  local bound=0 want claimed=0 before after
  if [ ! -s "$STUB_SV_PID" ]; then
    [ -z "${4:-}" ] || echo none >> "$4"
    return 0
  fi
  if [ "$(cat "$STUB_SV_KIND" 2>/dev/null)" = override ] && stub_mounted "$WPA3_NETWORKD_SYS"; then bound=1; fi
  want=$(od -An -v -tx1 -j17 -N1 "$WPA3_NETWORKD_SERVICE/supervise/status" 2>/dev/null | tr -d ' ')
  if [ -n "${4:-}" ]; then
    if [ "$bound" = 1 ]; then echo bound >> "$4"; else echo stock >> "$4"; fi
    [ "$want" = 75 ] || echo "$3: injected with want '$want', not u" >> "$STUB_VIOLATIONS"
  fi
  [ ! -e "$STUB_CLAIM" ] || claimed=1
  before=$(stub_records)
  sv _exit "$WPA3_NETWORKD_SERVICE" "$1" "$2" >> "$STUB_FINISH_LOG.crash" 2>&1 || true
  after=$(stub_records)
  [ "$after" -le $(( before + 1 )) ] || echo "$3: one exit, $(( after - before )) records" >> "$STUB_VIOLATIONS"
  if [ "$bound" = 1 ] && [ "$want" = 75 ]; then
    if stub_mounted "$WPA3_NETWORKD_SYS" || stub_mounted "$WPA3_SUPPLICANT_SYS"; then
      echo "$3: the override exited abnormally with want up and is still bound" >> "$STUB_VIOLATIONS"
    fi
    [ "$after" = $(( before + 1 )) ] || [ "$claimed" = 1 ] ||
      echo "$3: the override exited abnormally with want up: no record and no claim before it" >> "$STUB_VIOLATIONS"
  fi
}
export -f stub_mounted stub_records check_invariant crash_now

# STUB_SUDO_HOOK (a pattern over the arguments) and STUB_SUDO_HOOK_CMD: run that command once, just before the matching
# sudo call (touch STUB_SUDO_HOOK_ARMED to arm it): something that happens at that moment, such as a finish
cat > "$work/stubs/sudo" <<'SH'
#!/usr/bin/env bash
log_call sudo "$@"
if [ -n "${STUB_SUDO_HOOK:-}" ] && [ -f "$STUB_SUDO_HOOK_ARMED" ]; then
  # shellcheck disable=SC2254
  case "$*" in
    $STUB_SUDO_HOOK) rm -f "$STUB_SUDO_HOOK_ARMED"; bash -c "$STUB_SUDO_HOOK_CMD" ;;
  esac
fi
exec "$@"
SH
# A sleep or poll point of a launcher run, for the sweep (STUB_POINT_COUNT set): counted and logged with its name ($1),
# the invariant checked, and at the STUB_POINT_AT-th point STUB_POINT_DO runs (default: crash_now with STUB_POINT_EXIT)
cat > "$work/stubs/point" <<'SH'
#!/usr/bin/env bash
[ -n "${STUB_POINT_COUNT:-}" ] || exit 0
n=0
{ read -r n < "$STUB_POINT_COUNT"; } 2>/dev/null || n=0
n=$(( ${n:-0} + 1 ))
echo "$n" > "$STUB_POINT_COUNT"
echo "$1" >> "$STUB_POINT_LOG"
check_invariant "point $n ($1)"
if [ "$n" = "${STUB_POINT_AT:-0}" ]; then
  if [ -n "${STUB_POINT_DO:-}" ]; then
    bash -c "$STUB_POINT_DO"
  else
    # shellcheck disable=SC2086
    crash_now ${STUB_POINT_EXIT:-1 0} "exit at point $n ($1)" "${STUB_INJECT_LOG:-}"
  fi
  check_invariant "after point $n ($1)"
fi
exit 0
SH
cat > "$work/stubs/install" <<'SH'
#!/usr/bin/env bash
set -eu
log_call install "$@"
[ "${STUB_INSTALL_RC:-0}" = 0 ] || exit "$STUB_INSTALL_RC"
dir=0 mode=""
while [ "$#" -gt 0 ]; do
  case "$1" in -d) dir=1; shift ;; -o|-g) shift 2 ;; -m) mode=$2; shift 2 ;; *) break ;; esac
done
if [ "$dir" = 1 ]; then mkdir -p "$1"; [ -z "$mode" ] || chmod "$mode" "$1"; exit 0; fi
cp "$1" "$2"
[ -z "$mode" ] || chmod "$mode" "$2"
[ -z "${STUB_INSTALL_CORRUPT:-}" ] || printf 'x\n' >> "$2"
SH
cat > "$work/stubs/mount" <<'SH'
#!/usr/bin/env bash
set -eu
log_call mount "$@"
[ "$1" = --bind ] || exit 97
[ "${STUB_MOUNT_FAIL:-}" != "$3" ] || exit 32
point=$(printf '%s' "$3" | sed 's/ /\\040/g')
if grep -Fq " / $point rw " "$WPA3_MOUNTINFO" 2>/dev/null; then echo "stacked bind over $3" >&2; exit 99; fi
key=$(printf '%s' "$3" | sha256sum | cut -c1-16)
mkdir -p "$STUB_STORE"
cp "$3" "$STUB_STORE/$key"
cp "$2" "$3"
printf '36 25 0:1 / %s rw - fake fake rw\n' "$point" >> "$WPA3_MOUNTINFO"
SH
cat > "$work/stubs/umount" <<'SH'
#!/usr/bin/env bash
set -eu
log_call umount "$@"
[ "$1" = -l ] || exit 98
[ "${STUB_UMOUNT_RC:-0}" = 0 ] || exit "$STUB_UMOUNT_RC"
point=$(printf '%s' "$2" | sed 's/ /\\040/g')
grep -Fq " / $point rw " "$WPA3_MOUNTINFO" 2>/dev/null || { echo "umount: $2: not mounted" >&2; exit 32; }
key=$(printf '%s' "$2" | sha256sum | cut -c1-16)
cp "$STUB_STORE/$key" "$2"
grep -vF " / $point rw " "$WPA3_MOUNTINFO" > "$WPA3_MOUNTINFO.new" || true
mv "$WPA3_MOUNTINFO.new" "$WPA3_MOUNTINFO"
SH
cat > "$work/stubs/pgrep" <<'SH'
#!/usr/bin/env bash
[ "$*" = "-x wpa_supplicant" ] || exit 2
[ -z "${STUB_POINT_COUNT:-}" ] || point pgrep
[ -s "$STUB_PGREP" ] || exit 1
cat "$STUB_PGREP"
SH
# The launcher's state reader (python -I -c CODE SOCKET WINDOW) as networkd answers it (STUB_MARKER_STATE, set when
# networkd starts): yes, the fork's state (0); stock, a state without the marker (1); silent, nothing until the window
# is over (2, after WINDOW seconds of the fake clock). STUB_PID_CHANGE: networkd restarts while it waits.
cat > "$work/stubs/python" <<'SH'
#!/usr/bin/env bash
for arg in "$@"; do
  case "$arg" in *'compile('*) exec python3 "$@" ;; esac
done
[ "$1 $2" = "-I -c" ] && [ "$#" = 5 ] || { echo "unexpected python arguments" >&2; exit 99; }
log_call python marker "$4" "$5"
[ -z "${STUB_POINT_COUNT:-}" ] || point marker
if [ -n "${STUB_PID_CHANGE:-}" ]; then
  pid=$(( $(cat "$STUB_SV_PID") + 1 ))
  printf '%s\n' "$pid" > "$STUB_SV_PID"
  mkdir -p "$WPA3_PROC_ROOT/$pid"
  printf '/usr/bin/python3\0-IB\0%s\0' "$WPA3_NETWORKD_SYS" > "$WPA3_PROC_ROOT/$pid/cmdline"
fi
case "$(cat "$STUB_MARKER_STATE" 2>/dev/null)" in
  yes) exit 0 ;;
  stock) exit 1 ;;
  *) echo $(( $(cat "$STUB_NOW") + $5 )) > "$STUB_NOW"; exit 2 ;;
esac
SH
# runsv as far as the launcher sees it: sv restart TERMs networkd when it runs (finish -1 15, or STUB_STOP_ARGS), starts
# it again, and networkd starts the wpa_supplicant at /usr/sbin (STUB_SUP: auto, none, other, fallback, fallback-bound).
# STUB_CRASH="code signal": it dies at its start. STUB_MARKER: never (silent) or stock (a state without the marker) for
# the override. STUB_NO_RESTART: sv restart does nothing. STUB_SV_DOWN: networkd stays down. STUB_CMDLINE: another
# script runs. supervise/status carries runsv's want: u after restart and up, d after down, force-stop (KILL: finish
# -1 9) and once. STUB_SUP=fallback-unmarked: networkd unbinds the fork's binary and starts the stock one, but its
# marker is not written (yet). "sv _exit SERVICE CODE SIGNAL" is not the launcher's: networkd exits so, runsv runs its
# finish and starts it again, and it starts a wpa_supplicant (the sweep).
cat > "$work/stubs/sv" <<'SH'
#!/usr/bin/env bash
set -eu
log_call sv "$@"
now=$(cat "$STUB_NOW")
write_want() {
  mkdir -p "$1/supervise"
  { head -c 17 /dev/zero; printf '%s' "$2"; head -c 2 /dev/zero; } > "$1/supervise/status"
}
stop_networkd() {
  # $1 the service, $2 $3 the finish arguments
  [ -s "$STUB_SV_PID" ] || return 0
  cat "$STUB_SV_PID" > "$STUB_SV_LAST"
  : > "$STUB_SV_PID"
  "$1/finish" "$2" "$3" || true
}
start_networkd() {
  local pid last
  last=$(cat "$STUB_SV_PID" 2>/dev/null || true)
  [ -n "$last" ] || last=$(cat "$STUB_SV_LAST" 2>/dev/null || echo 100)
  pid=$(( last + 1 ))
  echo "$pid" > "$STUB_SV_LAST"
  if [ -n "${STUB_SV_DOWN:-}" ]; then
    : > "$STUB_SV_PID"
    return 0
  fi
  printf '%s\n' "$pid" > "$STUB_SV_PID"
  printf '%s\n' "$now" > "$STUB_SV_START"
  mkdir -p "$WPA3_PROC_ROOT/$pid"
  printf '/usr/bin/python3\0-IB\0%s\0' "${STUB_CMDLINE:-$WPA3_NETWORKD_SYS}" > "$WPA3_PROC_ROOT/$pid/cmdline"
  if ! cmp -s "$WPA3_NETWORKD_SYS" "$STUB_OVERRIDE_SRC"; then
    echo stock > "$STUB_MARKER_STATE"
    echo stock > "$STUB_SV_KIND"
  else
    echo override > "$STUB_SV_KIND"
    case "${STUB_MARKER:-}" in
      never) echo silent > "$STUB_MARKER_STATE" ;;
      stock) echo stock > "$STUB_MARKER_STATE" ;;
      *) echo yes > "$STUB_MARKER_STATE" ;;
    esac
  fi
}
start_supplicant() {
  : > "$STUB_PGREP"
  if [ -e "$WPA3_WLAN" ]; then
    case "${STUB_SUP:-auto}" in
      auto) cp "$WPA3_SUPPLICANT_SYS" "$WPA3_PROC_ROOT/5000-exe"; echo 5000 > "$STUB_PGREP" ;;
      other) cp "$STUB_STOCK_SUPPLICANT" "$WPA3_PROC_ROOT/5000-exe"; echo 5000 > "$STUB_PGREP" ;;
      fallback|fallback-bound|fallback-unmarked)
        # networkd's own fallback, three failures of the fork's binary: unbind it (fallback-bound: the launcher
        # looks before the unbind is done), mark it (fallback-unmarked: not yet), start the stock one
        [ "$STUB_SUP" = fallback-bound ] || ! stub_mounted "$WPA3_SUPPLICANT_SYS" || umount -l "$WPA3_SUPPLICANT_SYS"
        [ "$STUB_SUP" = fallback-unmarked ] || printf '%s\n' "$WPA3_SUPPLICANT_SHA256" > "$WPA3_RUN_DIR/supplicant_fallback"
        cp "$STUB_STOCK_SUPPLICANT" "$WPA3_PROC_ROOT/5000-exe"; echo 5000 > "$STUB_PGREP" ;;
      none) ;;
    esac
    mkdir -p "$WPA3_PROC_ROOT/5000"
    [ ! -f "$WPA3_PROC_ROOT/5000-exe" ] || mv "$WPA3_PROC_ROOT/5000-exe" "$WPA3_PROC_ROOT/5000/exe"
  fi
}
case "$1" in
  status)
    [ -z "${STUB_POINT_COUNT:-}" ] || point sv-status
    if [ -s "$STUB_SV_PID" ]; then
      printf 'run: %s: (pid %s) %ss; run: log: (pid 9) 99s\n' "$2" "$(cat "$STUB_SV_PID")" "$(( now - $(cat "$STUB_SV_START") ))"
    else
      printf 'down: %s: 5s, normally up\n' "$2"
    fi ;;
  _exit) [ ! -s "$STUB_SV_PID" ] || { stop_networkd "$2" "$3" "$4"; start_networkd; start_supplicant; } ;;
  down) write_want "$2" d; stop_networkd "$2" -1 15 ;;
  force-stop) write_want "$2" d; stop_networkd "$2" -1 9 ;;  # TERM ignored past the -w wait: KILL (runit's stage 3)
  once) write_want "$2" d ;;
  up) write_want "$2" u; [ -s "$STUB_SV_PID" ] || start_networkd ;;
  restart)
    write_want "$2" u
    [ -z "${STUB_NO_RESTART:-}" ] || exit 0
    # shellcheck disable=SC2086
    stop_networkd "$2" ${STUB_STOP_ARGS:--1 15}
    start_networkd
    if [ -n "${STUB_CRASH:-}" ]; then
      # shellcheck disable=SC2086
      stop_networkd "$2" $STUB_CRASH
      start_networkd
    fi
    start_supplicant ;;
  *) echo "unexpected sv arguments: $*" >&2; exit 99 ;;
esac
SH
chmod +x "$work"/stubs/*

fail() { echo "FAIL: $*" >&2; [ ! -f "$work/output" ] || sed 's/^/  | /' "$work/output" >&2; exit 1; }
hash() { sha256sum < "$1" | cut -d ' ' -f 1; }
called() { grep -Fxq -- "$*" "$STUB_CALLS" || fail "missing call: $*"; }
not_called() { if grep -Fq -- "$*" "$STUB_CALLS"; then fail "unexpected call: $*"; fi; }
calls() { grep -Fc -- "$*" "$STUB_CALLS" || true; }
state_is() { [ "$(cat "$WPA3_NETWORKD_STATE" 2>/dev/null)" = "$*" ] || fail "state $(cat "$WPA3_NETWORKD_STATE" 2>/dev/null || echo none), expected $*"; }
no_state() { [ ! -e "$WPA3_NETWORKD_STATE" ] || fail "state written: $(cat "$WPA3_NETWORKD_STATE")"; }
mounted() { grep -Fq " / $(printf '%s' "$1" | sed 's/ /\\040/g') rw " "$WPA3_MOUNTINFO"; }
nothing_mounted() { [ ! -s "$WPA3_MOUNTINFO" ] || fail "left mounted: $(cat "$WPA3_MOUNTINFO")"; }
fake_clock() { cat "$STUB_NOW"; }
fake_sleep() {
  [ "$1" = 1 ] || fail "unexpected sleep: $*"
  # a sleep point, named by its site in the launcher's functions (the sweep)
  [ -z "${STUB_POINT_COUNT:-}" ] || "$work/stubs/point" "sleep@${FUNCNAME[1]}:${BASH_LINENO[0]}"
  echo $(( $(cat "$STUB_NOW") + 1 )) > "$STUB_NOW"
}
run_override() {
  # Not in an if or ||: errexit and nounset stay on inside.
  wpa3_networkd_override > "$work/output" 2>&1
}
token_file="$WPA3_RUN_DIR/networkd.restart-token" claim_dir="$WPA3_RUN_DIR/networkd.revert"
set_want() {
  # runsv's want in networkd's supervise/status: u, d, short or long (not 20 bytes; long has a d at byte 17),
  # other (byte 17 neither) or none (no file)
  mkdir -p "$WPA3_NETWORKD_SERVICE/supervise"
  case "$1" in
    u|d|x) { head -c 17 /dev/zero; printf '%s' "$1"; head -c 2 /dev/zero; } > "$WPA3_NETWORKD_SERVICE/supervise/status" ;;
    short) printf 'u' > "$WPA3_NETWORKD_SERVICE/supervise/status" ;;
    long) { head -c 17 /dev/zero; printf 'd'; head -c 6 /dev/zero; } > "$WPA3_NETWORKD_SERVICE/supervise/status" ;;
    other) set_want x ;;
    none) rm -f "$WPA3_NETWORKD_SERVICE/supervise/status" ;;
  esac
}
stage3() {
  # runit's stage 3 as /proc shows it: /bin/bash /etc/runit/3, its parent $1 (1: PID 1's own child, as runit starts it)
  mkdir -p "$WPA3_PROC_ROOT/4242"
  printf '/bin/bash\0/etc/runit/3\0' > "$WPA3_PROC_ROOT/4242/cmdline"
  printf 'Name:\t3\nPPid:\t%s\n' "$1" > "$WPA3_PROC_ROOT/4242/status"
}
records_total() { if [ -f "$WPA3_NETWORKD_FAILED" ]; then wc -l < "$WPA3_NETWORKD_FAILED" | tr -d ' '; else echo 0; fi; }
hook_sudo() {
  # $1: the sudo call to hook (a pattern), $2: the command run just before it, once
  export STUB_SUDO_HOOK="$1" STUB_SUDO_HOOK_CMD="$2"
  touch "$STUB_SUDO_HOOK_ARMED"
}
stock_finish="#!/bin/bash
. $WPA3_SERVICES_SH finish networkd \"\$@\""

reset_case() {
  rm -rf "${work:?}/proc" "${work:?}/run" "${work:?}/usr" "${work:?}/data" "${work:?}/sys" "${work:?}/openpilot" "$STUB_STORE"
  mkdir -p "$work/proc/1" "$WPA3_NETWORKD_SERVICE" "$work/usr/comma" "$work/usr/sbin" "$work/data" "$WPA3_WLAN" \
    "$DIR/wpa3" "$work/run/networkd"
  echo runit > "$work/proc/1/comm"
  : > "$STUB_CALLS"; : > "$WPA3_MOUNTINFO"; : > "$STUB_PGREP"; : > "$STUB_FINISH_LOG"
  echo 1000 > "$STUB_NOW"; echo 900 > "$STUB_SV_START"; echo no > "$STUB_MARKER_STATE"; echo stock > "$STUB_SV_KIND"
  echo 100 > "$STUB_SV_PID"; echo 100 > "$STUB_SV_LAST"; rm -f "$STUB_SUDO_HOOK_ARMED"
  printf '#!/usr/bin/python3\nprint("stock networkd")\n' > "$WPA3_NETWORKD_SYS"
  printf '#!/usr/bin/python3\nprint("stock networkd")\nSAE = True\n' > "$DIR/wpa3/networkd.py"
  cp "$DIR/wpa3/networkd.py" "$STUB_OVERRIDE_SRC"
  cat > "$WPA3_SERVICES_SH" <<'SH'
#!/bin/bash
ACTION=$1 NAME=$2 CODE=$3 SIGNAL=$4
printf 'stock %s %s %s %s\n' "$ACTION" "$NAME" "$CODE" "$SIGNAL" >> "$STUB_FINISH_LOG"
# like services.sh's finish (kill_all, the after_ hook, then its line last), and run_service's exit
[ "$ACTION" != finish ] || echo "exited: code $CODE, signal $SIGNAL"
exit 0
run_service background root wifi /usr/comma/wifi.sh
run_service background root networkd /usr/bin/python3 -IB /usr/comma/networkd.py
run_service background comma modem /usr/bin/python3 -u /usr/comma/modem.py
SH
  printf '%s\n' "$stock_finish" > "$WPA3_NETWORKD_SERVICE/finish"
  chmod +x "$WPA3_NETWORKD_SERVICE/finish"
  set_want u
  # shellcheck disable=SC2016
  printf '#!/bin/sh\n# stock\n[ "$1" = -v ] && exit 0\nexit 2\n' > "$WPA3_SUPPLICANT_SYS"
  # shellcheck disable=SC2016
  printf '#!/bin/sh\n# fork\n[ "$1" = -v ] && exit "${STUB_VERSION_RC:-0}"\nexit 2\n' > "$DIR/wpa3/wpa_supplicant"
  chmod +x "$WPA3_SUPPLICANT_SYS" "$DIR/wpa3/wpa_supplicant"
  export STUB_STOCK_SUPPLICANT="$work/stock-supplicant"
  cp "$WPA3_SUPPLICANT_SYS" "$STUB_STOCK_SUPPLICANT"
  stock_hash=$(hash "$WPA3_NETWORKD_SYS")
  override_hash=$(hash "$DIR/wpa3/networkd.py")
  line_hash=$(printf '%s' 'run_service background root networkd /usr/bin/python3 -IB /usr/comma/networkd.py' | sha256sum | cut -d ' ' -f 1)
  export WPA3_INIT=runit WPA3_NETWORKD_OVERRIDES="$stock_hash:wpa3/networkd.py:$override_hash:$line_hash"
  WPA3_SUPPLICANT_STOCK_SHA256=$(hash "$WPA3_SUPPLICANT_SYS")
  WPA3_SUPPLICANT_SHA256=$(hash "$DIR/wpa3/wpa_supplicant")
  export WPA3_SUPPLICANT_STOCK_SHA256 WPA3_SUPPLICANT_SHA256
  unset STUB_SUP STUB_CRASH STUB_MARKER STUB_MOUNT_FAIL STUB_UMOUNT_RC STUB_INSTALL_RC STUB_INSTALL_CORRUPT STUB_VERSION_RC WPA3_BASH \
    STUB_PID_CHANGE STUB_NO_RESTART STUB_SV_DOWN STUB_CMDLINE STUB_STOP_ARGS STUB_SUDO_HOOK STUB_SUDO_HOOK_CMD \
    STUB_POINT_COUNT STUB_POINT_LOG STUB_POINT_AT STUB_POINT_DO STUB_POINT_EXIT STUB_INJECT_LOG WPA3_NETWORKD_WINDOW
  rm -f "$work/output" "$STUB_VIOLATIONS" "$STUB_FINISH_LOG.crash"
}
new_boot() {
  # A reboot: the binds, /run (the state, the copies, the fallback marker) and the finish wrapper are gone; /data stays
  local point
  for point in "$WPA3_SUPPLICANT_SYS" "$WPA3_NETWORKD_SYS"; do
    if mounted "$point"; then umount -l "$point"; fi
  done
  rm -rf "$WPA3_RUN_DIR" "$WPA3_NETWORKD_STATE"
  printf '%s\n' "$stock_finish" > "$WPA3_NETWORKD_SERVICE/finish"
  set_want u
  echo $(( $(cat "$STUB_SV_LAST") + 1 )) > "$STUB_SV_PID"
  cp "$STUB_SV_PID" "$STUB_SV_LAST"
  : > "$STUB_CALLS"; : > "$STUB_PGREP"
  rm -f "$work/output"
}
records() { grep -Fxc -- "$2" "$1" 2>/dev/null || true; }
latched() {
  # After a revert, a later launcher run in the same boot leaves stock: no bind, no restart, no new record
  local state networkd supplicant
  state=$(cat "$WPA3_NETWORKD_STATE"); networkd=$(cat "$WPA3_NETWORKD_FAILED" 2>/dev/null || true)
  supplicant=$(cat "$WPA3_SUPPLICANT_FAILED" 2>/dev/null || true)
  : > "$STUB_CALLS"
  run_override
  state_is "$state"; not_called "mount|"; not_called "sv|restart"; nothing_mounted
  [ "$(cat "$WPA3_NETWORKD_FAILED" 2>/dev/null || true)" = "$networkd" ] || fail "networkd recorded again in the same boot"
  [ "$(cat "$WPA3_SUPPLICANT_FAILED" 2>/dev/null || true)" = "$supplicant" ] || fail "wpa_supplicant recorded again in the same boot"
}
no_change() {
  [ ! -s "$STUB_CALLS" ] || fail "changed the system: $(tr '\n' ' ' < "$STUB_CALLS")"
  [ "$(hash "$WPA3_NETWORKD_SYS")" = "$stock_hash" ] || fail "networkd.py changed"
  [ "$(cat "$WPA3_NETWORKD_SERVICE/finish")" = "$stock_finish" ] || fail "finish changed"
  nothing_mounted
}
refused_quietly() {
  # Checked before any change: no bind, no restart, the stock finish and no wpa_supplicant bind
  not_called "mount|"
  not_called "sv|restart"
  [ "$(cat "$WPA3_NETWORKD_SERVICE/finish")" = "$stock_finish" ] || fail "finish changed"
  nothing_mounted
}
active_fork() {
  state_is "active $override_hash fork"
  mounted "$WPA3_NETWORKD_SYS" || fail "networkd.py not bound"
  mounted "$WPA3_SUPPLICANT_SYS" || fail "wpa_supplicant not bound"
  [ "$(hash "$WPA3_NETWORKD_SYS")" = "$override_hash" ] || fail "override not over networkd.py"
  [ "$(hash "$WPA3_RUN_DIR/networkd.py")" = "$override_hash" ] || fail "copy differs"
  [ "$(hash "$WPA3_RUN_DIR/wpa_supplicant")" = "$WPA3_SUPPLICANT_SHA256" ] || fail "binary copy differs"
}

# --- cross-init and unpinned trees return quietly and change nothing
reset_case
for init in "" systemd; do
  WPA3_INIT=$init
  run_override
  no_change; no_state
done
reset_case
WPA3_NETWORKD_OVERRIDES=""
run_override
no_change; no_state
reset_case
unset WPA3_INIT
run_override
no_change; no_state
# a runit tree on a systemd image (AGNOS 20.8): PID 1 is systemd, /run/systemd/system exists
reset_case
echo systemd > "$work/proc/1/comm"
run_override
no_change; no_state
reset_case
mkdir -p "$WPA3_SYSTEMD_RUN"
run_override
no_change; no_state
reset_case
rm -rf "$WPA3_RUNIT_SERVICE_ROOT"
run_override
[ ! -s "$STUB_CALLS" ] || fail "no /run/service"
no_state
echo "PASS: cross-init and unpinned trees return quietly"

# --- the normal activation
reset_case
run_override
active_fork
[ "$(calls "sudo|sv|restart|$WPA3_NETWORKD_SERVICE")" = 1 ] || fail "networkd restarted $(calls "sudo|sv|restart") times"
called "sudo|install|-d|-o|root|-g|root|-m|0755|$WPA3_RUN_DIR"
called "sudo|mount|--bind|$WPA3_RUN_DIR/networkd.py|$WPA3_NETWORKD_SYS"
called "sudo|mount|--bind|$WPA3_RUN_DIR/wpa_supplicant|$WPA3_SUPPLICANT_SYS"
case "$(sed -n 2p "$WPA3_NETWORKD_SERVICE/finish")" in "# WPA3 fork: networkd finish wrapper"*) ;; *) fail "wrapper not installed" ;; esac
[ "$(tail -1 "$WPA3_NETWORKD_SERVICE/finish")" = ". $WPA3_SERVICES_SH finish networkd \"\$@\"" ] || fail "stock line not last"
[ -x "$WPA3_NETWORKD_SERVICE/finish" ] || fail "wrapper not executable"
[ ! -e "$WPA3_NETWORKD_SERVICE/.finish.wpa3" ] || fail "temporary wrapper left"
bash -n "$WPA3_NETWORKD_SERVICE/finish" || fail "wrapper syntax"
grep -Fxq "stock finish networkd -1 15" "$STUB_FINISH_LOG" || fail "stock finish did not run at the restart"
[ ! -e "$WPA3_NETWORKD_FAILED" ] && [ ! -e "$WPA3_SUPPLICANT_FAILED" ] || fail "records written"
# networkd's state is read once, on one connection for the whole window
[ "$(calls "python|marker|")" = 1 ] || fail "state read $(calls "python|marker|") times"
called "python|marker|$WPA3_NETWORKD_SOCKET|20"
cp "$WPA3_NETWORKD_SERVICE/finish" "$work/wrapper-installed"
echo "PASS: activation binds both, wraps finish and restarts networkd once"

# --- a second run in the same boot: no restart, no bind
: > "$STUB_CALLS"
echo $(( $(cat "$STUB_NOW") + 30 )) > "$STUB_NOW"
run_override
active_fork
not_called "sv|restart"
not_called "mount|"
not_called "umount|"
cmp -s "$WPA3_NETWORKD_SERVICE/finish" "$work/wrapper-installed" || fail "wrapper replaced"
echo "PASS: a second run checks without a restart"

# --- after networkd went back to the stock wpa_supplicant in this boot, a second run neither binds nor records
umount -l "$WPA3_SUPPLICANT_SYS"
printf '%s\n' "$WPA3_SUPPLICANT_SHA256" > "$WPA3_RUN_DIR/supplicant_fallback"
: > "$STUB_CALLS"
run_override
state_is "active $override_hash fallback"
not_called "sv|restart"; not_called "mount|"
if mounted "$WPA3_SUPPLICANT_SYS"; then fail "wpa_supplicant bound again"; fi
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] && [ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "fallback recorded by the launcher"
echo "PASS: second run after a wpa_supplicant fallback"

# --- the fallback marker before the first activation of this boot: the override alone
reset_case
mkdir -p "$WPA3_RUN_DIR"
printf '%s\n' "$WPA3_SUPPLICANT_SHA256" > "$WPA3_RUN_DIR/supplicant_fallback"
run_override
state_is "active $override_hash fallback"
mounted "$WPA3_NETWORKD_SYS" || fail "override not bound"
if mounted "$WPA3_SUPPLICANT_SYS"; then fail "wpa_supplicant bound after its fallback"; fi
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] || fail "start recorded after a fallback"
echo "PASS: fallback marker: the override alone, no start record"

# --- off switch, failure limits, stock hash, service line, finish, copy, compile, bind
reset_case
touch "$WPA3_NETWORKD_OFF"
run_override
state_is "inactive off"; refused_quietly
for records in "start" "exit:1/0 exit:-1/9 exit:139/0"; do
  reset_case
  for r in $records; do printf '%s %s\n' "$override_hash" "$r" >> "$WPA3_NETWORKD_FAILED"; done
  run_override
  state_is "inactive retry-limit"; refused_quietly
done
reset_case
printf '%s exit:1/0\n%s exit:-1/9\n%s start\n' "$override_hash" "$override_hash" "$(printf %064d 0)" > "$WPA3_NETWORKD_FAILED"
run_override
active_fork
echo "PASS: off switch and failure limits"
reset_case
printf '%s start\n' "$WPA3_SUPPLICANT_SHA256" > "$WPA3_SUPPLICANT_FAILED"
run_override
state_is "active $override_hash unbound"
if mounted "$WPA3_SUPPLICANT_SYS"; then fail "refused wpa_supplicant bound"; fi
reset_case
export STUB_VERSION_RC=1
run_override
state_is "active $override_hash unbound"
if mounted "$WPA3_SUPPLICANT_SYS"; then fail "wpa_supplicant without -v bound"; fi
echo "PASS: a refused wpa_supplicant leaves the override alone"
reset_case
printf 'changed\n' >> "$WPA3_NETWORKD_SYS"
run_override
state_is "inactive stock-hash"; refused_quietly
reset_case
sed -i.bak 's/-IB \/usr/-I \/usr/' "$WPA3_SERVICES_SH"
run_override
state_is "inactive service-line"; refused_quietly
reset_case
printf 'run_service background root networkd sleep 1\n' >> "$WPA3_SERVICES_SH"
run_override
state_is "inactive service-line"; refused_quietly
reset_case
printf '#!/bin/bash\necho other\n' > "$WPA3_NETWORKD_SERVICE/finish"
run_override
state_is "inactive finish-unknown"
not_called "mount|"; not_called "sv|restart"; nothing_mounted
reset_case
printf 'x\n' >> "$DIR/wpa3/networkd.py"
run_override
state_is "inactive override-hash"; refused_quietly
reset_case
export STUB_INSTALL_CORRUPT=1
run_override
state_is "inactive copy"; refused_quietly
reset_case
printf 'def broken(:\n' > "$DIR/wpa3/networkd.py"
cp "$DIR/wpa3/networkd.py" "$STUB_OVERRIDE_SRC"
override_hash=$(hash "$DIR/wpa3/networkd.py")
WPA3_NETWORKD_OVERRIDES="$stock_hash:wpa3/networkd.py:$override_hash:$line_hash"
run_override
state_is "inactive compile"; refused_quietly
reset_case
export STUB_MOUNT_FAIL="$WPA3_NETWORKD_SYS"
run_override
state_is "inactive bind"; nothing_mounted; not_called "sv|restart"
echo "PASS: every refusal before the restart leaves both stock"

# --- a wrapper that fails bash -n is never installed
reset_case
export WPA3_BASH=false
run_override
state_is "inactive finish-install"; refused_quietly
[ ! -e "$WPA3_NETWORKD_SERVICE/.finish.wpa3" ] || fail "temporary wrapper left"
echo "PASS: a wrapper failing bash -n is not installed"

# --- the checks after the restart: what networkd's process and wpa_supplicant did
# networkd up, the same PID, networkd.py, the override bound, but no state in the window (a slow Wi-Fi start can keep
# the override from answering): three strikes, never "start"
reset_case
export STUB_MARKER=never
run_override
state_is "inactive no-state"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash no-state" ] || fail "records: $(cat "$WPA3_NETWORKD_FAILED")"
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] || fail "wpa_supplicant blamed"
[ "$(calls "sudo|sv|restart")" = 2 ] || fail "expected two restarts"
[ "$(hash "$WPA3_NETWORKD_SYS")" = "$stock_hash" ] || fail "stock not back"
# a later launcher run in the same boot leaves it so: no bind, no restart, no record
latched
# the next two boots try again, the fourth refuses
for boot in 2 3; do
  new_boot
  run_override
  called "sudo|mount|--bind|$WPA3_RUN_DIR/networkd.py|$WPA3_NETWORKD_SYS"
  state_is "inactive no-state"
  [ "$(records "$WPA3_NETWORKD_FAILED" "$override_hash no-state")" = "$boot" ] || fail "boot $boot: $(cat "$WPA3_NETWORKD_FAILED")"
done
new_boot
run_override
state_is "inactive retry-limit"; refused_quietly
# a state without the fork's marker (not the override answering): three strikes too
reset_case
export STUB_MARKER=stock
run_override
state_is "inactive no-marker"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash no-marker" ] || fail "records: $(cat "$WPA3_NETWORKD_FAILED")"
latched
echo "PASS: no state from the new networkd: back to stock with a three-strike record, once per boot"

# networkd itself failed in the window: one strike
reset_case
export STUB_PID_CHANGE=1
run_override
state_is "inactive networkd-start"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash start" ] || fail "records: $(cat "$WPA3_NETWORKD_FAILED")"
[ "$(calls "sudo|sv|restart")" = 2 ] || fail "expected two restarts"
latched
new_boot
unset STUB_PID_CHANGE
run_override
state_is "inactive retry-limit"; refused_quietly
# networkd not up at the deadline, or another script in its process
for stub in STUB_SV_DOWN STUB_CMDLINE; do
  reset_case
  export "$stub=$work/usr/comma/other.py"
  run_override
  state_is "inactive networkd-start"; nothing_mounted
  [ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash start" ] || fail "$stub: $(cat "$WPA3_NETWORKD_FAILED")"
done
# the override is no longer what is bound over networkd.py at the end of the window
reset_case
cat > "$work/stubs/python-unbind" <<'SH'
#!/usr/bin/env bash
case "$*" in *'compile('*) exec "$(dirname "$0")/python" "$@" ;; esac
umount -l "$WPA3_NETWORKD_SYS"
exec "$(dirname "$0")/python" "$@"
SH
chmod +x "$work/stubs/python-unbind"
WPA3_PYTHON="$work/stubs/python-unbind"
run_override
WPA3_PYTHON="$work/stubs/python"
state_is "inactive networkd-start"
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash start" ] || fail "unbound: $(cat "$WPA3_NETWORKD_FAILED")"
# sv restart that did nothing: the old (stock) networkd runs on. Never "active", and not "start" either
reset_case
export STUB_NO_RESTART=1
run_override
state_is "inactive no-restart"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash no-restart" ] || fail "records: $(cat "$WPA3_NETWORKD_FAILED")"
not_called "python|marker|"
latched
echo "PASS: networkd gone, restarted, not networkd.py or not the override: one strike; no restart at all: no waiver"

# wpa_supplicant: a foreign one runs where the fork's is bound and networkd did not go back to stock: three strikes on
# the bound binary, never "start"; the override goes back too
reset_case
export STUB_SUP=other
run_override
state_is "inactive supplicant-bind"; nothing_mounted
[ "$(cat "$WPA3_SUPPLICANT_FAILED")" = "$WPA3_SUPPLICANT_SHA256 bind" ] || fail "records: $(cat "$WPA3_SUPPLICANT_FAILED")"
[ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "networkd blamed"
[ "$(calls "sudo|sv|restart")" = 2 ] || fail "expected two restarts"
latched
for boot in 2 3; do
  new_boot
  run_override
  called "sudo|mount|--bind|$WPA3_RUN_DIR/wpa_supplicant|$WPA3_SUPPLICANT_SYS"
  [ "$(records "$WPA3_SUPPLICANT_FAILED" "$WPA3_SUPPLICANT_SHA256 bind")" = "$boot" ] || fail "boot $boot: $(cat "$WPA3_SUPPLICANT_FAILED")"
done
new_boot
run_override
state_is "active $override_hash unbound"
not_called "sudo|mount|--bind|$WPA3_RUN_DIR/wpa_supplicant|$WPA3_SUPPLICANT_SYS"
# no wpa_supplicant at the deadline (Wi-Fi down or slow, no wlan0): no record, nothing undone
reset_case
export STUB_SUP=none
run_override
state_is "active $override_hash not-running"
mounted "$WPA3_SUPPLICANT_SYS" || fail "wpa_supplicant unbound"
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] && [ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "a boot race recorded"
reset_case
rm -rf "$WPA3_WLAN"
run_override
state_is "active $override_hash no-wlan"
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] && [ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "no wlan0 recorded"
# networkd went back to stock within the window: a stock one is expected, unbound or not yet
for sup in fallback fallback-bound; do
  reset_case
  export STUB_SUP=$sup
  run_override
  state_is "active $override_hash fallback"
  mounted "$WPA3_NETWORKD_SYS" || fail "$sup: override unbound"
  [ "$(calls "sudo|sv|restart")" = 1 ] || fail "$sup: restarted again"
  [ ! -e "$WPA3_SUPPLICANT_FAILED" ] && [ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "$sup: launcher recorded the fallback"
done
echo "PASS: wpa_supplicant checks after the restart"

# --- a second run in the same boot only checks, against what is bound
reset_case
run_override
active_fork
# no state in the window: it stays as it is, unverified
: > "$STUB_CALLS"
echo silent > "$STUB_MARKER_STATE"
run_override
state_is "active $override_hash unverified"
{ mounted "$WPA3_NETWORKD_SYS" && mounted "$WPA3_SUPPLICANT_SYS"; } || fail "unbound"
not_called "sv|restart"; not_called "mount|"; not_called "umount|"
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] && [ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "recorded"
# a state without the marker: it stays as it is too, named so (no revert, no record)
: > "$STUB_CALLS"
echo stock > "$STUB_MARKER_STATE"
run_override
state_is "active $override_hash no-marker"
{ mounted "$WPA3_NETWORKD_SYS" && mounted "$WPA3_SUPPLICANT_SYS"; } || fail "unbound"
not_called "sv|restart"; not_called "mount|"; not_called "umount|"
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] && [ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "recorded"
echo yes > "$STUB_MARKER_STATE"
# a tree that pins another wpa_supplicant (same override): the bound one stays and nothing is recorded for either
old_sup=$WPA3_SUPPLICANT_SHA256
printf '# B
' >> "$DIR/wpa3/wpa_supplicant"
WPA3_SUPPLICANT_SHA256=$(hash "$DIR/wpa3/wpa_supplicant")
: > "$STUB_CALLS"
echo $(( $(cat "$STUB_NOW") + 30 )) > "$STUB_NOW"
run_override
state_is "active previous-pins $override_hash $old_sup"
not_called "sv|restart"; not_called "mount|"; not_called "umount|"
{ mounted "$WPA3_NETWORKD_SYS" && mounted "$WPA3_SUPPLICANT_SYS"; } || fail "unbound"
[ "$(hash "$WPA3_SUPPLICANT_SYS")" = "$old_sup" ] || fail "another wpa_supplicant bound"
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] && [ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "recorded"
# a tree with another override row, and one with both changed: the state names what runs, nothing changes
old_override=$override_hash
for sup_too in no yes; do
  [ "$sup_too" = yes ] || WPA3_SUPPLICANT_SHA256=$old_sup
  printf '# newer
' >> "$DIR/wpa3/networkd.py"
  override_hash=$(hash "$DIR/wpa3/networkd.py")
  WPA3_NETWORKD_OVERRIDES="$stock_hash:wpa3/networkd.py:$override_hash:$line_hash"
  [ "$sup_too" = no ] || WPA3_SUPPLICANT_SHA256=$(hash "$DIR/wpa3/wpa_supplicant")
  : > "$STUB_CALLS"
  run_override
  state_is "active previous-pins $old_override $old_sup"
  not_called "sv|restart"; not_called "mount|"; not_called "umount|"; not_called "install|"
  [ "$(hash "$WPA3_NETWORKD_SYS")" = "$old_override" ] || fail "another override bound"
  mounted "$WPA3_SUPPLICANT_SYS" || fail "wpa_supplicant unbound"
  [ ! -e "$WPA3_SUPPLICANT_FAILED" ] && [ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "recorded"
done
echo "PASS: a second run checks what is bound: unverified without a state, no-marker, previous pins left alone"

# --- networkd dies at its start: the wrapper fires within the check; one record, no extra restart
reset_case
export STUB_CRASH="1 0"
run_override
state_is "inactive service-failure"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash exit:1/0" ] || fail "records: $(cat "$WPA3_NETWORKD_FAILED")"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "restarted again after the wrapper"
[ ! -e "$WPA3_SUPPLICANT_FAILED" ] || fail "wpa_supplicant blamed"
: > "$STUB_CALLS"
unset STUB_CRASH
run_override
not_called "mount|"; not_called "sv|restart"; state_is "inactive service-failure"
echo "PASS: a crash at the start is recorded once by the wrapper, and holds for the boot"

# --- the finish wrapper itself
reset_case
run_override
active_fork
wrapper="$WPA3_NETWORKD_SERVICE/finish"
for args in "0 0" "-1 15"; do
  : > "$STUB_FINISH_LOG"
  # shellcheck disable=SC2086
  "$wrapper" $args > "$work/output" 2>&1
  grep -Fxq "stock finish networkd $args" "$STUB_FINISH_LOG" || fail "stock finish for $args"
  mounted "$WPA3_NETWORKD_SYS" || fail "unbound after $args"
done
[ ! -e "$WPA3_NETWORKD_FAILED" ] || fail "normal exits recorded"
for args in "1 0" "-1 9"; do
  : > "$STUB_FINISH_LOG"
  # shellcheck disable=SC2086
  "$wrapper" $args > "$work/output" 2>&1
  grep -Fxq "stock finish networkd $args" "$STUB_FINISH_LOG" || fail "stock finish for $args"
  nothing_mounted
  [ "$(hash "$WPA3_NETWORKD_SYS")" = "$stock_hash" ] || fail "stock networkd.py not back after $args"
  [ "$(hash "$WPA3_SUPPLICANT_SYS")" = "$WPA3_SUPPLICANT_STOCK_SHA256" ] || fail "stock wpa_supplicant not back after $args"
  state_is "inactive service-failure"
done
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash exit:1/0" ] || fail "idempotence: $(cat "$WPA3_NETWORKD_FAILED")"
echo "PASS: finish wrapper: (0,0) (-1,15) keep it, (1,0) puts stock back and records once, (-1,9) finds nothing left"
reset_case
run_override
export STUB_UMOUNT_RC=1
chmod a-w "$work/data"
: > "$STUB_FINISH_LOG"
"$WPA3_NETWORKD_SERVICE/finish" -1 9 > "$work/output" 2>&1 || fail "wrapper exit status"
chmod u+w "$work/data"
grep -Fxq "stock finish networkd -1 9" "$STUB_FINISH_LOG" || fail "a failing fork part blocked the stock finish"
unset STUB_UMOUNT_RC
: > "$STUB_FINISH_LOG"
printf '#!/bin/bash\n# WPA3 fork: networkd finish wrapper\n( exit 3 ) 2>&1 || true\n( false; exit 1 ) 2>&1 || true\n. %s finish networkd "$@"\n' "$WPA3_SERVICES_SH" > "$work/broken"
chmod +x "$work/broken"
"$work/broken" 1 0 > /dev/null 2>&1
grep -Fxq "stock finish networkd 1 0" "$STUB_FINISH_LOG" || fail "stock finish after a failing subshell"
echo "PASS: a failing fork part never blocks the stock finish"
# D4: the wrapper's own lines come after the stock finish's line, which services.sh prints last, after kill_all and the
# after_ hook (it blocks if the log hangs): nothing of the fork part writes to the log before the stock finish has run
reset_case
run_override
active_fork
"$WPA3_NETWORKD_SERVICE/finish" 1 0 > "$work/output" 2>&1
[ "$(cat "$work/output")" = "exited: code 1, signal 0
WPA3: networkd exited with code 1, signal 0: the stock networkd.py runs from now on in this boot" ] ||
  fail "not the stock finish's line, then the wrapper's"
"$WPA3_NETWORKD_SERVICE/finish" 1 0 > "$work/output" 2>&1
[ "$(cat "$work/output")" = "exited: code 1, signal 0" ] || fail "a fork part with nothing to say printed"
"$WPA3_NETWORKD_SERVICE/finish" 0 0 > "$work/output" 2>&1
[ "$(cat "$work/output")" = "exited: code 0, signal 0" ] || fail "a clean exit printed a fork line"
reset_case
run_override
active_fork
export STUB_UMOUNT_RC=1
"$WPA3_NETWORKD_SERVICE/finish" 1 0 > "$work/output" 2>&1
unset STUB_UMOUNT_RC
[ "$(sed -n 1p "$work/output")" = "exited: code 1, signal 0" ] || fail "the stock finish's line is not first when umount fails"
[ "$(grep -c '^WPA3: lazy unmount of .* failed$' "$work/output")" = 2 ] || fail "no lines for the failed unmounts"
[ "$(tail -1 "$work/output")" = "WPA3: networkd exited with code 1, signal 0: the stock networkd.py runs from now on in this boot" ] ||
  fail "the wrapper's last line is not last"
echo "PASS: D4: the wrapper prints its lines after the stock finish's, and nothing when it has none"

# --- who counts an exit (W1-W6), the launcher's token (L1-L3) and the second run's stops (C1-C2)
reset_case
run_override
active_fork
wrapper="$WPA3_NETWORKD_SERVICE/finish"
finish_row() {
  # $1 $2: the finish arguments. The stock finish runs whatever the row
  : > "$STUB_FINISH_LOG"
  "$wrapper" "$1" "$2" > "$work/output" 2>&1
  grep -Fxq "stock finish networkd $1 $2" "$STUB_FINISH_LOG" || fail "stock finish for $1 $2"
}
kept() {
  # $1: the state it still has. Nothing put back, nothing recorded
  { mounted "$WPA3_NETWORKD_SYS" && mounted "$WPA3_SUPPLICANT_SYS"; } || fail "unbound"
  state_is "$1"
  [ "$(records_total)" = 0 ] || fail "recorded: $(cat "$WPA3_NETWORKD_FAILED")"
  [ ! -e "$WPA3_SUPPLICANT_FAILED" ] || fail "wpa_supplicant recorded"
}
# W1: the token, whatever the exit: consumed, nothing else; the next abnormal exit is the override's again
for args in "1 0" "-1 9" "0 0" "-1 15" "139 11"; do
  printf '100\n' > "$token_file"
  finish_row "${args% *}" "${args#* }"
  [ ! -e "$token_file" ] || fail "token left after $args"
  kept "active $override_hash fork"
  grep -Fq "before the launcher's restart exited with code ${args% *}, signal ${args#* }: not counted" "$work/output" ||
    fail "no W1 line for $args"
done
# W3: runsv wants it down (sv down, force-stop, runit's stage 3): an abnormal exit is not counted
for args in "-1 9" "1 0" "-1 6"; do
  set_want d
  finish_row "${args% *}" "${args#* }"
  kept "active $override_hash fork"
  grep -Fq "while runsv wanted it down: not counted" "$work/output" || fail "no W3 line for $args"
done
# W5: want unreadable: not counted only while runit's stage 3 runs (PID 1's child /bin/bash /etc/runit/3)
for want in none short other; do
  set_want "$want"
  stage3 1
  finish_row -1 9
  kept "active $override_hash fork"
  grep -Fq "during the shutdown: not counted" "$work/output" || fail "no W5 line ($want)"
  rm -rf "$WPA3_PROC_ROOT/4242"
done
set_want none
stage3 77  # not runit's: a /bin/bash /etc/runit/3 someone else started
finish_row -1 9
nothing_mounted; state_is "inactive service-failure"
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash exit:-1/9" ] || fail "W5 without stage 3: $(cat "$WPA3_NETWORKD_FAILED")"
rm -rf "$WPA3_PROC_ROOT/4242"
for want in short long other; do
  reset_case
  run_override
  set_want "$want"
  finish_row 1 0
  nothing_mounted; state_is "inactive service-failure"
  [ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash exit:1/0" ] || fail "W5 ($want): $(cat "$WPA3_NETWORKD_FAILED")"
done
# W4 needs want u, so stage 3 does not matter then; both binds go back
reset_case
run_override
stage3 1
finish_row 1 0
nothing_mounted; state_is "inactive service-failure"
[ "$(hash "$WPA3_SUPPLICANT_SYS")" = "$WPA3_SUPPLICANT_STOCK_SHA256" ] || fail "W4: stock wpa_supplicant not back"
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash exit:1/0" ] || fail "W4: $(cat "$WPA3_NETWORKD_FAILED")"
[ -d "$claim_dir" ] || fail "W4 did not claim"
# W6: not bound (stock networkd.py, or put back already): nothing, whatever the want
for want in u none; do
  set_want "$want"
  finish_row 1 0
  [ "$(records_total)" = 1 ] || fail "W6 recorded ($want)"
done
# ... and when what is bound over networkd.py is not the override (read through the bind): not even an unmount
reset_case
run_override
printf '# another file\n' > "$WPA3_NETWORKD_SYS"
finish_row 1 0
kept "active $override_hash fork"
[ ! -d "$claim_dir" ] || fail "W6 claimed"
echo "PASS: W1 token consumed whatever the exit; W3 want down and W5 stage 3 not counted; W4 want up records once; W6"

# F1: three boots that each end in runit's stage 3 (force-stop: KILL, -1 9, want down): no record, and boot 4 is active
reset_case
for boot in 1 2 3 4; do
  [ "$boot" = 1 ] || new_boot
  run_override
  active_fork
  [ "$boot" = 4 ] && break
  sv force-stop "$WPA3_NETWORKD_SERVICE" > "$work/output" 2>&1
  grep -Fq "while runsv wanted it down: not counted" "$work/output" || fail "boot $boot: no W3 line"
  grep -Fxq "stock finish networkd -1 9" "$STUB_FINISH_LOG" || fail "boot $boot: stock finish"
  [ "$(records_total)" = 0 ] || fail "boot $boot: shutdown recorded: $(cat "$WPA3_NETWORKD_FAILED")"
done
# the same KILL while runsv wants it up (a real failure): records 1, 2, 3, then retry-limit at boot 4
reset_case
for boot in 1 2 3 4; do
  [ "$boot" = 1 ] || new_boot
  run_override
  if [ "$boot" = 4 ]; then
    state_is "inactive retry-limit"; refused_quietly
    break
  fi
  active_fork
  "$WPA3_NETWORKD_SERVICE/finish" -1 9 > "$work/output" 2>&1
  [ "$(records "$WPA3_NETWORKD_FAILED" "$override_hash exit:-1/9")" = "$boot" ] || fail "boot $boot: $(cat "$WPA3_NETWORKD_FAILED")"
done
echo "PASS: F1: three shutdowns (KILL, want down) leave boot 4 active; three KILLs with want up refuse it"

# L1: the token names the stock process, is root's, written before the bind, and is gone at the end of the run
reset_case
# shellcheck disable=SC2016  # expanded by the hook's shell
hook_sudo "mount --bind *" 'cat "$WPA3_RUN_DIR/networkd.restart-token" > "$STUB_HOOK_OUT"'
run_override
active_fork
[ "$(cat "$STUB_HOOK_OUT")" = 100 ] || fail "token at the bind: $(cat "$STUB_HOOK_OUT" 2>/dev/null)"
called "sudo|tee|$token_file"
[ ! -e "$token_file" ] || fail "token left after the run"
grep -Fq "the networkd that ran before the launcher's restart exited with code -1, signal 15: not counted" "$work/output" ||
  fail "the restart's stop did not consume the token"
# the stock process exits abnormally at the launcher's own restart: not the override's (B2 counted it)
for args in "1 0" "-1 9" "143 0"; do
  reset_case
  export STUB_STOP_ARGS="$args"
  run_override
  active_fork
  [ "$(records_total)" = 0 ] || fail "stock exit $args at the restart recorded: $(cat "$WPA3_NETWORKD_FAILED")"
  [ ! -e "$token_file" ] || fail "token left ($args)"
done
# networkd not up before the restart: no token, so a crash of the override at its start is the wrapper's, recorded once
reset_case
: > "$STUB_SV_PID"
export STUB_CRASH="1 0"
run_override
not_called "sudo|tee|$token_file"
state_is "inactive service-failure"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash exit:1/0" ] || fail "down at L1: $(cat "$WPA3_NETWORKD_FAILED")"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "restarted again"
# a failed bind removes the token it wrote
reset_case
export STUB_MOUNT_FAIL="$WPA3_NETWORKD_SYS"
run_override
state_is "inactive bind"; [ ! -e "$token_file" ] || fail "token left after a failed bind"
# L2: sv restart did nothing (the stock process runs on): the token stays until the revert unbinds, then goes; that
# process exiting later, however it ends, is not counted (nothing is bound any more)
reset_case
export STUB_NO_RESTART=1
run_override
state_is "inactive no-restart"; nothing_mounted
[ ! -e "$token_file" ] || fail "token left after no-restart"
"$wrapper" 1 0 > "$work/output" 2>&1
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash no-restart" ] || fail "late stop recorded: $(cat "$WPA3_NETWORKD_FAILED")"
# a token left by a launcher run that ended early is cleared by the next run's check: the override's crash counts again
reset_case
run_override
printf '100\n' > "$token_file"
run_override
active_fork
[ ! -e "$token_file" ] || fail "stale token kept by the check"
"$wrapper" 1 0 > "$work/output" 2>&1
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash exit:1/0" ] || fail "after a stale token: $(cat "$WPA3_NETWORKD_FAILED")"
echo "PASS: L1 token only for an up stock process, before the bind; L2 gone at the end of the run; stale tokens cleared"

# L3: one owner. The launcher reverts and the override exits abnormally just before its unbind: the launcher's record
reset_case
export STUB_MARKER=never
# shellcheck disable=SC2016
hook_sudo "umount -l *" '"$WPA3_NETWORKD_SERVICE/finish" 1 0 > "$STUB_HOOK_OUT" 2>&1'
run_override
[ ! -f "$STUB_SUDO_HOOK_ARMED" ] || fail "hook not run"
state_is "inactive no-state"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash no-state" ] || fail "two owners: $(cat "$WPA3_NETWORKD_FAILED")"
grep -Fxq "stock finish networkd 1 0" "$STUB_FINISH_LOG" || fail "stock finish in the race"
# the wrapper reverts first, just before the launcher's claim: the wrapper's record, and no second restart
reset_case
export STUB_MARKER=never
# shellcheck disable=SC2016
hook_sudo "mkdir -- *networkd.revert" '"$WPA3_NETWORKD_SERVICE/finish" 1 0 > "$STUB_HOOK_OUT" 2>&1'
run_override
[ ! -f "$STUB_SUDO_HOOK_ARMED" ] || fail "hook not run"
state_is "inactive service-failure"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash exit:1/0" ] || fail "two owners: $(cat "$WPA3_NETWORKD_FAILED")"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "the launcher restarted after the wrapper's revert"
grep -Fq "the finish wrapper put stock back and recorded it" "$work/output" || fail "no line for the wrapper's revert"
latched
echo "PASS: L3: the launcher's revert and the wrapper's never both record one failure, whichever comes first"

# C1: the second run finds networkd down because runsv wants it down (sv down): kept as it is, named so
reset_case
run_override
sv down "$WPA3_NETWORKD_SERVICE" > /dev/null
printf '100\n' > "$token_file"  # and a token left by a launcher run that ended early: the check clears it
: > "$STUB_CALLS"
run_override
kept "active $override_hash down"
[ ! -e "$token_file" ] || fail "stale token kept by a check that found networkd down"
not_called "sv|restart"; not_called "umount|"
# not latched: once it is up again, the next run checks it as before
sv up "$WPA3_NETWORKD_SERVICE"
echo yes > "$STUB_MARKER_STATE"
cp "$WPA3_SUPPLICANT_SYS" "$WPA3_PROC_ROOT/5000/exe"; echo 5000 > "$STUB_PGREP"
run_override
active_fork
[ "$(records_total)" = 0 ] || fail "recorded after sv up"
# C2: down while runsv wants it up (or its want cannot be read), or another process: put back, three strikes
for how in want-u want-none cmdline; do
  reset_case
  run_override
  case "$how" in
    want-u) : > "$STUB_SV_PID" ;;
    want-none) : > "$STUB_SV_PID"; set_want none ;;
    cmdline) printf '/usr/bin/python3\0-IB\0other.py\0' > "$WPA3_PROC_ROOT/$(cat "$STUB_SV_PID")/cmdline" ;;
  esac
  : > "$STUB_CALLS"
  run_override
  state_is "inactive check"; nothing_mounted
  [ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash check" ] || fail "$how: $(cat "$WPA3_NETWORKD_FAILED")"
  [ "$(calls "sudo|sv|restart|$WPA3_NETWORKD_SERVICE")" = 1 ] || fail "$how: no plain restart"
  not_called "force-"
  latched
done
# never one strike: boot 2 binds again; three boots of it refuse the override
for boot in 2 3; do
  new_boot
  run_override
  active_fork
  : > "$STUB_SV_PID"
  run_override
  [ "$(records "$WPA3_NETWORKD_FAILED" "$override_hash check")" = "$boot" ] || fail "boot $boot: $(cat "$WPA3_NETWORKD_FAILED")"
done
new_boot
run_override
state_is "inactive retry-limit"
echo "PASS: C1 down on purpose is kept (active down); C2 is a three-strike check revert"

# --- R1: the revert claim is the latch of the boot. The review's case (finding 1): the override exits abnormally while
# the launcher waits for wpa_supplicant (the first sleep of that loop), a later launcher run, and another abnormal exit
no_violations() {
  [ ! -s "$STUB_VIOLATIONS" ] || fail "$1: $(cat "$STUB_VIOLATIONS")"
}
claimed_stock() {
  # $1: the state. The claim is there, nothing is bound, the state holds, and the one record is $2
  [ -d "$claim_dir" ] || fail "no claim"
  nothing_mounted; state_is "$1"
  [ "$(records_total)" = 1 ] && [ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash $2" ] ||
    fail "records: $(cat "$WPA3_NETWORKD_FAILED" 2>/dev/null)"
}
reset_case
export STUB_SUP=none STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log"
: > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
first_sup_sleep=$(
  run_override
  grep -n "^sleep@wpa3_networkd_verify:" "$STUB_POINT_LOG" | sed -n 2p | cut -d: -f1
)
[ -n "$first_sup_sleep" ] || fail "no sleep in the wpa_supplicant loop"
reset_case
export STUB_SUP=none STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log" STUB_POINT_AT="$first_sup_sleep"
: > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
run_override
unset STUB_POINT_AT
claimed_stock "inactive service-failure" "exit:1/0"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "restarted again"
: > "$STUB_CALLS"
run_override
claimed_stock "inactive service-failure" "exit:1/0"
not_called "mount|"; not_called "sv|restart"; not_called "umount|"
grep -Fq "went back to stock in this boot (inactive service-failure)" "$work/output" || fail "no latch line"
crash_now 1 0 "the second exit"
claimed_stock "inactive service-failure" "exit:1/0"
run_override
claimed_stock "inactive service-failure" "exit:1/0"
not_called "mount|"; not_called "sv|restart"
no_violations "the review's case"
echo "PASS: R1 the review's case: no rebind after a wrapper revert, the state stays inactive, one record"

# the wrapper reverts between settle's checks and its write of "active": the write is repaired, the wrapper's state
# stands (hook: just before the state file is written)
reset_case
# shellcheck disable=SC2016
hook_sudo "tee *wpa3_networkd_state" '"$WPA3_NETWORKD_SERVICE/finish" 1 0 > "$STUB_HOOK_OUT" 2>&1'
run_override
[ ! -f "$STUB_SUDO_HOOK_ARMED" ] || fail "hook not run"
claimed_stock "inactive service-failure" "exit:1/0"
latched
echo "PASS: R1 settle does not leave active over a wrapper revert"

# networkd itself went back to the stock wpa_supplicant (its marker not written yet): active <sha> unbound, no claim
reset_case
export STUB_SUP=fallback-unmarked
run_override
state_is "active $override_hash unbound"
mounted "$WPA3_NETWORKD_SYS" || fail "override unbound"
if mounted "$WPA3_SUPPLICANT_SYS"; then fail "wpa_supplicant still bound"; fi
[ ! -e "$claim_dir" ] || fail "claimed"
[ "$(records_total)" = 0 ] && [ ! -e "$WPA3_SUPPLICANT_FAILED" ] || fail "recorded"
echo "PASS: R1 networkd's own wpa_supplicant fallback still ends in active <sha> unbound, without a claim"

# the override's own bind is gone at settle's write and nothing is claimed (unmounted from outside during the
# wpa_supplicant wait): the run's check failed after all, as when verify sees it: one strike
reset_case
export STUB_SUP=none STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log" STUB_POINT_AT="$first_sup_sleep"
# shellcheck disable=SC2016
export STUB_POINT_DO='umount -l "$WPA3_NETWORKD_SYS"'
: > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
run_override
state_is "inactive networkd-start"; nothing_mounted
[ "$(cat "$WPA3_NETWORKD_FAILED")" = "$override_hash start" ] || fail "records: $(cat "$WPA3_NETWORKD_FAILED")"
[ -d "$claim_dir" ] || fail "no claim"
echo "PASS: R1 an override unbound before settle's write fails the check (start), never active"

# a claim with the override still bound (a run stopped between its claim and its unbind, or an unmount that failed):
# the next run unbinds both, records nothing, restarts nothing; an active or missing state becomes inactive
for before in "active" "inactive no-state" "none"; do
  reset_case
  run_override
  active_fork
  mkdir "$claim_dir"
  case "$before" in
    active) ;;
    none) rm -f "$WPA3_NETWORKD_STATE" ;;
    *) printf '%s\n' "$before" > "$WPA3_NETWORKD_STATE" ;;
  esac
  : > "$STUB_CALLS"
  run_override
  nothing_mounted
  [ "$(records_total)" = 0 ] || fail "$before: recorded"
  not_called "sv|restart"; not_called "sudo|mount|"
  case "$before" in
    "inactive no-state") state_is "inactive no-state" ;;
    *) state_is "inactive service-failure" ;;
  esac
  [ "$(hash "$WPA3_NETWORKD_SYS")" = "$stock_hash" ] || fail "$before: stock not back"
done
# the finish wrapper finds the revert claimed and the override still bound: it unbinds both, and does not record
reset_case
run_override
mkdir "$claim_dir"
finish_row 1 0
nothing_mounted
[ "$(records_total)" = 0 ] || fail "recorded under a claim"
grep -Fq "after its revert was claimed: unbound, not recorded again" "$work/output" || fail "no claimed line"
echo "PASS: R1 a claim is a latch: a bound override under it goes without a record, from the launcher or the wrapper"

# the sweep: for each sleep or poll point of a first run (the stubs and the fake sleep count them), one abnormal exit
# with want up there (1 0, and -1 9), then two more launcher runs and one more abnormal exit. The invariant is checked
# at every point of every run and after every step; the sleep sites hit must be all of the code's. Each injected exit
# comes with want up and is logged by what it ended (STUB_INJECT_LOG)
sleep_sites=$(awk '/^ *function wpa3_[a-z_]* \{$/ { name = $2 } /"\$pause" 1/ && name ~ /^wpa3_networkd_/ { print name ":" NR }' \
  "$work/functions.sh" | sort -u)
[ "$(printf '%s\n' "$sleep_sites" | wc -l | tr -d ' ')" -ge 3 ] || fail "sleep sites: $sleep_sites"
: > "$work/sites-hit"; : > "$work/injected"
sweep_total=0 runs=0
# "": the plain activation (active <sha> fork)
for scenario in "" "STUB_SUP=none" "STUB_MARKER=never" "STUB_NO_RESTART=1" "STUB_SUP=other"; do
  # the number of points of this first run, without an exit
  reset_case
  export WPA3_NETWORKD_WINDOW=2 STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log"
  for assignment in $scenario; do export "${assignment?}"; done
  : > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
  run_override
  no_violations "${scenario:-plain}, no exit"
  [ -n "$scenario" ] || state_is "active $override_hash fork"
  runs=$(( runs + 1 ))
  points=$(cat "$STUB_POINT_COUNT")
  sed -n 's/^\(sleep@.*\)/\1/p' "$STUB_POINT_LOG" | sed 's/^sleep@//' >> "$work/sites-hit"
  for exit_args in "1 0" "-1 9"; do
    k=1
    while [ "$k" -le "$points" ]; do
      reset_case
      export WPA3_NETWORKD_WINDOW=2 STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log" STUB_POINT_AT="$k"
      export STUB_POINT_EXIT="$exit_args" STUB_INJECT_LOG="$work/injected"
      for assignment in $scenario; do export "${assignment?}"; done
      : > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
      where="[${scenario:-plain}] exit $exit_args at point $k/$points"
      run_override
      check_invariant "$where: after run 1"
      unset STUB_POINT_AT STUB_NO_RESTART STUB_INJECT_LOG
      run_override
      check_invariant "$where: after run 2"
      run_override
      check_invariant "$where: after run 3"
      set_want u
      crash_now 1 0 "$where: the last exit"
      check_invariant "$where: after the last exit"
      no_violations "$where"
      sweep_total=$(( sweep_total + 1 ))
      k=$(( k + 1 ))
    done
  done
done
missing=$(sort -u "$work/sites-hit" | comm -13 - <(printf '%s\n' "$sleep_sites"))
[ -z "$missing" ] || fail "sleep sites never hit: $missing"
injected_bound=$(grep -cx bound "$work/injected" || true)
injected_stock=$(grep -cx stock "$work/injected" || true)
injected_none=$(grep -cx none "$work/injected" || true)
[ $(( injected_bound + injected_stock + injected_none )) = "$sweep_total" ] || fail "injections: $(sort "$work/injected" | uniq -c)"
[ "$injected_bound" -gt 0 ] || fail "no injected exit ended the bound override"
echo "PASS: R1 sweep: $sweep_total interleavings (an abnormal exit with want up at each sleep or poll point of $runs first runs: $injected_bound ended the bound override, $injected_stock another process, $injected_none found none), invariant held"

# --- an older wrapper of ours is replaced; the stock finish is accepted
reset_case
printf '#!/bin/bash\n# WPA3 fork: networkd finish wrapper, older\n( true ) || true\n%s\n' ". $WPA3_SERVICES_SH finish networkd \"\$@\"" > "$WPA3_NETWORKD_SERVICE/finish"
run_override
active_fork
grep -Fq "wpa3_networkd_finish" "$WPA3_NETWORKD_SERVICE/finish" || fail "older wrapper kept"
echo "PASS: wpa3_networkd_override"
