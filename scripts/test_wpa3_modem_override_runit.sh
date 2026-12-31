#!/usr/bin/env bash
# The runit modem launcher (launcher-modem-runit.patch, with the helpers of launcher-wpa3-runit.patch it is stacked on),
# extracted and run under strict bash with fake sudo, sv, mount, umount, install and python over a scratch tree. Also
# runs the finish wrapper it installs.
# Usage: test_wpa3_modem_override_runit.sh [LAUNCHER WORKDIR]   (no arguments: the functions from the two patches)
set -euo pipefail
if [ "$#" = 0 ]; then
  scratch=$(mktemp -d)
  trap 'rm -rf "$scratch"' EXIT
  for patch in launcher-wpa3-runit.patch launcher-modem-runit.patch; do
    sed -n '/^+function wpa3_.* {$/,/^+}$/p' "$(dirname "$0")/../patches/$patch" | sed 's/^+//'
  done > "$scratch/launcher.sh"
  set -- "$scratch/launcher.sh" "$scratch"
fi
work="$2/modem tests"
mkdir -p "$work/stubs"
sed -n '/^function wpa3_.* {$/,/^}$/p' "$1" > "$work/functions.sh"
# shellcheck source=/dev/null
source "$work/functions.sh"
declare -F wpa3_modem_override wpa3_modem_finish wpa3_modem_status wpa3_runit_running wpa3_mounted >/dev/null

export PATH="$work/stubs:$PATH"
export STUB_CALLS="$work/calls" STUB_STORE="$work/store" STUB_NOW="$work/now" STUB_SV_PID="$work/sv-pid"
export STUB_SV_START="$work/sv-start" STUB_FINISH_LOG="$work/finish-log" STUB_OVERRIDE_SRC="$work/override-source"
export STUB_PENDING="$work/pending" STUB_SV_LAST="$work/sv-last" STUB_SUDO_HOOK_ARMED="$work/sudo-hook-armed"
export STUB_HOOK_OUT="$work/hook-output" STUB_VIOLATIONS="$work/violations" STUB_CLAIM="$work/run/wpa3/modem.revert"
export STUB_SV_KIND="$work/sv-kind" STUB_PENDING_START="$work/pending-start" STUB_TOKEN="$work/run/wpa3/modem.restart-token"
export WPA3_PROC_ROOT="$work/proc" WPA3_RUNIT_SERVICE_ROOT="$work/run/service" WPA3_SYSTEMD_RUN="$work/run/systemd/system"
# services.sh without a space in its path: like the generator, the stock finish line does not quote it
export WPA3_MODEM_SYS="$work/usr/comma/modem.py" WPA3_SERVICES_SH="$2/services.sh"
export WPA3_MODEM_SERVICE_DIR="$work/run/service/modem" WPA3_RUN_DIR="$work/run/wpa3"
export WPA3_MODEM_STATE="$work/run/wpa3_modem_state" WPA3_MODEM_FAILED="$work/data/wpa3_modem_failed"
export WPA3_MODEM_OFF="$work/data/wpa3_modem_off" WPA3_MODEM_STATUS="$work/dev/shm/modem" WPA3_MODEM_AUTH_DIR="$work/dev/shm"
export WPA3_MOUNTINFO="$work/mountinfo" WPA3_PYTHON="$work/stubs/python"
export WPA3_MODEM_CLOCK=fake_clock WPA3_MODEM_SLEEP=fake_sleep
export DIR="$work/openpilot"

log_call() { printf '%s' "$1" >> "$STUB_CALLS"; shift; printf '|%s' "$@" >> "$STUB_CALLS"; printf '\n' >> "$STUB_CALLS"; }
export -f log_call

# The invariant of the revert claim (R1), for the stubs too. stub_mounted: mountinfo has $1. stub_records: the records of
# this boot. check_invariant $1: if the revert is claimed, modem.py is not bound and the state is "inactive ..."; never
# more than one record in a boot. A breach goes to STUB_VIOLATIONS, named $1
stub_mounted() { grep -Fq " / ${1// /\\040} rw " "$WPA3_MOUNTINFO" 2>/dev/null; }
stub_records() {
  local n=0
  if [ -f "$WPA3_MODEM_FAILED" ]; then
    while IFS= read -r _; do n=$(( n + 1 )); done < "$WPA3_MODEM_FAILED"
  fi
  echo "$n"
}
check_invariant() {
  local state="" records
  { read -r state < "$WPA3_MODEM_STATE"; } 2>/dev/null || state=""
  if [ -e "$STUB_CLAIM" ]; then
    if stub_mounted "$WPA3_MODEM_SYS"; then echo "$1: claimed, but still bound" >> "$STUB_VIOLATIONS"; fi
    case "$state" in "inactive "*) ;; *) echo "$1: claimed, but the state is '$state'" >> "$STUB_VIOLATIONS" ;; esac
  fi
  records=$(stub_records)
  [ "$records" -le 1 ] || echo "$1: $records records in one boot" >> "$STUB_VIOLATIONS"
}
# crash_now CODE SIGNAL $3: modem.py exits so now; runsv runs its finish and starts it again from whatever is at
# modem.py. When the process was the override (started from the bind, STUB_SV_KIND), still bound, and runsv wanted it
# up, the exit leaves modem.py unbound and either one new record or a claim that was there before it (named $3 in
# STUB_VIOLATIONS). The stock process that ran before the launcher's restart is not the override, bind or not
crash_now() {
  # $4: for an exit the sweep injects, a log that gets what it ended: bound (the override, bound), stock (another
  # process) or none (no process: nothing exits). Such an exit must come while runsv wants the service up
  local bound=0 want claimed=0 before after
  if [ ! -s "$STUB_SV_PID" ]; then
    [ -z "${4:-}" ] || echo none >> "$4"
    return 0
  fi
  if [ "$(cat "$STUB_SV_KIND" 2>/dev/null)" = override ] && stub_mounted "$WPA3_MODEM_SYS"; then bound=1; fi
  want=$(od -An -v -tx1 -j17 -N1 "$WPA3_MODEM_SERVICE_DIR/supervise/status" 2>/dev/null | tr -d ' ')
  if [ -n "${4:-}" ]; then
    if [ "$bound" = 1 ]; then echo bound >> "$4"; else echo stock >> "$4"; fi
    [ "$want" = 75 ] || echo "$3: injected with want '$want', not u" >> "$STUB_VIOLATIONS"
  fi
  [ ! -e "$STUB_CLAIM" ] || claimed=1
  before=$(stub_records)
  sv _exit "$WPA3_MODEM_SERVICE_DIR" "$1" "$2" >> "$STUB_FINISH_LOG.crash" 2>&1 || true
  after=$(stub_records)
  [ "$after" -le $(( before + 1 )) ] || echo "$3: one exit, $(( after - before )) records" >> "$STUB_VIOLATIONS"
  if [ "$bound" = 1 ] && [ "$want" = 75 ]; then
    if stub_mounted "$WPA3_MODEM_SYS"; then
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
# The launcher's state reader (python -I -c CODE PATH WINDOW) over the state file as modem.py leaves it: the fork's
# marker (0), a state without it (1, at the end of the window), or no state (2, at the end of the window). The real
# reader is tested in test_agnos21_runit.py. STUB_PID_CHANGE: modem restarts while it waits.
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
  printf '/usr/bin/python3\0-u\0%s\0' "$WPA3_MODEM_SYS" > "$WPA3_PROC_ROOT/$pid/cmdline"
fi
if grep -q '"fork_apn_auth": "\(none\|pap\|chap\)"' "$4" 2>/dev/null; then exit 0; fi
echo $(( $(cat "$STUB_NOW") + $5 )) > "$STUB_NOW"
if grep -q '^{' "$4" 2>/dev/null; then exit 1; fi
exit 2
SH
# runsv as far as the launcher sees it. sv restart TERMs modem when it runs; it stops after STUB_STOP_DELAY seconds of
# the fake clock (STUB_STOP_ARGS: the finish arguments of that stop, "-1 15" by default: AGNOS 21's modem.py has no TERM
# handler) and starts again from /usr/comma/modem.py; when modem is down, sv restart only starts it (no finish). The
# override publishes its state with the marker (STUB_MARKER: never, a silent one; stock, a state without it), the stock
# one without; nothing removes the state at a stop (AGNOS 21's modem.py has no stop()), the next process replaces it. STUB_CRASH="code signal": it dies at its start. STUB_NO_RESTART: sv
# restart does nothing. STUB_SV_DOWN: modem stays down. STUB_CMDLINE: another script. supervise/status carries runsv's
# want: u after restart and up, d after down (TERM: finish -1 15), force-stop (KILL: finish -1 9) and once. STUB_START_LAG: runsv starts ./run
# that many seconds after the old process ended (sv status shows "finish:" meanwhile); STUB_FINISH_LATE: its ./finish
# runs only then too. "sv _exit SERVICE CODE SIGNAL" is not the launcher's: modem.py exits so, runsv runs its finish and
# starts it again (the sweep).
cat > "$work/stubs/sv" <<'SH'
#!/usr/bin/env bash
set -eu
log_call sv "$@"
now=$(cat "$STUB_NOW")
write_want() {
  mkdir -p "$1/supervise"
  { head -c 17 /dev/zero; printf '%s' "$2"; head -c 2 /dev/zero; } > "$1/supervise/status"
}
start_modem() {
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
  printf '/usr/bin/python3\0-u\0%s\0' "${STUB_CMDLINE:-$WPA3_MODEM_SYS}" > "$WPA3_PROC_ROOT/$pid/cmdline"
  if ! cmp -s "$WPA3_MODEM_SYS" "$STUB_OVERRIDE_SRC"; then
    echo stock > "$STUB_SV_KIND"
    printf '{\n  "state": "INITIALIZING"\n}\n' > "$WPA3_MODEM_STATUS"
  else
    echo override > "$STUB_SV_KIND"
    case "${STUB_MARKER:-}" in
      never) ;;
      stock) printf '{\n  "state": "INITIALIZING"\n}\n' > "$WPA3_MODEM_STATUS" ;;
      *) printf '{\n  "state": "INITIALIZING",\n  "fork_apn_auth": "chap"\n}\n' > "$WPA3_MODEM_STATUS" ;;
    esac
  fi
}
exit_modem() {
  # $1 $2 the finish arguments: the process ends; its state stays until the next process publishes (STUB_STATE_GONE:
  # no state file after it, as on a boot where stock never published one)
  [ -z "${STUB_STATE_GONE:-}" ] || rm -f "$WPA3_MODEM_STATUS"
  cat "$STUB_SV_PID" > "$STUB_SV_LAST"
  : > "$STUB_SV_PID"
}
stop_modem() {
  # $1 the service, $2 $3 the finish arguments
  [ -s "$STUB_SV_PID" ] || return 0
  exit_modem "$2" "$3"
  "$1/finish" "$2" "$3" || true
}
start_and_crash() {
  start_modem
  if [ -n "${STUB_CRASH:-}" ]; then
    # shellcheck disable=SC2086
    stop_modem "$1" $STUB_CRASH
    start_modem
  fi
}
stop_and_start() {
  rm -f "$STUB_PENDING"
  if [ -n "${STUB_START_LAG:-}" ]; then
    # runsv runs ./finish, and ./run STUB_START_LAG seconds after the process ended (lines: time, service, late finish)
    if [ -n "${STUB_FINISH_LATE:-}" ]; then
      # shellcheck disable=SC2086
      [ ! -s "$STUB_SV_PID" ] || exit_modem ${STUB_STOP_ARGS:--1 15}
      printf '%s\n%s\n%s\n' "$(( now + STUB_START_LAG ))" "$1" "${STUB_STOP_ARGS:--1 15}" > "$STUB_PENDING_START"
    else
      # shellcheck disable=SC2086
      stop_modem "$1" ${STUB_STOP_ARGS:--1 15}
      printf '%s\n%s\n\n' "$(( now + STUB_START_LAG ))" "$1" > "$STUB_PENDING_START"
    fi
    return 0
  fi
  # shellcheck disable=SC2086
  stop_modem "$1" ${STUB_STOP_ARGS:--1 15}
  start_and_crash "$1"
}
if [ -f "$STUB_PENDING" ] && [ "$now" -ge "$(cut -d ' ' -f 1 "$STUB_PENDING")" ]; then
  stop_and_start "$(cut -d ' ' -f 2- "$STUB_PENDING")"
fi
if [ -f "$STUB_PENDING_START" ] && [ "$now" -ge "$(sed -n 1p "$STUB_PENDING_START")" ]; then
  service=$(sed -n 2p "$STUB_PENDING_START") late=$(sed -n 3p "$STUB_PENDING_START")
  rm -f "$STUB_PENDING_START"
  # shellcheck disable=SC2086
  [ -z "$late" ] || "$service/finish" $late || true
  start_and_crash "$service"
fi
case "$1" in
  status)
    [ -z "${STUB_POINT_COUNT:-}" ] || point sv-status
    if [ -s "$STUB_SV_PID" ]; then
      printf 'run: %s: (pid %s) %ss; run: log: (pid 9) 99s\n' "$2" "$(cat "$STUB_SV_PID")" "$(( now - $(cat "$STUB_SV_START") ))"
    elif [ -f "$STUB_PENDING_START" ]; then
      printf 'finish: %s: (pid 999) 0s, normally up; run: log: (pid 9) 99s\n' "$2"
    else
      printf 'down: %s: 5s, normally up\n' "$2"
    fi ;;
  _exit) [ ! -s "$STUB_SV_PID" ] || { rm -f "$STUB_PENDING"; stop_modem "$2" "$3" "$4"; start_modem; } ;;
  restart)
    write_want "$2" u
    [ -z "${STUB_NO_RESTART:-}" ] || exit 0
    if [ -f "$STUB_PENDING_START" ]; then
      :  # runsv is running ./finish: it starts ./run after it anyway
    elif [ ! -s "$STUB_SV_PID" ]; then
      start_and_crash "$2"
    elif [ "${STUB_STOP_DELAY:-0}" = 0 ]; then
      stop_and_start "$2"
    elif [ ! -f "$STUB_PENDING" ]; then
      printf '%s %s\n' "$(( now + STUB_STOP_DELAY ))" "$2" > "$STUB_PENDING"
    fi ;;
  down) write_want "$2" d; stop_modem "$2" -1 15 ;;  # TERM (runit's stage 3: sv down for every service)
  force-stop) write_want "$2" d; stop_modem "$2" -1 9 ;;  # an operator's: KILL past the -w wait
  once) write_want "$2" d ;;
  up) write_want "$2" u; [ -s "$STUB_SV_PID" ] || start_modem ;;
  *) echo "unexpected sv arguments: $*" >&2; exit 99 ;;
esac
SH
chmod +x "$work"/stubs/*

fail() { echo "FAIL: $*" >&2; [ ! -f "$work/output" ] || sed 's/^/  | /' "$work/output" >&2; exit 1; }
hash() { sha256sum < "$1" | cut -d ' ' -f 1; }
called() { grep -Fxq -- "$*" "$STUB_CALLS" || fail "missing call: $*"; }
not_called() { if grep -Fq -- "$*" "$STUB_CALLS"; then fail "unexpected call: $*"; fi; }
calls() { grep -Fc -- "$*" "$STUB_CALLS" || true; }
state_is() { [ "$(cat "$WPA3_MODEM_STATE" 2>/dev/null)" = "$*" ] || fail "state $(cat "$WPA3_MODEM_STATE" 2>/dev/null || echo none), expected $*"; }
no_state() { [ ! -e "$WPA3_MODEM_STATE" ] || fail "state written: $(cat "$WPA3_MODEM_STATE")"; }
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
  wpa3_modem_override > "$work/output" 2>&1
}
auth_files() { find "$WPA3_MODEM_AUTH_DIR" -name 'modem_pppd_auth_*' | wc -l | tr -d ' '; }
token_file="$WPA3_RUN_DIR/modem.restart-token" claim_dir="$WPA3_RUN_DIR/modem.revert"
set_want() {
  # runsv's want in modem's supervise/status: u, d, short or long (not 20 bytes; long has a d at byte 17),
  # other (byte 17 neither) or none (no file)
  mkdir -p "$WPA3_MODEM_SERVICE_DIR/supervise"
  case "$1" in
    u|d|x) { head -c 17 /dev/zero; printf '%s' "$1"; head -c 2 /dev/zero; } > "$WPA3_MODEM_SERVICE_DIR/supervise/status" ;;
    short) printf 'u' > "$WPA3_MODEM_SERVICE_DIR/supervise/status" ;;
    long) { head -c 17 /dev/zero; printf 'd'; head -c 6 /dev/zero; } > "$WPA3_MODEM_SERVICE_DIR/supervise/status" ;;
    other) set_want x ;;
    none) rm -f "$WPA3_MODEM_SERVICE_DIR/supervise/status" ;;
  esac
}
stage3() {
  # runit's stage 3 as /proc shows it: /bin/bash /etc/runit/3, its parent $1 (1: PID 1's own child, as runit starts it)
  mkdir -p "$WPA3_PROC_ROOT/4242"
  printf '/bin/bash\0/etc/runit/3\0' > "$WPA3_PROC_ROOT/4242/cmdline"
  printf 'Name:\t3\nPPid:\t%s\n' "$1" > "$WPA3_PROC_ROOT/4242/status"
}
records_total() { if [ -f "$WPA3_MODEM_FAILED" ]; then wc -l < "$WPA3_MODEM_FAILED" | tr -d ' '; else echo 0; fi; }
hook_sudo() {
  # $1: the sudo call to hook (a pattern), $2: the command run just before it, once
  export STUB_SUDO_HOOK="$1" STUB_SUDO_HOOK_CMD="$2"
  touch "$STUB_SUDO_HOOK_ARMED"
}
stock_finish="#!/bin/bash
. $WPA3_SERVICES_SH finish modem \"\$@\""

reset_case() {
  rm -rf "${work:?}/proc" "${work:?}/run" "${work:?}/usr" "${work:?}/data" "${work:?}/dev" "${work:?}/openpilot" "$STUB_STORE"
  mkdir -p "$work/proc/1" "$WPA3_MODEM_SERVICE_DIR" "$work/usr/comma" "$work/data" "$WPA3_MODEM_AUTH_DIR" "$DIR/wpa3"
  echo runit > "$work/proc/1/comm"
  : > "$STUB_CALLS"; : > "$WPA3_MOUNTINFO"; : > "$STUB_FINISH_LOG"; rm -f "$STUB_PENDING" "$STUB_PENDING_START"
  echo 1000 > "$STUB_NOW"; echo 900 > "$STUB_SV_START"; echo stock > "$STUB_SV_KIND"
  echo 100 > "$STUB_SV_PID"; echo 100 > "$STUB_SV_LAST"; rm -f "$STUB_SUDO_HOOK_ARMED"
  mkdir -p "$work/proc/100"
  printf '/usr/bin/python3\0-u\0%s\0' "$WPA3_MODEM_SYS" > "$work/proc/100/cmdline"
  printf '#!/usr/bin/env python3\nprint("stock modem")\n' > "$WPA3_MODEM_SYS"
  printf '{\n  "state": "CONNECTED"\n}\n' > "$WPA3_MODEM_STATUS"
  printf '#!/usr/bin/env python3\nprint("stock modem")\nAUTH = True\n' > "$DIR/wpa3/modem.py"
  cp "$DIR/wpa3/modem.py" "$STUB_OVERRIDE_SRC"
  cat > "$WPA3_SERVICES_SH" <<'SH'
#!/bin/bash
ACTION=$1 NAME=$2 CODE=$3 SIGNAL=$4
printf 'stock %s %s %s %s\n' "$ACTION" "$NAME" "$CODE" "$SIGNAL" >> "$STUB_FINISH_LOG"
# like services.sh's finish (kill_all, the after_ hook, then its line last), and run_service's exit
[ "$ACTION" != finish ] || echo "exited: code $CODE, signal $SIGNAL"
exit 0
run_service background root networkd /usr/bin/python3 -IB /usr/comma/networkd.py
run_service background root lte sleep infinity
run_service background comma modem /usr/bin/python3 -u /usr/comma/modem.py
SH
  printf '%s\n' "$stock_finish" > "$WPA3_MODEM_SERVICE_DIR/finish"
  chmod +x "$WPA3_MODEM_SERVICE_DIR/finish"
  set_want u
  stock_hash=$(hash "$WPA3_MODEM_SYS")
  override_hash=$(hash "$DIR/wpa3/modem.py")
  line_hash=$(printf '%s' 'run_service background comma modem /usr/bin/python3 -u /usr/comma/modem.py' | sha256sum | cut -d ' ' -f 1)
  export WPA3_INIT=runit WPA3_MODEM_STOCK_SHA256="$stock_hash" WPA3_MODEM_SERVICE_LINE_SHA256="$line_hash"
  export WPA3_MODEM_SHA256="$override_hash"
  unset STUB_CRASH STUB_MARKER STUB_MOUNT_FAIL STUB_UMOUNT_RC STUB_INSTALL_RC STUB_INSTALL_CORRUPT WPA3_BASH STUB_PID_CHANGE \
    STUB_NO_RESTART STUB_SV_DOWN STUB_CMDLINE STUB_STOP_DELAY STUB_STOP_ARGS STUB_SUDO_HOOK STUB_SUDO_HOOK_CMD \
    STUB_START_LAG STUB_FINISH_LATE STUB_STATE_GONE STUB_POINT_COUNT STUB_POINT_LOG STUB_POINT_AT STUB_POINT_DO STUB_POINT_EXIT STUB_INJECT_LOG \
    WPA3_MODEM_STOP_WAIT WPA3_MODEM_WINDOW
  rm -f "$work/output" "$STUB_VIOLATIONS" "$STUB_FINISH_LOG.crash"
}
new_boot() {
  # A reboot: the bind, /run (the state, the copy) and the finish wrapper are gone; /data stays
  if mounted "$WPA3_MODEM_SYS"; then umount -l "$WPA3_MODEM_SYS"; fi
  rm -rf "$WPA3_RUN_DIR" "$WPA3_MODEM_STATE"
  printf '%s\n' "$stock_finish" > "$WPA3_MODEM_SERVICE_DIR/finish"
  set_want u
  echo $(( $(cat "$STUB_SV_LAST") + 1 )) > "$STUB_SV_PID"
  cp "$STUB_SV_PID" "$STUB_SV_LAST"
  mkdir -p "$work/proc/$(cat "$STUB_SV_PID")"
  printf '/usr/bin/python3\0-u\0%s\0' "$WPA3_MODEM_SYS" > "$work/proc/$(cat "$STUB_SV_PID")/cmdline"
  printf '{\n  "state": "CONNECTED"\n}\n' > "$WPA3_MODEM_STATUS"
  : > "$STUB_CALLS"; rm -f "$STUB_PENDING" "$STUB_PENDING_START"; echo stock > "$STUB_SV_KIND"
  rm -f "$work/output"
}
records() { grep -Fxc -- "$2" "$1" 2>/dev/null || true; }
latched() {
  # After a revert, a later launcher run in the same boot leaves stock: no bind, no restart, no new record
  local state failed
  state=$(cat "$WPA3_MODEM_STATE"); failed=$(cat "$WPA3_MODEM_FAILED" 2>/dev/null || true)
  : > "$STUB_CALLS"
  run_override
  state_is "$state"; not_called "mount|"; not_called "sv|restart"; nothing_mounted
  [ "$(cat "$WPA3_MODEM_FAILED" 2>/dev/null || true)" = "$failed" ] || fail "modem recorded again in the same boot"
}
no_change() {
  [ ! -s "$STUB_CALLS" ] || fail "changed the system: $(tr '\n' ' ' < "$STUB_CALLS")"
  [ "$(hash "$WPA3_MODEM_SYS")" = "$stock_hash" ] || fail "modem.py changed"
  [ "$(cat "$WPA3_MODEM_SERVICE_DIR/finish")" = "$stock_finish" ] || fail "finish changed"
  nothing_mounted
}
refused_quietly() {
  # Checked before any change: no bind, no restart, the stock finish
  not_called "mount|"
  not_called "sv|restart"
  [ "$(cat "$WPA3_MODEM_SERVICE_DIR/finish")" = "$stock_finish" ] || fail "finish changed"
  nothing_mounted
}
active_fork() {
  state_is "active $override_hash"
  mounted "$WPA3_MODEM_SYS" || fail "modem.py not bound"
  [ "$(hash "$WPA3_MODEM_SYS")" = "$override_hash" ] || fail "override not over modem.py"
  [ "$(hash "$WPA3_RUN_DIR/modem.py")" = "$override_hash" ] || fail "copy differs"
}
reverted() {
  # $1: the state's reason and the record
  state_is "inactive $1"; nothing_mounted
  [ "$(hash "$WPA3_MODEM_SYS")" = "$stock_hash" ] || fail "stock not back"
  [ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash $1" ] || fail "records: $(cat "$WPA3_MODEM_FAILED")"
}

# --- cross-init and unpinned trees return quietly and change nothing
reset_case
for init in "" systemd; do
  WPA3_INIT=$init
  run_override
  no_change; no_state
done
reset_case
WPA3_MODEM_SHA256=""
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
[ "$(calls "sudo|sv|restart|$WPA3_MODEM_SERVICE_DIR")" = 1 ] || fail "modem restarted $(calls "sudo|sv|restart") times"
called "sudo|install|-d|-o|root|-g|root|-m|0755|$WPA3_RUN_DIR"
called "sudo|install|-o|root|-g|root|-m|0644|$DIR/wpa3/modem.py|$WPA3_RUN_DIR/modem.py"
called "sudo|mount|--bind|$WPA3_RUN_DIR/modem.py|$WPA3_MODEM_SYS"
case "$(sed -n 2p "$WPA3_MODEM_SERVICE_DIR/finish")" in "# WPA3 fork: modem finish wrapper"*) ;; *) fail "wrapper not installed" ;; esac
[ "$(tail -1 "$WPA3_MODEM_SERVICE_DIR/finish")" = ". $WPA3_SERVICES_SH finish modem \"\$@\"" ] || fail "stock line not last"
[ -x "$WPA3_MODEM_SERVICE_DIR/finish" ] || fail "wrapper not executable"
[ ! -e "$WPA3_MODEM_SERVICE_DIR/.finish.wpa3" ] || fail "temporary wrapper left"
bash -n "$WPA3_MODEM_SERVICE_DIR/finish" || fail "wrapper syntax"
grep -Fxq "stock finish modem -1 15" "$STUB_FINISH_LOG" || fail "stock finish did not run at the restart"
[ ! -e "$WPA3_MODEM_FAILED" ] || fail "records written"
# the state is read once, for the window, after the new process is up; nothing is ever killed
[ "$(calls "python|marker|")" = 1 ] || fail "state read $(calls "python|marker|") times"
called "python|marker|$WPA3_MODEM_STATUS|20"
not_called "kill"; not_called "force-"
[ "$(cat "$STUB_SV_PID")" = 101 ] || fail "not the new process"
cp "$WPA3_MODEM_SERVICE_DIR/finish" "$work/wrapper-installed"
echo "PASS: activation binds root's copy, wraps finish and restarts modem once"

# --- a second run in the same boot: no restart, no bind
: > "$STUB_CALLS"
echo $(( $(cat "$STUB_NOW") + 30 )) > "$STUB_NOW"
run_override
active_fork
not_called "sv|restart"; not_called "mount|"; not_called "umount|"
cmp -s "$WPA3_MODEM_SERVICE_DIR/finish" "$work/wrapper-installed" || fail "wrapper replaced"
# no state in the window: it stays as it is, unverified; a state without the marker: it stays too, named so
rm -f "$WPA3_MODEM_STATUS"
: > "$STUB_CALLS"
run_override
state_is "active $override_hash unverified"
mounted "$WPA3_MODEM_SYS" || fail "unbound"
not_called "sv|restart"; not_called "mount|"; not_called "umount|"
printf '{\n  "state": "SEARCHING"\n}\n' > "$WPA3_MODEM_STATUS"
: > "$STUB_CALLS"
run_override
state_is "active $override_hash no-marker"
mounted "$WPA3_MODEM_SYS" || fail "unbound"
not_called "sv|restart"; not_called "mount|"; not_called "umount|"
[ ! -e "$WPA3_MODEM_FAILED" ] || fail "a second run recorded"
# a tree that pins another override: the bound one stays and nothing is recorded
old_override=$override_hash
printf '# newer\n' >> "$DIR/wpa3/modem.py"
override_hash=$(hash "$DIR/wpa3/modem.py")
WPA3_MODEM_SHA256=$override_hash
: > "$STUB_CALLS"
run_override
state_is "active previous-pins $old_override"
not_called "sv|restart"; not_called "mount|"; not_called "umount|"; not_called "install|"
[ "$(hash "$WPA3_MODEM_SYS")" = "$old_override" ] || fail "another override bound"
[ ! -e "$WPA3_MODEM_FAILED" ] || fail "recorded"
echo "PASS: a second run checks what is bound without a restart: unverified, no-marker, previous pins"

# --- off switch, failure limits, files and hashes, service line, finish, copy, compile, bind
reset_case
touch "$WPA3_MODEM_OFF"
run_override
state_is "inactive off"; refused_quietly
for records in "start" "exit:1/0 exit:-1/9 restart-timeout" "no-state no-marker exit:139/0"; do
  reset_case
  for r in $records; do printf '%s %s\n' "$override_hash" "$r" >> "$WPA3_MODEM_FAILED"; done
  run_override
  state_is "inactive retry-limit"; refused_quietly
done
reset_case
printf '%s exit:1/0\n%s no-state\n%s start\n' "$override_hash" "$override_hash" "$(printf %064d 0)" > "$WPA3_MODEM_FAILED"
run_override
active_fork
echo "PASS: off switch and failure limits"
reset_case
rm -f "$DIR/wpa3/modem.py"
run_override
state_is "inactive missing-file"; refused_quietly
reset_case
printf 'changed\n' >> "$WPA3_MODEM_SYS"
run_override
state_is "inactive stock-hash"; refused_quietly
reset_case
printf 'x\n' >> "$DIR/wpa3/modem.py"
run_override
state_is "inactive override-hash"; refused_quietly
reset_case
sed -i.bak 's/-u \/usr/\/usr/' "$WPA3_SERVICES_SH"
run_override
state_is "inactive service-line"; refused_quietly
reset_case
printf 'run_service background comma modem sleep 1\n' >> "$WPA3_SERVICES_SH"
run_override
state_is "inactive service-line"; refused_quietly
reset_case
printf '#!/bin/bash\necho other\n' > "$WPA3_MODEM_SERVICE_DIR/finish"
run_override
state_is "inactive finish-unknown"
not_called "mount|"; not_called "sv|restart"; nothing_mounted
reset_case
export STUB_INSTALL_CORRUPT=1
run_override
state_is "inactive copy"; refused_quietly
reset_case
printf 'def broken(:\n' > "$DIR/wpa3/modem.py"
cp "$DIR/wpa3/modem.py" "$STUB_OVERRIDE_SRC"
override_hash=$(hash "$DIR/wpa3/modem.py")
WPA3_MODEM_SHA256=$override_hash
run_override
state_is "inactive compile"; refused_quietly
reset_case
export STUB_MOUNT_FAIL="$WPA3_MODEM_SYS"
run_override
state_is "inactive bind"; nothing_mounted; not_called "sv|restart"
reset_case
export WPA3_BASH=false
run_override
state_is "inactive finish-install"; refused_quietly
[ ! -e "$WPA3_MODEM_SERVICE_DIR/.finish.wpa3" ] || fail "temporary wrapper left"
echo "PASS: every refusal before the restart leaves stock"

# --- the checks after the restart
# modem up, a new stable PID, modem.py, the override bound, but no state in the window: three strikes, never "start"
reset_case
export STUB_MARKER=never STUB_STATE_GONE=1
run_override
reverted no-state
[ "$(calls "sudo|sv|restart")" = 2 ] || fail "expected two restarts"
latched
for boot in 2 3; do
  new_boot
  run_override
  called "sudo|mount|--bind|$WPA3_RUN_DIR/modem.py|$WPA3_MODEM_SYS"
  state_is "inactive no-state"
  [ "$(records "$WPA3_MODEM_FAILED" "$override_hash no-state")" = "$boot" ] || fail "boot $boot: $(cat "$WPA3_MODEM_FAILED")"
done
new_boot
run_override
state_is "inactive retry-limit"; refused_quietly
# a state without the fork's marker (stock answered): three strikes too
reset_case
export STUB_MARKER=stock
run_override
reverted no-marker
latched
# a silent override when the stock process left its state behind (AGNOS 21's modem.py has no stop()): the stale stock
# state has no marker, so the same three strikes, named no-marker instead of no-state
reset_case
export STUB_MARKER=never
run_override
reverted no-marker
latched
echo "PASS: no marker from the new modem.py: back to stock with a three-strike record, once per boot"
# modem.py itself failed in the window: one strike
reset_case
export STUB_PID_CHANGE=1
run_override
state_is "inactive start"; nothing_mounted
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash start" ] || fail "records: $(cat "$WPA3_MODEM_FAILED")"
[ "$(calls "sudo|sv|restart")" = 2 ] || fail "expected two restarts"
latched
new_boot
unset STUB_PID_CHANGE
run_override
state_is "inactive retry-limit"; refused_quietly
# another script in its process: one strike
reset_case
export STUB_CMDLINE="$work/usr/comma/other.py"
run_override
state_is "inactive start"; nothing_mounted
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash start" ] || fail "STUB_CMDLINE: $(cat "$WPA3_MODEM_FAILED")"
# no new process at all once the old one is gone (R2): three strikes, never "start" (an override that cannot start
# crashes under runsv, and the finish wrapper records that); modem up before the restart or not
for before in up down; do
  reset_case
  [ "$before" = up ] || : > "$STUB_SV_PID"
  export STUB_SV_DOWN=1
  run_override
  reverted restart-timeout
  latched
done
# the override is no longer what is bound over modem.py at the end of the window
reset_case
cat > "$work/stubs/python-unbind" <<'SH'
#!/usr/bin/env bash
case "$*" in *'compile('*) exec "$(dirname "$0")/python" "$@" ;; esac
umount -l "$WPA3_MODEM_SYS"
exec "$(dirname "$0")/python" "$@"
SH
chmod +x "$work/stubs/python-unbind"
WPA3_PYTHON="$work/stubs/python-unbind"
run_override
WPA3_PYTHON="$work/stubs/python"
state_is "inactive start"
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash start" ] || fail "unbound: $(cat "$WPA3_MODEM_FAILED")"
echo "PASS: modem.py gone, restarted, not modem.py or not the override: one strike"
# the old (stock) process takes long to stop: within the stop wait it is waited for, and its clean stop is not recorded
reset_case
export STUB_STOP_DELAY=25
run_override
active_fork
[ "$(cat "$STUB_SV_PID")" = 101 ] || fail "not the new process"
[ ! -e "$WPA3_MODEM_FAILED" ] || fail "slow stop recorded: $(cat "$WPA3_MODEM_FAILED")"
not_called "kill"
# it has not stopped when the stop wait ends (or sv restart did nothing): the restart token is still there, so the
# override never ran (R2): back to stock with no record, inactive restart-timeout, held for the boot; never killed
for stub in STUB_STOP_DELAY STUB_NO_RESTART; do
  reset_case
  export "$stub=45"
  run_override
  state_is "inactive restart-timeout"; nothing_mounted
  [ "$(records_total)" = 0 ] || fail "$stub: recorded: $(cat "$WPA3_MODEM_FAILED")"
  [ -d "$claim_dir" ] || fail "$stub: not held"
  grep -Fq "has not ended, so the override never ran: not recorded" "$work/output" || fail "$stub: no line"
  not_called "python|marker|"; not_called "kill"
  latched
done
# ... and when the token is gone at the stop wait's end while the old process still runs (it could not be written):
# three strikes, as before
reset_case
export STUB_STOP_DELAY=45
# shellcheck disable=SC2016
hook_sudo "mount --bind *" 'rm -f "$WPA3_RUN_DIR/modem.restart-token"'
run_override
reverted restart-timeout
# a clean exit (0,0), as modem.py's TERM handler made it before AGNOS 21, is a requested stop too
reset_case
export STUB_STOP_ARGS="0 0"
run_override
active_fork
[ ! -e "$WPA3_MODEM_FAILED" ] || fail "(0,0) recorded"
# AGNOS 21: TERM ends modem.py at once (-1,15), and the stock finish's kill_all takes up to about 3 s (pppd's KILL from
# 2 s) before runsv starts ./run: the launcher waits for the new process, and its stale state does not pass
reset_case
export STUB_START_LAG=3
run_override
active_fork
[ "$(records_total)" = 0 ] || fail "kill_all delay: recorded: $(cat "$WPA3_MODEM_FAILED")"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "kill_all delay: restarted again"
echo "PASS: a slow stop is waited for, a stop that never comes is three strikes, and nothing is killed"

# --- modem.py dies at its start: the wrapper fires within the check; one record, no extra restart
reset_case
export STUB_CRASH="1 0"
run_override
state_is "inactive service-failure"; nothing_mounted
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash exit:1/0" ] || fail "records: $(cat "$WPA3_MODEM_FAILED")"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "restarted again after the wrapper"
: > "$STUB_CALLS"
unset STUB_CRASH
run_override
not_called "mount|"; not_called "sv|restart"; state_is "inactive service-failure"
echo "PASS: a crash at the start is recorded once by the wrapper, and holds for the boot"

# --- the finish wrapper itself
reset_case
run_override
active_fork
wrapper="$WPA3_MODEM_SERVICE_DIR/finish"
for args in "0 0" "-1 15"; do
  : > "$STUB_FINISH_LOG"
  touch "$WPA3_MODEM_AUTH_DIR/modem_pppd_auth_a1" "$WPA3_MODEM_AUTH_DIR/modem_pppd_auth_b2"
  # shellcheck disable=SC2086
  "$wrapper" $args > "$work/output" 2>&1
  grep -Fxq "stock finish modem $args" "$STUB_FINISH_LOG" || fail "stock finish for $args"
  mounted "$WPA3_MODEM_SYS" || fail "unbound after $args"
  [ "$(auth_files)" = 0 ] || fail "auth files left after $args"
done
[ ! -e "$WPA3_MODEM_FAILED" ] || fail "normal exits recorded"
for args in "1 0" "-1 9"; do
  : > "$STUB_FINISH_LOG"
  touch "$WPA3_MODEM_AUTH_DIR/modem_pppd_auth_c3"
  # shellcheck disable=SC2086
  "$wrapper" $args > "$work/output" 2>&1
  grep -Fxq "stock finish modem $args" "$STUB_FINISH_LOG" || fail "stock finish for $args"
  nothing_mounted
  [ "$(hash "$WPA3_MODEM_SYS")" = "$stock_hash" ] || fail "stock modem.py not back after $args"
  [ "$(auth_files)" = 0 ] || fail "auth files left after $args (KILL or crash)"
  state_is "inactive service-failure"
done
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash exit:1/0" ] || fail "idempotence: $(cat "$WPA3_MODEM_FAILED")"
[ -e "$WPA3_MODEM_AUTH_DIR" ] || fail "auth directory removed"
echo "PASS: finish wrapper: auth files go after every exit; (0,0) (-1,15) keep it, (1,0) puts stock back and records once"
reset_case
run_override
export STUB_UMOUNT_RC=1
chmod a-w "$work/data"
: > "$STUB_FINISH_LOG"
"$WPA3_MODEM_SERVICE_DIR/finish" -1 9 > "$work/output" 2>&1 || fail "wrapper exit status"
chmod u+w "$work/data"
grep -Fxq "stock finish modem -1 9" "$STUB_FINISH_LOG" || fail "a failing fork part blocked the stock finish"
unset STUB_UMOUNT_RC
echo "PASS: a failing fork part never blocks the stock finish"
# D4: the wrapper's own lines come after the stock finish's line, which services.sh prints last, after kill_all (it blocks
# if the log hangs): nothing of the fork part writes to the log before the stock finish has run
reset_case
run_override
active_fork
"$WPA3_MODEM_SERVICE_DIR/finish" 1 0 > "$work/output" 2>&1
[ "$(cat "$work/output")" = "exited: code 1, signal 0
WPA3: modem.py exited with code 1, signal 0: the stock modem.py runs from now on in this boot" ] ||
  fail "not the stock finish's line, then the wrapper's"
"$WPA3_MODEM_SERVICE_DIR/finish" -1 15 > "$work/output" 2>&1
[ "$(cat "$work/output")" = "exited: code -1, signal 15" ] || fail "a clean exit printed a fork line"
echo "PASS: D4: the wrapper prints its lines after the stock finish's, and nothing when it has none"

# --- who counts an exit (W1-W6), the launcher's token (L1-L3) and the second run's stops (C1-C2)
reset_case
run_override
active_fork
wrapper="$WPA3_MODEM_SERVICE_DIR/finish"
finish_row() {
  # $1 $2: the finish arguments. The stock finish runs, and the auth files go, whatever the row
  : > "$STUB_FINISH_LOG"
  touch "$WPA3_MODEM_AUTH_DIR/modem_pppd_auth_r"
  "$wrapper" "$1" "$2" > "$work/output" 2>&1
  grep -Fxq "stock finish modem $1 $2" "$STUB_FINISH_LOG" || fail "stock finish for $1 $2"
  [ "$(auth_files)" = 0 ] || fail "auth files left after $1 $2"
}
kept() {
  # $1: the state it still has. Nothing put back, nothing recorded
  mounted "$WPA3_MODEM_SYS" || fail "unbound"
  state_is "$1"
  [ "$(records_total)" = 0 ] || fail "recorded: $(cat "$WPA3_MODEM_FAILED")"
}
# W1: the token, whatever the exit: consumed, nothing else; the next abnormal exit is the override's again
for args in "1 0" "-1 9" "0 0" "-1 15" "139 11"; do
  printf '100\n' > "$token_file"
  finish_row "${args% *}" "${args#* }"
  [ ! -e "$token_file" ] || fail "token left after $args"
  kept "active $override_hash"
  grep -Fq "before the launcher's restart exited with code ${args% *}, signal ${args#* }: not counted" "$work/output" ||
    fail "no W1 line for $args"
done
# W3: runsv wants it down (sv down, force-stop, runit's stage 3): an abnormal exit is not counted
for args in "-1 9" "1 0" "-1 6"; do
  set_want d
  finish_row "${args% *}" "${args#* }"
  kept "active $override_hash"
  grep -Fq "while runsv wanted it down: not counted" "$work/output" || fail "no W3 line for $args"
done
# W5: want unreadable: not counted only while runit's stage 3 runs (PID 1's child /bin/bash /etc/runit/3)
for want in none short other; do
  set_want "$want"
  stage3 1
  finish_row -1 9
  kept "active $override_hash"
  grep -Fq "during the shutdown: not counted" "$work/output" || fail "no W5 line ($want)"
  rm -rf "$WPA3_PROC_ROOT/4242"
done
set_want none
stage3 77  # not runit's: a /bin/bash /etc/runit/3 someone else started
finish_row -1 9
nothing_mounted; state_is "inactive service-failure"
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash exit:-1/9" ] || fail "W5 without stage 3: $(cat "$WPA3_MODEM_FAILED")"
rm -rf "$WPA3_PROC_ROOT/4242"
for want in short long other; do
  reset_case
  run_override
  set_want "$want"
  finish_row 1 0
  nothing_mounted; state_is "inactive service-failure"
  [ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash exit:1/0" ] || fail "W5 ($want): $(cat "$WPA3_MODEM_FAILED")"
done
# W4 needs want u, so stage 3 does not matter then
reset_case
run_override
stage3 1
finish_row 1 0
nothing_mounted; state_is "inactive service-failure"
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash exit:1/0" ] || fail "W4: $(cat "$WPA3_MODEM_FAILED")"
[ -d "$claim_dir" ] || fail "W4 did not claim"
# W6: not bound (stock modem.py, or put back already): nothing, whatever the want
for want in u none; do
  set_want "$want"
  finish_row 1 0
  [ "$(records_total)" = 1 ] || fail "W6 recorded ($want)"
done
# ... and when what is bound over modem.py is not the override (read through the bind): not even an unmount
reset_case
run_override
printf '# another file\n' > "$WPA3_MODEM_SYS"
finish_row 1 0
mounted "$WPA3_MODEM_SYS" || fail "W6: unbound a file that is not the override"
kept "active $override_hash"
[ ! -d "$claim_dir" ] || fail "W6 claimed"
echo "PASS: W1 token consumed whatever the exit; W3 want down and W5 stage 3 not counted; W4 want up records once; W6"

# F1: three boots that each end in runit's stage 3 (AGNOS 21's /etc/runit/3: sv down, TERM, -1 15, want down), or in an
# operator's force-stop (KILL, -1 9, want down): no record, and boot 4 is active
for ending in down force-stop; do
  reset_case
  for boot in 1 2 3 4; do
    [ "$boot" = 1 ] || new_boot
    run_override
    active_fork
    [ "$boot" = 4 ] && break
    touch "$WPA3_MODEM_AUTH_DIR/modem_pppd_auth_s"
    sv "$ending" "$WPA3_MODEM_SERVICE_DIR" > "$work/output" 2>&1
    if [ "$ending" = force-stop ]; then
      grep -Fq "while runsv wanted it down: not counted" "$work/output" || fail "boot $boot: no W3 line"
      grep -Fxq "stock finish modem -1 9" "$STUB_FINISH_LOG" || fail "boot $boot: stock finish"
    else
      grep -Fxq "stock finish modem -1 15" "$STUB_FINISH_LOG" || fail "boot $boot: stock finish"
    fi
    [ "$(auth_files)" = 0 ] || fail "boot $boot: auth files left after $ending"
    [ "$(records_total)" = 0 ] || fail "boot $boot: shutdown recorded: $(cat "$WPA3_MODEM_FAILED")"
  done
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
  "$WPA3_MODEM_SERVICE_DIR/finish" -1 9 > "$work/output" 2>&1
  [ "$(records "$WPA3_MODEM_FAILED" "$override_hash exit:-1/9")" = "$boot" ] || fail "boot $boot: $(cat "$WPA3_MODEM_FAILED")"
done
echo "PASS: F1: three shutdowns (TERM or KILL, want down) leave boot 4 active; three KILLs with want up refuse it"

# L1: the token names the stock process, is root's, written before the bind, and is gone at the end of the run
reset_case
# shellcheck disable=SC2016  # expanded by the hook's shell
hook_sudo "mount --bind *" 'cat "$WPA3_RUN_DIR/modem.restart-token" > "$STUB_HOOK_OUT"'
run_override
active_fork
[ "$(cat "$STUB_HOOK_OUT")" = 100 ] || fail "token at the bind: $(cat "$STUB_HOOK_OUT" 2>/dev/null)"
called "sudo|tee|$token_file"
[ ! -e "$token_file" ] || fail "token left after the run"
grep -Fq "the modem.py that ran before the launcher's restart exited with code -1, signal 15: not counted" "$work/output" ||
  fail "the restart's stop did not consume the token"
# the stock process exits abnormally at the launcher's own restart: not the override's (B2 counted it)
for args in "1 0" "-1 9" "143 0"; do
  reset_case
  export STUB_STOP_ARGS="$args"
  run_override
  active_fork
  [ "$(records_total)" = 0 ] || fail "stock exit $args at the restart recorded: $(cat "$WPA3_MODEM_FAILED")"
  [ ! -e "$token_file" ] || fail "token left ($args)"
done
# modem not up before the restart: no token, so a crash of the override at its start is the wrapper's, recorded once
reset_case
: > "$STUB_SV_PID"
export STUB_CRASH="1 0"
run_override
not_called "sudo|tee|$token_file"
state_is "inactive service-failure"; nothing_mounted
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash exit:1/0" ] || fail "down at L1: $(cat "$WPA3_MODEM_FAILED")"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "restarted again"
# a failed bind removes the token it wrote
reset_case
export STUB_MOUNT_FAIL="$WPA3_MODEM_SYS"
run_override
state_is "inactive bind"; [ ! -e "$token_file" ] || fail "token left after a failed bind"
# L2: the old process never stops in the stop wait: the token stays until the revert unbinds, then goes; that process
# exiting later, however it ends, is not counted (nothing is bound any more), and the revert recorded nothing (R2)
reset_case
export STUB_STOP_DELAY=45 STUB_STOP_ARGS="1 0"
run_override
state_is "inactive restart-timeout"; nothing_mounted
[ ! -e "$token_file" ] || fail "token left after restart-timeout"
echo $(( $(cat "$STUB_NOW") + 60 )) > "$STUB_NOW"
sv status "$WPA3_MODEM_SERVICE_DIR" > /dev/null
grep -Fxq "stock finish modem 1 0" "$STUB_FINISH_LOG" || fail "the late stop did not happen"
[ "$(records_total)" = 0 ] || fail "late stop recorded: $(cat "$WPA3_MODEM_FAILED")"
# a token left by a launcher run that ended early is cleared by the next run's check: the override's crash counts again
reset_case
run_override
printf '100\n' > "$token_file"
run_override
active_fork
[ ! -e "$token_file" ] || fail "stale token kept by the check"
"$wrapper" 1 0 > "$work/output" 2>&1
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash exit:1/0" ] || fail "after a stale token: $(cat "$WPA3_MODEM_FAILED")"
echo "PASS: L1 token only for an up stock process, before the bind; L2 gone at the end of the run; stale tokens cleared"

# L3: one owner. The launcher reverts and the override exits abnormally just before its unbind: the launcher's record
reset_case
export STUB_MARKER=never
# shellcheck disable=SC2016
hook_sudo "umount -l *" '"$WPA3_MODEM_SERVICE_DIR/finish" 1 0 > "$STUB_HOOK_OUT" 2>&1'
run_override
[ ! -f "$STUB_SUDO_HOOK_ARMED" ] || fail "hook not run"
reverted no-marker  # the stale stock state: see "a silent override" above
grep -Fxq "stock finish modem 1 0" "$STUB_FINISH_LOG" || fail "stock finish in the race"
# the wrapper reverts first, just before the launcher's claim: the wrapper's record, and no second restart
reset_case
export STUB_MARKER=never
# shellcheck disable=SC2016
hook_sudo "mkdir -- *modem.revert" '"$WPA3_MODEM_SERVICE_DIR/finish" 1 0 > "$STUB_HOOK_OUT" 2>&1'
run_override
[ ! -f "$STUB_SUDO_HOOK_ARMED" ] || fail "hook not run"
state_is "inactive service-failure"; nothing_mounted
[ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash exit:1/0" ] || fail "two owners: $(cat "$WPA3_MODEM_FAILED")"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "the launcher restarted after the wrapper's revert"
grep -Fq "the finish wrapper put stock back and recorded it" "$work/output" || fail "no line for the wrapper's revert"
latched
echo "PASS: L3: the launcher's revert and the wrapper's never both record one failure, whichever comes first"

# C1: the second run finds modem down because runsv wants it down (sv down): kept as it is, named so
reset_case
run_override
sv down "$WPA3_MODEM_SERVICE_DIR"
printf '100\n' > "$token_file"  # and a token left by a launcher run that ended early: the check clears it
: > "$STUB_CALLS"
run_override
kept "active $override_hash down"
[ ! -e "$token_file" ] || fail "stale token kept by a check that found modem down"
not_called "sv|restart"; not_called "umount|"
# not latched: once it is up again, the next run checks it as before
sv up "$WPA3_MODEM_SERVICE_DIR"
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
    cmdline) printf '/usr/bin/python3\0-u\0other.py\0' > "$WPA3_PROC_ROOT/$(cat "$STUB_SV_PID")/cmdline" ;;
  esac
  : > "$STUB_CALLS"
  run_override
  reverted check
  [ "$(calls "sudo|sv|restart|$WPA3_MODEM_SERVICE_DIR")" = 1 ] || fail "$how: no plain restart"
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
  [ "$(records "$WPA3_MODEM_FAILED" "$override_hash check")" = "$boot" ] || fail "boot $boot: $(cat "$WPA3_MODEM_FAILED")"
done
new_boot
run_override
state_is "inactive retry-limit"
echo "PASS: C1 down on purpose is kept (active down); C2 is a three-strike check revert"

# --- R2: the end of the stop wait. The review's boundary (finding 2): runsv starts ./run one tick after the old
# process's finish. Wherever the old process ends around the 30 s wait, no one-strike record
for delay in 25 29 30 31; do
  reset_case
  export STUB_START_LAG=1 STUB_STOP_DELAY=$delay
  run_override
  if grep -Fxq "$override_hash start" "$WPA3_MODEM_FAILED" 2>/dev/null; then fail "delay $delay: one strike"; fi
  if [ "$delay" = 31 ]; then
    # still running at the end of the wait (the token is there): the override never ran, no record
    state_is "inactive restart-timeout"; nothing_mounted
    [ "$(records_total)" = 0 ] || fail "delay 31: recorded: $(cat "$WPA3_MODEM_FAILED")"
  else
    active_fork
    [ "$(records_total)" = 0 ] || fail "delay $delay: recorded: $(cat "$WPA3_MODEM_FAILED")"
  fi
done
# the old process ended at the wait's end and its finish ran, but no new process in 5 s more: three strikes, not start
reset_case
export STUB_START_LAG=10 STUB_STOP_DELAY=30
run_override
reverted restart-timeout
latched
# the old process ended at the wait's end, but its finish has not run in 5 s more (the token is still there): the override
# never ran, so no record; its late finish counts nothing either
reset_case
export STUB_START_LAG=10 STUB_FINISH_LATE=1 STUB_STOP_DELAY=30
run_override
state_is "inactive restart-timeout"; nothing_mounted
[ "$(records_total)" = 0 ] || fail "late finish: recorded: $(cat "$WPA3_MODEM_FAILED")"
echo $(( $(cat "$STUB_NOW") + 20 )) > "$STUB_NOW"
sv status "$WPA3_MODEM_SERVICE_DIR" > /dev/null
[ "$(records_total)" = 0 ] || fail "late finish counted: $(cat "$WPA3_MODEM_FAILED")"
[ "$(hash "$WPA3_MODEM_SYS")" = "$stock_hash" ] || fail "stock not back"
latched
echo "PASS: R2 the stop wait's end: 5 s more for runsv's ./run, three strikes without a new process, no record while the old one runs"

# --- R1: the revert claim is the latch of the boot. The review's case for modem: the override exits abnormally while
# the launcher waits in its stability check (the first sleep of that loop), a later launcher run, and another exit
no_violations() {
  [ ! -s "$STUB_VIOLATIONS" ] || fail "$1: $(cat "$STUB_VIOLATIONS")"
}
claimed_stock() {
  # $1: the state. The claim is there, nothing is bound, the state holds, and the one record is $2
  [ -d "$claim_dir" ] || fail "no claim"
  nothing_mounted; state_is "$1"
  [ "$(records_total)" = 1 ] && [ "$(cat "$WPA3_MODEM_FAILED")" = "$override_hash $2" ] ||
    fail "records: $(cat "$WPA3_MODEM_FAILED" 2>/dev/null)"
}
reset_case
export STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log"
: > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
first_verify_sleep=$(
  run_override
  grep -n "^sleep@wpa3_modem_verify:" "$STUB_POINT_LOG" | sed -n 1p | cut -d: -f1
)
[ -n "$first_verify_sleep" ] || fail "no sleep in the stability check"
reset_case
export STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log" STUB_POINT_AT="$first_verify_sleep"
: > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
run_override
unset STUB_POINT_AT
claimed_stock "inactive service-failure" "exit:1/0"
[ "$(calls "sudo|sv|restart")" = 1 ] || fail "restarted again"
: > "$STUB_CALLS"
run_override
claimed_stock "inactive service-failure" "exit:1/0"
not_called "mount|"; not_called "sv|restart"
grep -Fq "went back to stock in this boot (inactive service-failure)" "$work/output" || fail "no latch line"
crash_now 1 0 "the second exit"
claimed_stock "inactive service-failure" "exit:1/0"
run_override
claimed_stock "inactive service-failure" "exit:1/0"
no_violations "the review's case"
echo "PASS: R1 the review's case: no rebind after a wrapper revert, the state stays inactive, one record"

# the wrapper reverts between settle's checks and its write of "active": the write is repaired, the wrapper's state
# stands (hook: just before the state file is written)
reset_case
# shellcheck disable=SC2016
hook_sudo "tee *wpa3_modem_state" '"$WPA3_MODEM_SERVICE_DIR/finish" 1 0 > "$STUB_HOOK_OUT" 2>&1'
run_override
[ ! -f "$STUB_SUDO_HOOK_ARMED" ] || fail "hook not run"
claimed_stock "inactive service-failure" "exit:1/0"
latched
echo "PASS: R1 settle does not leave active over a wrapper revert"

# a later run finds modem down while runsv wants it down, and the override is unmounted from outside before settle
# keeps it (at settle's pause), nothing claimed: no "active ... down"; the check failed after all (check, three strikes)
reset_case
run_override
sv down "$WPA3_MODEM_SERVICE_DIR"
export STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log"
: > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
cp -R "$work/run" "$work/run.before"; cp "$WPA3_MOUNTINFO" "$work/mountinfo.before"
run_override
settle_pause=$(grep -n "^sleep@wpa3_modem_settle:" "$STUB_POINT_LOG" | sed -n 1p | cut -d: -f1)
[ -n "$settle_pause" ] || fail "no settle pause"
rm -rf "${work:?}/run"; mv "$work/run.before" "$work/run"; mv "$work/mountinfo.before" "$WPA3_MOUNTINFO"
export STUB_POINT_AT="$settle_pause"
# shellcheck disable=SC2016
export STUB_POINT_DO='umount -l "$WPA3_MODEM_SYS"'
: > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
run_override
reverted check
echo "PASS: R1 an override unbound before settle keeps it (active down) fails the check, never active"

# a claim with the override still bound (a run stopped between its claim and its unbind, or an unmount that failed):
# the next run unbinds it, records nothing, restarts nothing; an active or missing state becomes inactive
for before in "active" "inactive no-state" "none"; do
  reset_case
  run_override
  active_fork
  mkdir "$claim_dir"
  case "$before" in
    active) ;;
    none) rm -f "$WPA3_MODEM_STATE" ;;
    *) printf '%s\n' "$before" > "$WPA3_MODEM_STATE" ;;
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
  [ "$(hash "$WPA3_MODEM_SYS")" = "$stock_hash" ] || fail "$before: stock not back"
done
# the finish wrapper finds the revert claimed and the override still bound: it unbinds it, and does not record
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
# comes with want up and is logged by what it ended (STUB_INJECT_LOG). Short waits: the stop wait 2 s, the window 3 s
sleep_sites=$(awk '/^ *function wpa3_[a-z_]* \{$/ { name = $2 } /"\$pause" 1/ && name ~ /^wpa3_modem_/ { print name ":" NR }' \
  "$work/functions.sh" | sort -u)
[ "$(printf '%s\n' "$sleep_sites" | wc -l | tr -d ' ')" -ge 3 ] || fail "sleep sites: $sleep_sites"
: > "$work/sites-hit"; : > "$work/injected"
sweep_total=0 extended=0 runs=0
# "": the plain activation (active <sha>)
for scenario in "" "STUB_STOP_DELAY=1" "STUB_MARKER=never" "STUB_NO_RESTART=1" "STUB_STOP_DELAY=2 STUB_START_LAG=1"; do
  reset_case
  export WPA3_MODEM_STOP_WAIT=2 WPA3_MODEM_WINDOW=3 STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log"
  for assignment in $scenario; do export "${assignment?}"; done
  : > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
  run_override
  no_violations "${scenario:-plain}, no exit"
  [ -n "$scenario" ] || active_fork
  runs=$(( runs + 1 ))
  points=$(cat "$STUB_POINT_COUNT")
  sed -n 's/^sleep@//p' "$STUB_POINT_LOG" >> "$work/sites-hit"
  # the 5 s more after the stop wait: the new process shows one tick after the old one's finish, and it is active
  if [ "$scenario" = "STUB_STOP_DELAY=2 STUB_START_LAG=1" ]; then
    active_fork
    extended=1
  fi
  for exit_args in "1 0" "-1 9"; do
    k=1
    while [ "$k" -le "$points" ]; do
      reset_case
      export WPA3_MODEM_STOP_WAIT=2 WPA3_MODEM_WINDOW=3 STUB_POINT_COUNT="$work/points" STUB_POINT_LOG="$work/points.log"
      export STUB_POINT_AT="$k" STUB_POINT_EXIT="$exit_args" STUB_INJECT_LOG="$work/injected"
      for assignment in $scenario; do export "${assignment?}"; done
      : > "$STUB_POINT_COUNT"; : > "$STUB_POINT_LOG"
      where="[${scenario:-plain}] exit $exit_args at point $k/$points"
      run_override
      check_invariant "$where: after run 1"
      if grep -Fxq "$override_hash start" "$WPA3_MODEM_FAILED" 2>/dev/null; then fail "$where: one strike"; fi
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
[ "$extended" = 1 ] || fail "the 5 s more were not swept"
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
printf '#!/bin/bash\n# WPA3 fork: modem finish wrapper, older\n( true ) || true\n%s\n' ". $WPA3_SERVICES_SH finish modem \"\$@\"" > "$WPA3_MODEM_SERVICE_DIR/finish"
run_override
active_fork
grep -Fq "wpa3_modem_finish" "$WPA3_MODEM_SERVICE_DIR/finish" || fail "older wrapper kept"
echo "PASS: wpa3_modem_override (runit)"
