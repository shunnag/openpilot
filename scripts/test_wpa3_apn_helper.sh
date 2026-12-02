#!/usr/bin/env bash
# Run the shipped wpa3_apn_helper launcher function with sudo/systemctl/sha256sum/install stubs, never as root.
set -euo pipefail
if [ "$#" = 0 ]; then
  scratch=$(mktemp -d)
  trap 'rm -rf "$scratch"' EXIT
  sed -n '/^+function wpa3_apn_helper {$/,/^+}$/p' "$(dirname "$0")/../patches/launcher-apn-helper-agnos20.patch" | sed 's/^+//' > "$scratch/launcher.sh"
  set -- "$scratch/launcher.sh" "$scratch"
fi
work="$2/apn-helper-tests"
rm -rf "$work"
mkdir -p "$work/stubs" "$work/run/units" "$work/data" "$work/openpilot/wpa3"
sed -n '/^function wpa3_apn_helper {$/,/^}$/p' "$1" > "$work/function.sh"
# shellcheck source=/dev/null
source "$work/function.sh"
declare -F wpa3_apn_helper >/dev/null
export PATH="$work/stubs:$PATH"
export STUB_CALLS="$work/calls"
export DIR="$work/openpilot"
export WPA3_APN_HELPER_STOCK="$work/stock-modem.py" WPA3_APN_HELPER_DISABLED="$work/data/wpa3_apn_helper_disabled"
export WPA3_APN_HELPER_STATE="$work/run/state" WPA3_APN_HELPER_UNIT_DIR="$work/run/units"
export WPA3_APN_HELPER_STORE_DIR="$work/data/apn_auth" WPA3_APN_HELPER_DATA_DIR="$work/data/wpa3_apn_helper"
helper="$DIR/wpa3/apn_auth.py"
SENTINEL_USER='a@b_$.c'
SENTINEL_PASSWORD='Zq7-dummy-3f9'
for path in "$helper" "$WPA3_APN_HELPER_STORE_DIR/settings.json"; do
  [[ "$path" =~ ^/[A-Za-z0-9._/-]+$ ]] || { echo "SKIP: work path $work is not unit-safe" >&2; exit 2; }
done
cat > "$work/stubs/sudo" <<'STUB'
#!/usr/bin/env bash
printf 'sudo' >> "$STUB_CALLS"; printf '|%s' "$@" >> "$STUB_CALLS"; printf '\n' >> "$STUB_CALLS"
if [ "$1" = tee ] && [ "${STUB_TEE_RC:-0}" != 0 ] && [[ "$2" == *.service || "$2" == *.path ]]; then cat > /dev/null; exit "$STUB_TEE_RC"; fi
exec "$@"
STUB
cat > "$work/stubs/systemctl" <<'STUB'
#!/usr/bin/env bash
printf 'systemctl' >> "$STUB_CALLS"; printf '|%s' "$@" >> "$STUB_CALLS"; printf '\n' >> "$STUB_CALLS"
case "$*" in
  daemon-reload) exit "${STUB_RELOAD_RC:-0}" ;;
  'restart --no-block wpa3-apn-auth.path') exit "${STUB_RESTART_RC:-0}" ;;
  'start --no-block wpa3-apn-auth.service') exit "${STUB_START_RC:-0}" ;;
  *) echo "unexpected systemctl arguments: $*" >&2; exit 99 ;;
esac
STUB
cat > "$work/stubs/sha256sum" <<'STUB'
#!/usr/bin/env bash
[ "${STUB_SHA_RC:-0}" = 0 ] || exit "$STUB_SHA_RC"
shasum -a 256 | sed 's/ .*/  -/'
STUB
cat > "$work/stubs/install" <<'STUB'
#!/usr/bin/env bash
set -eu
printf 'install' >> "$STUB_CALLS"; printf '|%s' "$@" >> "$STUB_CALLS"; printf '\n' >> "$STUB_CALLS"
[ "$*" = "-d -o comma -g comma -m 0700 $8" ] || { echo "unexpected install arguments: $*" >&2; exit 99; }
mkdir -p "$8"
chmod 0700 "$8"
STUB
chmod +x "$work"/stubs/*
fail() { echo "FAIL: $*" >&2; exit 1; }
hash() { shasum -a 256 < "$1" | cut -d ' ' -f 1; }
called() { grep -Fxq -- "$*" "$STUB_CALLS" || fail "missing call: $*"; }
not_called() { if grep -Fq -- "$*" "$STUB_CALLS"; then fail "unexpected call: $*"; fi; }
state_is() { [ "$(cat "$WPA3_APN_HELPER_STATE")" = "$*" ] || fail "state: expected $*, got $(cat "$WPA3_APN_HELPER_STATE")"; }
stock_text() {
  printf '%s\n' 'AT_PORT = "/dev/modem_at0"' 'DOORBELL_PORT = "/dev/modem_at1"' 'STATE_PATH = "/dev/shm/modem"' \
    'AT_LOCK = "/dev/shm/modem.lock"  # shared with LPA' 'DIAL_CID = 1' 'fcntl.LOCK_EX | fcntl.LOCK_NB' \
    '      self._silent_since = None  # someone else is talking to it' 'WEBBING_ICCID_PREFIX = "8985235"' \
    'State = {"INITIALIZING": 0, "CONNECTED": 1}' 'S = {"modem_version": ""}'
}
reset_case() {
  rm -rf "$work/run" "$work/data" "$work/output"
  mkdir -p "$work/run/units" "$work/data"
  : > "$STUB_CALLS"
  stock_text > "$WPA3_APN_HELPER_STOCK"
  printf '# helper\n' > "$helper"
  export WPA3_APN_HELPER_SHA256="$(hash "$helper")" WPA3_APN_HELPER_STOCK_SHA256="$(hash "$WPA3_APN_HELPER_STOCK")"
  unset WPA3_APN_HELPER_BIN WPA3_APN_HELPER_PYTHON
  export STUB_TEE_RC=0 STUB_RELOAD_RC=0 STUB_RESTART_RC=0 STUB_START_RC=0 STUB_SHA_RC=0
}
run_helper() { wpa3_apn_helper > "$work/output" 2>&1; }
no_units() {
  [ ! -e "$WPA3_APN_HELPER_UNIT_DIR/wpa3-apn-auth.service" ] || fail 'service unit written'
  [ ! -e "$WPA3_APN_HELPER_UNIT_DIR/wpa3-apn-auth.path" ] || fail 'path unit written'
  not_called 'systemctl|'
}
mode_of() { stat -f %Lp "$1" 2>/dev/null || stat -c %a "$1"; }

# Active: both runtime units, one reload, the .path restarted and the service started, both directories 0700.
reset_case
run_helper
sha9="${WPA3_APN_HELPER_SHA256:0:9}"
state_is active "$sha9" stock-reviewed
grep -Fxq "WPA3: apn helper active $sha9 stock-reviewed" "$work/output" || fail 'launch log line'
service="$WPA3_APN_HELPER_UNIT_DIR/wpa3-apn-auth.service"
path_unit="$WPA3_APN_HELPER_UNIT_DIR/wpa3-apn-auth.path"
expected_service=$(printf '%s\n' '[Unit]' 'Description=WPA3 fork: APN auth helper (CID 1 profile)' \
  "ConditionPathExists=$WPA3_APN_HELPER_STORE_DIR/settings.json" '' '[Service]' 'Type=oneshot' 'User=comma' 'NoNewPrivileges=yes' \
  "ExecStart=/usr/bin/python3 -I -u $helper" 'TimeoutStartSec=600' 'RestartForceExitStatus=75' 'RestartSec=10')
[ "$(cat "$service")" = "$expected_service" ] || fail "service unit: $(cat "$service")"
expected_path=$(printf '%s\n' '[Unit]' 'Description=WPA3 fork: run the APN auth helper when its settings change' '' \
  '[Path]' "PathChanged=$WPA3_APN_HELPER_STORE_DIR/settings.json" 'Unit=wpa3-apn-auth.service')
[ "$(cat "$path_unit")" = "$expected_path" ] || fail "path unit: $(cat "$path_unit")"
if grep -Eq '^\[Install\]|^Restart=|^Environment=' "$service" "$path_unit"; then fail 'units must be runtime only, without restarts or environment'; fi
called 'systemctl|daemon-reload'
called 'systemctl|restart|--no-block|wpa3-apn-auth.path'
called 'systemctl|start|--no-block|wpa3-apn-auth.service'
called "install|-d|-o|comma|-g|comma|-m|0700|$WPA3_APN_HELPER_STORE_DIR"
called "install|-d|-o|comma|-g|comma|-m|0700|$WPA3_APN_HELPER_DATA_DIR"
[ "$(mode_of "$WPA3_APN_HELPER_STORE_DIR")" = 700 ] || fail 'store directory mode'
[ "$(mode_of "$WPA3_APN_HELPER_DATA_DIR")" = 700 ] || fail 'data directory mode'
not_called 'modem.service'
printf 'PASS: active, units written and started\n'

# A second launcher run in the same boot finds identical units: nothing is rewritten or restarted.
: > "$STUB_CALLS"
run_helper
state_is active "$sha9" stock-reviewed
not_called 'systemctl|'
not_called 'install|'
not_called "tee|$service"
not_called "tee|$path_unit"
printf 'PASS: idempotent second run\n'

# A stock modem.py that differs from the reviewed one but keeps the contract still runs the helper.
reset_case
printf '# a later stock\n' >> "$WPA3_APN_HELPER_STOCK"
run_helper
state_is active "$sha9" stock-unreviewed
printf 'PASS: stock-unreviewed\n'

# Credentials never reach a unit, the state, the launch log or a sudo command line.
reset_case
mkdir -p "$WPA3_APN_HELPER_STORE_DIR"
printf '{"auth": "chap", "user": "%s", "password": "%s"}\n' "$SENTINEL_USER" "$SENTINEL_PASSWORD" > "$WPA3_APN_HELPER_STORE_DIR/settings.json"
run_helper
state_is active "$sha9" stock-reviewed
not_called "install|-d|-o|comma|-g|comma|-m|0700|$WPA3_APN_HELPER_STORE_DIR"
for file in "$service" "$path_unit" "$WPA3_APN_HELPER_STATE" "$work/output" "$STUB_CALLS"; do
  if grep -Fq -e "$SENTINEL_USER" -e "$SENTINEL_PASSWORD" "$file"; then fail "secret in $file"; fi
done
printf 'PASS: no secret in units, state, log or sudo argv\n'

for guard in unpinned disabled missing-file unit-path hash-error helper-hash stock-manages-auth stock-changed; do
  for variant in 1 2; do
    reset_case
    case "$guard/$variant" in
      unpinned/1) export WPA3_APN_HELPER_SHA256="" ;;
      unpinned/2) export WPA3_APN_HELPER_STOCK_SHA256="" ;;
      disabled/*) : > "$WPA3_APN_HELPER_DISABLED" ;;
      missing-file/1) rm "$helper" ;;
      missing-file/2) rm "$WPA3_APN_HELPER_STOCK" ;;
      unit-path/1) mkdir -p "$work/with space"; cp "$helper" "$work/with space/apn_auth.py"; export WPA3_APN_HELPER_BIN="$work/with space/apn_auth.py" ;;
      unit-path/2) export WPA3_APN_HELPER_PYTHON='/usr/bin/python3 -c x' ;;
      hash-error/*) export STUB_SHA_RC=1 ;;
      helper-hash/*) printf 'drift\n' >> "$helper" ;;
      stock-manages-auth/1) printf '%s\n' '    self._at(f"AT+CGAUTH={DIAL_CID},0")' >> "$WPA3_APN_HELPER_STOCK" ;;
      stock-manages-auth/2) printf '%s\n' '# QICSGP' >> "$WPA3_APN_HELPER_STOCK" ;;
      stock-changed/1) stock_text | sed 's/^DIAL_CID = 1$/DIAL_CID = 2/' > "$WPA3_APN_HELPER_STOCK" ;;
      stock-changed/2) stock_text | sed 's/modem.lock/modem2.lock/' > "$WPA3_APN_HELPER_STOCK" ;;
    esac
    run_helper
    state_is inactive "$guard"
    no_units
    not_called 'install|'
  done
done
# Every literal of compose.py's APN_HELPER_STOCK_LITERALS is part of the device-side contract too.
for literal in 'WEBBING_ICCID_PREFIX = "8985235"' '"INITIALIZING"' '"CONNECTED"' '"modem_version"'; do
  reset_case
  stock_text | grep -vF -- "$literal" > "$WPA3_APN_HELPER_STOCK"
  run_helper
  state_is inactive stock-changed
  no_units
done
printf 'PASS: every inactive state, no unit and no directory\n'

reset_case
export STUB_TEE_RC=1
run_helper
state_is inactive unit-write
[ ! -e "$service" ] && [ ! -e "$path_unit" ] || fail 'a failed unit write left a unit behind'
not_called 'systemctl|start'

reset_case
export STUB_RESTART_RC=1
run_helper
state_is inactive start
not_called 'modem.service'
printf 'PASS: unit-write and start failures\n'
printf 'PASS: wpa3_apn_helper launcher\n'
