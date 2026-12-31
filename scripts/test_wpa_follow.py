"""Offline acceptance and adversarial tests for Part 3 and the Mac mini boundary."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import lzma
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zlib

import system_probe as probe
import wpa_abi
import wpa_classify as classify
import wpa_follow as follow
import wpa_patch
import wpa_request as request

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'scripts/fixtures/wpa_request'
NOW = datetime(2026, 10, 2, tzinfo=timezone.utc)


def sparse(chunks, blocks, checksum=0):
  header = struct.pack('<I4H4I', 0xed26ff3a, 1, 0, 28, 12, 4, blocks, len(chunks), checksum)
  return header + b''.join(struct.pack('<2H2I', kind, 0, count, 12 + len(data)) + data for kind, count, data in chunks)


class SparseTests(unittest.TestCase):
  def test_all_four_chunks_and_holes(self):
    raw = b'raw!' + b'fill' * 2 + b'\0' * 8
    crc = zlib.crc32(raw)
    data = sparse([(0xcac1, 1, b'raw!'), (0xcac2, 2, b'fill'), (0xcac3, 2, b''),
                   (0xcac4, 0, struct.pack('<I', crc))], 5, crc)
    with tempfile.TemporaryFile() as output:
      a, b = probe.expand(io.BytesIO(data), output)
      output.seek(0)
      self.assertEqual(output.read(), raw)
    self.assertEqual(a, hashlib.sha256(data).hexdigest())
    self.assertEqual(b, hashlib.sha256(raw).hexdigest())

  def test_bad_crc_and_header_crc(self):
    for data in (sparse([(0xcac1, 1, b'abcd'), (0xcac4, 0, b'\0' * 4)], 1),
                 sparse([(0xcac3, 1, b'')], 1, 1)):
      with self.assertRaisesRegex(ValueError, 'CRC'):
        probe.expand(io.BytesIO(data), io.BytesIO())

  def test_lengths_and_types_rejected(self):
    for data in (sparse([(0xcac1, 2, b'abcd')], 2), sparse([(0xcac3, 2, b'')], 1),
                 sparse([(0xcac3, 1, b'')], 2), sparse([(0xcac4, 1, b'\0' * 4)], 1),
                 sparse([(0xffff, 1, b'')], 1), sparse([(0xcac2, 1, b'abc')], 1),
                 sparse([(0xcac1, 1, b'abcd')], 1) + b'x', b'bad'):
      with self.subTest(data=data), self.assertRaises(ValueError):
        probe.expand(io.BytesIO(data), io.BytesIO())

  def test_hash_mismatch_discards_before_debugfs(self):
    data = sparse([(0xcac1, 1, b'abcd')], 1)
    for sparse_hash, raw_hash in [('0' * 64, hashlib.sha256(b'abcd').hexdigest()),
                                  (hashlib.sha256(data).hexdigest(), '0' * 64)]:
      with tempfile.TemporaryDirectory() as tmp, patch.object(probe, 'inspect') as inspect:
        keep = Path(tmp) / 'verified'
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
          probe.probe(io.BytesIO(data), sparse_hash, raw_hash, keep=keep)
        self.assertFalse(keep.exists())
        self.assertEqual(list(Path(tmp).iterdir()), [])
        inspect.assert_not_called()

  def test_extended_headers_and_truncation(self):
    data = sparse([(0xcac1, 1, b'abcd')], 1)
    for size in range(len(data)):
      with self.assertRaises(ValueError):
        probe.expand(io.BytesIO(data[:size]), io.BytesIO())
    data = struct.pack('<I4H4I', 0xed26ff3a, 1, 0, 32, 16, 4, 1, 1, 0) + b'1234'
    data += struct.pack('<2H2I', 0xcac1, 0, 1, 20) + b'1234abcd'
    self.assertEqual(probe.expand(io.BytesIO(data), io.BytesIO())[1], hashlib.sha256(b'abcd').hexdigest())

  def test_xz_streaming(self):
    data = sparse([(0xcac1, 1, b'abcd')], 1)
    with lzma.LZMAFile(io.BytesIO(lzma.compress(data))) as stream:
      self.assertEqual(probe.expand(stream, io.BytesIO())[0], hashlib.sha256(data).hexdigest())


FAKE_DEBUGFS = '''#!/usr/bin/env python3
import os, shutil, sys
root, (verb, _, rest) = os.environ["FAKE_EXT4"], sys.argv[2].partition(" ")
if verb == "stat" and os.path.islink(root + rest):
  print("Inode: 13   Type: symlink    Mode:  0777\\nUser:     0   Group:     0   Size: 3")
elif verb == "stat" and os.path.isfile(root + rest):
  print(f"Inode: 12   Type: regular    Mode:  0644\\nUser:     0   Group:     0   Size: {os.path.getsize(root + rest)}")
elif verb == "dump":
  source, target = rest.split(" ", 1)
  shutil.copyfile(root + source, target.strip('"'))
else:
  print(f"{rest}: File not found by ext2_lookup", file=sys.stderr)
'''


# A services.sh with the shape of AGNOS 21's (agnos-builder f46029dac): dispatch line, frame functions, hooks, one
# run_service line per service and the generator block at the end.
SERVICES_SH = '''#!/bin/bash
ACTION=$1 NAME=$2 CODE=$3 SIGNAL=$4
NAMES=()

function run_service {
  NAMES+=("$3")
  [ "$3" = "$NAME" ] || return
  "$ACTION" "$@"
  exit
}

function run {
  local tier=$1 user=$2
  shift 3
  [ "$tier" = app ] || enter_background
  hook before
  exec "$@"
}

function finish {
  kill_all "/sys/fs/cgroup/$1/$3"
  hook after
}

function log { enter_background; exec logger -t "$NAME"; }

function hook {
  ! declare -F "$1_$NAME" > /dev/null || "$1_$NAME"
}

function enter_background { ionice -c idle -p $$; }

function kill_all {
  kill -TERM $(< "$1/cgroup.procs")
}

function before_ssh { true; }

run_service background root ssh /usr/sbin/sshd -D
run_service background root networkd /usr/bin/python3 -IB /usr/comma/networkd.py
run_service background comma modem /usr/bin/python3 -u /usr/comma/modem.py

mkdir -p /run/service
exec runsvdir -P /run/service < /dev/null
'''
SERVICE_LINES = {'networkd': 'run_service background root networkd /usr/bin/python3 -IB /usr/comma/networkd.py',
                 'modem': 'run_service background comma modem /usr/bin/python3 -u /usr/comma/modem.py'}
DPKG = b'Package: wpasupplicant\nVersion: 2:2.10-21ubuntu0.4\n\n'


# userspace/root/usr/comma/services.sh of agnos-builder f46029dac, verbatim: the file in the AGNOS 21 image (system
# 61269e0a...). scripts/fixtures/agnos21-system-probe-v3.json records its frame and service lines.
REAL_SERVICES_SH = ROOT / 'scripts/fixtures/agnos-builder-f46029dac/services.sh'


class ServicesFrameTests(unittest.TestCase):
  def test_service_lines(self):
    self.assertEqual(probe.service_lines(SERVICES_SH), SERVICE_LINES)
    for text, expected in (
      (SERVICES_SH.replace(SERVICE_LINES['networkd'], SERVICE_LINES['networkd'] + '\n' + SERVICE_LINES['networkd']),
       {**SERVICE_LINES, 'networkd': None}),
      (SERVICES_SH.replace(SERVICE_LINES['modem'] + '\n', ''), {**SERVICE_LINES, 'modem': None}),
      (SERVICES_SH.replace('root networkd ', 'root networkd2 '), {**SERVICE_LINES, 'networkd': None}),
      # A continued service line is not one line: the pin could not record it.
      (SERVICES_SH.replace(SERVICE_LINES['networkd'], SERVICE_LINES['networkd'] + ' \\\n  -v'), {**SERVICE_LINES, 'networkd': None}),
      ('', {'networkd': None, 'modem': None}),
    ):
      with self.subTest(expected=expected):
        self.assertEqual(probe.service_lines(text), expected)

  def test_frame_covers_the_service_path_only(self):
    frame = probe.service_frame(SERVICES_SH)
    self.assertRegex(frame, '^[0-9a-f]{64}$')
    # Other services, their hooks and the service lines themselves are outside the frame.
    for old, new in (('function before_ssh { true; }', 'function before_ssh { false; }'),
                     ('/usr/sbin/sshd -D', '/usr/sbin/sshd -D -e'),
                     (SERVICE_LINES['networkd'], SERVICE_LINES['networkd'] + ' -v')):
      with self.subTest(unchanged=new):
        self.assertEqual(probe.service_frame(SERVICES_SH.replace(old, new)), frame)
    for old, new in (('  hook before\n', '  hook before\n  ulimit -n 64\n'),
                     ('kill -TERM', 'kill -KILL'),
                     ('exec logger -t', 'exec logger -s -t'),
                     ('ionice -c idle', 'ionice -c best-effort'),
                     ('"$ACTION" "$@"', '"$ACTION" "$@" || true'),
                     ('function before_ssh { true; }', 'function before_ssh { true; }\nfunction before_networkd { true; }'),
                     ('exec runsvdir -P', 'exec runsvdir -P -x')):
      with self.subTest(changed=new):
        self.assertNotEqual(probe.service_frame(SERVICES_SH.replace(old, new)), frame)
    for old, new in (('function kill_all {', 'function kill_everything {'),
                     ('function kill_all {', 'kill_all() {'),
                     ('function hook {', 'function hook {\n}\nfunction hook {'),
                     ('ACTION=$1 NAME=$2 CODE=$3 SIGNAL=$4', 'ACTION=$1 NAME=$2'),
                     ('mkdir -p /run/service', 'mkdir -p /run/sv')):
      with self.subTest(unclear=new):
        self.assertIsNone(probe.service_frame(SERVICES_SH.replace(old, new)))


  def test_frame_covers_the_top_level_statements(self):
    frame = probe.service_frame(SERVICES_SH)
    networkd, modem = SERVICE_LINES['networkd'], SERVICE_LINES['modem']
    # Blank and comment lines and other services' lines stay outside.
    for old, new in (('NAMES=()\n', 'NAMES=()\n\n# a comment\n   # another\n'),
                     ('run_service background root ssh', 'run_service foreground root ssh')):
      with self.subTest(unchanged=new):
        self.assertEqual(probe.service_frame(SERVICES_SH.replace(old, new)), frame)
    # Any other statement outside a function, and where it sits against the networkd and modem lines, is inside.
    before, after = (SERVICES_SH.replace(networkd, 'export X=1\n' + networkd),
                     SERVICES_SH.replace(networkd, networkd + '\nexport X=1'))
    frames = {frame, probe.service_frame(before), probe.service_frame(after),
              probe.service_frame(SERVICES_SH.replace(networkd, modem + '\n' + networkd).replace(networkd + '\n' + modem, networkd)),
              probe.service_frame(SERVICES_SH.replace('NAMES=()', 'NAMES=(x)')),
              probe.service_frame(SERVICES_SH.replace('NAMES=()\n', 'NAMES=()\nulimit -n 64\n')),
              probe.service_frame(SERVICES_SH.replace('NAMES=()\n', 'NAMES=()\nif true; then run_service background root x /bin/true; fi\n'))}
    self.assertEqual(len(frames), 7)
    self.assertNotIn(None, frames)
    # Lines that could hide a statement make the frame unclear.
    for old, new in (('NAMES=()', 'NAMES=( \\\n)'),
                     ('NAMES=()', 'NAMES="(\n)"'),
                     ('function before_ssh { true; }', 'before_ssh() { true; }'),
                     (networkd, '  ' + networkd),
                     (networkd, networkd + ' \\\n  -v'),
                     ('NAMES=()\n', 'NAMES=()\nif true; then\n  run_service background root x /bin/true\nfi\n')):
      with self.subTest(unclear=new):
        self.assertIsNone(probe.service_frame(SERVICES_SH.replace(old, new)))


  def test_frame_shapes_that_stay_accepted(self):
    frame = probe.service_frame(SERVICES_SH)
    ssh = 'run_service background root ssh /usr/sbin/sshd -D'
    # Other services' lines as AGNOS 21 writes them (services.sh 157, 159, 160 and 170 of f46029dac), one-line
    # definitions and a multi-line hook of another service with indented `|&` and a group ended by a redirection.
    for new in ('run_service app comma magic $PYTHON /usr/comma/magic.py',
                'run_service app comma comma bash -c "tmux new-session -s comma -d /usr/comma/comma.sh && exec sleep infinity"',
                "run_service app root console setsid agetty -o '-p -- \\u' --keep-baud 115200,57600,38400,9600 ttyMSM0 linux",
                'run_service background root avahi-daemon /usr/comma/avahi.sh',
                'function after_ssh { timeout -k 1 1 sudo -u comma tmux kill-session -t comma 2> /dev/null; }\n' + ssh,
                'function before_oneshots {\n  sleep 2\n\n  # a comment\n# another\n'
                '  setpriv --reuid=comma /usr/comma/debug.py |& logger -t agnos-debug &\n'
                '  for i in {0..30}; do\n    [ -n "${x}" ] || break\n  done 2> /dev/null\n}\n' + ssh):
      with self.subTest(accepted=new):
        self.assertEqual(probe.service_frame(SERVICES_SH.replace(ssh, new)), frame)

  def test_frame_is_unclear_where_bash_could_run_a_hidden_statement(self):
    ssh = 'run_service background root ssh /usr/sbin/sshd -D'
    hook = 'function before_ssh { true; }'
    for old, new in (
      # a block that bash closes before the line we would take as its end, then a top-level statement
      (hook, 'function before_x {\n  true\n} 2> /dev/null\ntouch /tmp/evil\n' + hook),
      (hook, 'function before_x {\n  true\ntrue; }\ntouch /tmp/evil\n' + hook),
      (hook, 'function before_x {\n  true; }\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      (hook, 'function before_x {\n  true; }  # closed here\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      (hook, 'function before_x {\n  true\n  }\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      (hook, 'function before_x {\ntouch /tmp/evil\n  true\n}\n' + hook),
      (hook, 'function before_x {\n  if true; then true; fi }\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      (hook, 'function before_x {\n  for i in 1; do true; done }\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      (hook, 'function before_x {\n  case x in x) true ;; esac }\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      (hook, 'function before_x {\n  ( true ) }\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      (hook, 'function before_x {\n  (true)}\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      (hook, 'function before_x {\n  { true; } }\n  touch /tmp/evil\n  function y {\n  true\n}\n' + hook),
      # a one-line definition closed before its end
      (hook, 'function before_ssh { true; }; touch /tmp/evil; function before_y { true; }'),
      (hook, 'function before_ssh { if true; then true; fi }; touch /tmp/evil; function before_y { true; }'),
      (hook, 'function before_ssh { for i in 1; do true; done }; touch /tmp/evil; function before_y { true; }'),
      (hook, 'function before_ssh { case x in x) true ;; esac }; touch /tmp/evil; function before_y { true; }'),
      (hook, 'function before_ssh { (true)}; touch /tmp/evil; function before_y { true; }'),
      (hook, 'function before_ssh { true }'),
      # another service's line with a second command, a redirection, a command substitution or a hidden name
      (ssh, ssh + '; touch /tmp/evil'),
      (ssh, ssh + ' && touch /tmp/evil'),
      (ssh, ssh + ' 2>&1'),
      (ssh, ssh + ' $(touch /tmp/evil)'),
      (ssh, ssh + ' "$(touch /tmp/evil)"'),
      (ssh, ssh + ' "`touch /tmp/evil`"'),
      (ssh, ssh + ' a#b; touch /tmp/evil'),
      (ssh, 'run_service background root "networkd" /bin/evil\n' + ssh),
      (ssh, "run_service background root 'ssh' /usr/sbin/sshd -D"),
      (ssh, 'run_service background root ss\\h /usr/sbin/sshd -D'),
      (ssh, 'run_service background root ssh /usr/sbin/sshd ";"'),
    ):
      with self.subTest(unclear=new):
        self.assertIsNone(probe.service_frame(SERVICES_SH.replace(old, new)))

  def test_the_real_agnos21_services_sh(self):
    data = REAL_SERVICES_SH.read_bytes()
    self.assertEqual(hashlib.sha256(data).hexdigest(), '99e104b38b35a4828fc1bfade3d50236af176973e34447181f8184c8045d4313')
    text = data.decode()
    record = json.loads((ROOT / 'scripts/fixtures/agnos21-system-probe-v3.json').read_text())
    frame = probe.service_frame(text)
    self.assertEqual(frame, '31eae8a66ed4b141516730fc8d1afdb85429c61a0f013914084a15fa42a3b516')
    self.assertEqual(frame, record['service_frame_sha256'])
    self.assertEqual(probe.service_lines(text), record['service_lines'])
    self.assertEqual({name: hashlib.sha256(line.encode()).hexdigest() for name, line in probe.service_lines(text).items()},
                     {'networkd': '59876d83c1cdd2e599b32f6ff131abf83263a72865f533afaa0d2cd7b35c9fdf',
                      'modem': '5ae81058164c5b04920d4b2e49f27583d3bdb41256fecb50e58de18e0b68b700'})
    # The review's mutations, and the other shapes that could hide a top-level statement: each makes the frame unclear.
    wifi = 'run_service background root wifi /usr/comma/wifi.sh\n'
    timesync = 'function after_timesync'
    for old, new in (
      (timesync, 'function before_x {\n  true\n} 2> /dev/null\ntouch /tmp/evil\n' + timesync),
      (timesync, 'function before_x {\n  true\n  true; }\ntouch /tmp/evil\n' + timesync),
      (wifi, wifi[:-1] + '; touch /tmp/evil\n'),
      (wifi, wifi[:-1] + ' $(touch /tmp/evil)\n'),
      (wifi, wifi + 'run_service background root "networkd" /bin/evil\n'),
      (wifi, wifi[:-1] + ' "`touch /tmp/evil`"\n'),
      ('  mkdir -p /data/etc/ssh /run/sshd\n', 'touch /tmp/evil\n  mkdir -p /data/etc/ssh /run/sshd\n'),
      ('hupcl; }\n', 'hupcl; }; touch /tmp/evil; function z { true; }\n'),
      ('  done 2> /dev/null\n}\n', '  done }\n  touch /tmp/evil\n  function z {\n  true\n}\n'),
    ):
      with self.subTest(unclear=new):
        self.assertEqual(text.count(old), 1)
        self.assertIsNone(probe.service_frame(text.replace(old, new)))

  def test_the_residual_shapes_of_the_b1_review_are_unclear(self):
    # Phase B2: shapes the B1 frame still accepted, on the real file. Each must make the frame unclear (None).
    text = REAL_SERVICES_SH.read_text()
    wifi = 'run_service background root wifi /usr/comma/wifi.sh\n'
    networkd = 'run_service background root networkd /usr/bin/python3 -IB /usr/comma/networkd.py\n'
    timesync = 'function after_timesync'
    evil = '  touch /tmp/evil\n'
    for old, new in (
      # the first three run_service arguments are not literal words
      (wifi, 'run_service $TIER root wifi /usr/comma/wifi.sh\n'),
      (wifi, 'run_service background $USER wifi /usr/comma/wifi.sh\n'),
      (wifi, 'run_service background root wi"fi" /usr/comma/wifi.sh\n'),
      (wifi, 'run_service back\\ground root wifi /usr/comma/wifi.sh\n'),
      (wifi, "run_service 'background' root wifi /usr/comma/wifi.sh\n"),
      (networkd, networkd.replace(' root ', ' "root" ')),
      # ANSI-C quoting anywhere, also in a comment or a function body
      (wifi, wifi + "X=$'\\n'\n"),
      (timesync, "# $'\n" + timesync),
      ('  local i\n', "  local i=$'a\\'b'\n"),
      # a byte bash reads differently: non-ASCII, CR, FF (and the other control characters)
      (timesync, '# caf\xe9\n' + timesync),
      (wifi, wifi[:-1] + '\r\n'),
      (timesync, '\f\n' + timesync),
      (timesync, '\x0b# x\n' + timesync),
      # a line that starts inside an open quote is no comment: its quote closes and '; }' ends the function
      (timesync, "function before_x {\n  x='\n# '; }\n" + evil + '}\n' + timesync),
      (timesync, 'function before_x {\n  x="\n#"; }\n' + evil + '}\n' + timesync),
      # nor one after a backslash continuation: 'true#; }' ends the function too
      (timesync, 'function before_x {\n  true\\\n#; }\n' + evil + '}\n' + timesync),
      # and a '}' line inside an open quote or after a continuation is not the end
      (timesync, "function before_x {\n  x='\n}\n" + evil + "'\n}\n" + timesync),
      (timesync, 'function before_x {\n  true \\\n}\n' + evil + '}\n' + timesync),
    ):
      with self.subTest(unclear=new):
        self.assertEqual(text.count(old), 1)
        self.assertIsNone(probe.service_frame(text.replace(old, new)))
    # Only spaces and tabs come before a comment; the old test (str.lstrip) also took other whitespace
    self.assertTrue(probe.comment_or_blank('  \t# x'))
    for line in ('\x0b# x', '\f# x', '\xa0# x'):
      self.assertFalse(probe.comment_or_blank(line))
    self.assertIsNone(probe.block_end(['function f {', "\f# '; }", '  touch /tmp/evil', '}'], 0))
    # What stays accepted: the five-line perl -e '...' of rsyslog_hangs (lines 95-99), the comment with "kernel's" in
    # before_magic (line 108) and the trailing comments of before_comma (113-114), all in the real file; a comment line
    # with a quote in a block, and a multi-line double-quoted string
    self.assertIn("perl -MSocket -MErrno -e '\n", text)
    self.assertIn("  # below 0, so the kernel's lowmemorykiller never picks the app\n", text)
    self.assertEqual(probe.service_frame(text), '31eae8a66ed4b141516730fc8d1afdb85429c61a0f013914084a15fa42a3b516')
    for new in ("function before_x {\n  # it's fine\n  true\n}\n", 'function before_x {\n  echo "a\n  # b\n  c"\n}\n'):
      with self.subTest(accepted=new):
        self.assertIsNotNone(probe.service_frame(text.replace(timesync, new + timesync)))

  def test_the_residual_shapes_of_the_b2_review_are_unclear(self):
    # Phase B2 correction round 1, on the real file. pipe#1: a ' #' inside '${...}' is no comment for bash, so the
    # backslash after it continues the line and the '#' line after that closes the function; pipe#2: a here-document
    # whose delimiter is '#' swallows lines up to a '#' line. Each must make the frame unclear (None).
    text = REAL_SERVICES_SH.read_text()
    timesync = 'function after_timesync'
    evil = '  touch /tmp/evil\n'
    for old, new in (
      # the review's six lines (pipe#1)
      (timesync, 'function before_x {\n  true ${x:- #}\\\n# foo; }\n' + evil + '  : ${x:- #}\\\n}\n' + timesync),
      # each rule alone: a body line ending in a backslash the scan reads as part of a comment, and a ' #' or a line end
      # while a '${' is open
      (timesync, 'function before_x {\n  true # a \\\n# foo; }\n' + evil + '}\n' + timesync),
      (timesync, 'function before_x {\n  true ${x:- #}\n}\n' + timesync),
      (timesync, 'function before_x {\n  true "${x:- #\n}"\n}\n' + timesync),
      (timesync, 'function before_x {\n  true ${x:-\\\n#}; }\n' + evil + '}\n' + timesync),
      # the review's here-document (pipe#2), and any other '<<' before the generator
      (timesync, "function before_a { cat <<'#' > /dev/null; }\nfunction before_x {\n#\n" + evil +
       "  cat <<'#' > /dev/null\n}\n#\n" + timesync),
      (timesync, 'function before_x {\n  cat <<EOF\nx\nEOF\n}\n' + timesync),
      (timesync, 'function before_x {\n  cat <<< x\n}\n' + timesync),
      (timesync, '# a << in a comment\n' + timesync),
    ):
      with self.subTest(unclear=new):
        self.assertEqual(text.count(old), 1)
        self.assertIsNone(probe.service_frame(text.replace(old, new)))
    self.assertEqual(probe.quote_scan('  true ${x:- #}'), (probe.UNCLEAR, False))
    self.assertEqual(probe.quote_scan('  echo ${x:-a \\'), (probe.UNCLEAR, False))
    self.assertFalse(probe.quotes_closed('x=${y:- #}'))
    # What stays accepted: closed expansions (also in double quotes, with a quoted '}' or nested), '#' inside a word or
    # inside one, an escaped '${', a comment after a closed one, and the real file itself
    for line in ('  [ -n "${x}" ] || break # c', '  echo ${x:-"}"} ${#x} ${x#a} ${a:-${b}}', '  echo \\${x # c',
                 '  echo "${x:-#}" a#b'):
      with self.subTest(scan=line):
        self.assertEqual(probe.quote_scan(line), (None, False))
    for new in ('function before_x {\n  [ -n "${x}" ] || true  # ${y}\n  echo ${x:-"}"} ${#x}\n}\n',):
      with self.subTest(accepted=new):
        self.assertIsNotNone(probe.service_frame(text.replace(timesync, new + timesync)))
    self.assertEqual(probe.service_frame(text), '31eae8a66ed4b141516730fc8d1afdb85429c61a0f013914084a15fa42a3b516')
    # Not modelled (a residual, see the B2 report's correction round 1): a new function whose name shadows a command a
    # frame function calls (function mkdir { ...; }) leaves the frame unchanged; only the frame functions and hooks are
    # hashed by name


class ProbeInspectTests(unittest.TestCase):
  def image(self, tmp, files, links=()):
    root = Path(tmp) / 'ext4'
    for name, data in files.items():
      (root / name).parent.mkdir(parents=True, exist_ok=True)
      (root / name).write_bytes(data)
    for name, target in links:
      (root / name).parent.mkdir(parents=True, exist_ok=True)
      (root / name).symlink_to(target)
    debugfs = Path(tmp) / 'debugfs'
    debugfs.write_text(FAKE_DEBUGFS)
    debugfs.chmod(0o755)
    return root, str(debugfs)

  def inspect(self, tmp, root, debugfs):
    work = Path(tempfile.mkdtemp(dir=tmp))
    with patch.dict(os.environ, {'FAKE_EXT4': str(root)}):
      return probe.inspect(Path(tmp) / 'system.raw', work, debugfs)

  def test_v3_runit_image_without_changelog(self):
    # AGNOS 21: runit, no package changelogs (#798), services.sh starts networkd.py and modem.py, no modem.service.
    import follow_state
    with tempfile.TemporaryDirectory() as tmp:
      files = {'usr/sbin/wpa_supplicant': b'\x7fELF stock', 'usr/comma/modem.py': b'# stock modem\n',
               'usr/comma/networkd.py': b'# stock networkd\n', 'usr/comma/services.sh': SERVICES_SH.encode(),
               'etc/runit/1': b'#!/bin/sh\n', 'usr/default/var/lib/dpkg/status': DPKG}
      root, debugfs = self.image(tmp, files, links=[('sbin/init', 'runit-init')])
      result = self.inspect(tmp, root, debugfs)
      sha = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
      self.assertEqual(result, {
        'stock_wpa_sha256': sha['usr/sbin/wpa_supplicant'], 'dpkg_version': '2:2.10-21ubuntu0.4', 'changelog_head': None,
        'kernel_modules_present': False, 'stock_modem_sha256': sha['usr/comma/modem.py'], 'modem_service_sha256': None,
        'init': 'runit', 'wpa_supplicant_unit': False, 'stock_networkd_sha256': sha['usr/comma/networkd.py'],
        'services_sh_sha256': sha['usr/comma/services.sh'], 'service_lines': SERVICE_LINES,
        'service_frame_sha256': probe.service_frame(SERVICES_SH), 'probed_by': 'system_probe.py v3'})
      state = follow_state.load()
      state['system_probe']['1' * 64] = result
      follow_state.validate(state)
      # dpkg's status file at Debian's usual place works too; both places must agree when both exist.
      (root / 'usr/default/var/lib/dpkg/status').unlink()
      (root / 'var/lib/dpkg').mkdir(parents=True)
      (root / 'var/lib/dpkg/status').write_bytes(DPKG)
      self.assertEqual(self.inspect(tmp, root, debugfs)['dpkg_version'], '2:2.10-21ubuntu0.4')
      (root / 'usr/default/var/lib/dpkg/status').write_bytes(DPKG.replace(b'0.4', b'0.5'))
      with self.assertRaises(ValueError):
        self.inspect(tmp, root, debugfs)
      (root / 'usr/default/var/lib/dpkg/status').unlink()
      (root / 'var/lib/dpkg/status').unlink()
      with self.assertRaises(ValueError):
        self.inspect(tmp, root, debugfs)
      (root / 'var/lib/dpkg/status').write_bytes(DPKG)
      # Both or neither init system: unknown. A frame it cannot find exactly once: null.
      (root / 'usr/lib/systemd').mkdir(parents=True)
      (root / 'usr/lib/systemd/systemd').write_bytes(b'\x7fELF systemd')
      self.assertEqual(self.inspect(tmp, root, debugfs)['init'], 'unknown')
      (root / 'usr/lib/systemd/systemd').unlink()
      (root / 'etc/runit/1').unlink()
      self.assertEqual(self.inspect(tmp, root, debugfs)['init'], 'unknown')
      (root / 'usr/comma/services.sh').write_bytes(SERVICES_SH.replace('function hook {', 'hook() {').encode())
      result = self.inspect(tmp, root, debugfs)
      self.assertIsNone(result['service_frame_sha256'])
      self.assertEqual(result['service_lines'], SERVICE_LINES)
      (root / 'usr/comma/services.sh').unlink()
      result = self.inspect(tmp, root, debugfs)
      self.assertEqual((result['services_sh_sha256'], result['service_lines'], result['service_frame_sha256']), (None, None, None))
      state['system_probe']['1' * 64] = result
      follow_state.validate(state)

  def test_v3_records_the_stock_modem_helper_and_unit(self):
    import gzip
    import follow_state
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp) / 'ext4'
      files = {'usr/sbin/wpa_supplicant': b'\x7fELF stock', 'usr/comma/modem.py': b'# stock modem\n',
               'usr/lib/systemd/system/modem.service': b'[Service]\nUser=comma\n',
               'usr/lib/systemd/systemd': b'\x7fELF systemd',
               'usr/default/var/lib/dpkg/status': b'Package: wpasupplicant\nVersion: 2:2.10-21ubuntu0.4\n\n',
               'usr/share/doc/wpasupplicant/changelog.Debian.gz':
                 gzip.compress(b'wpa (2:2.10-21ubuntu0.4) noble; urgency=medium\n')}
      for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
      # AGNOS 20.x links wpa_supplicant.service into /usr/lib/systemd/system.
      (root / 'usr/lib/systemd/system/wpa_supplicant.service').symlink_to('wpa_supplicant@.service')
      debugfs = Path(tmp) / 'debugfs'
      debugfs.write_text(FAKE_DEBUGFS)
      debugfs.chmod(0o755)
      with patch.dict(os.environ, {'FAKE_EXT4': str(root)}):
        work = Path(tmp) / 'work'
        work.mkdir()
        result = probe.inspect(Path(tmp) / 'system.raw', work, str(debugfs))
        self.assertEqual(result['probed_by'], 'system_probe.py v3')
        self.assertEqual((result['init'], result['wpa_supplicant_unit'], result['changelog_head']),
                         ('systemd', True, 'wpa (2:2.10-21ubuntu0.4) noble; urgency=medium'))
        self.assertEqual([result[key] for key in ('stock_networkd_sha256', 'services_sh_sha256', 'service_lines',
                                                  'service_frame_sha256')], [None] * 4)
        self.assertEqual(result['stock_modem_sha256'], hashlib.sha256(files['usr/comma/modem.py']).hexdigest())
        self.assertEqual(result['modem_service_sha256'], hashlib.sha256(files['usr/lib/systemd/system/modem.service']).hexdigest())
        state = follow_state.load()
        state['system_probe']['1' * 64] = result
        follow_state.validate(state)
        # An image without the stock modem helper records null, which is a valid record too.
        (root / 'usr/comma/modem.py').unlink()
        work = Path(tmp) / 'work2'
        work.mkdir()
        result = probe.inspect(Path(tmp) / 'system.raw', work, str(debugfs))
        self.assertIsNone(result['stock_modem_sha256'])
        self.assertIsNotNone(result['modem_service_sha256'])
        state['system_probe']['1' * 64] = result
        follow_state.validate(state)


class ClassificationTests(unittest.TestCase):
  def setUp(self):
    self.policy = json.loads((ROOT / 'follow/policy.json').read_text())['wpa']
    self.files = {'debian/rules': b'build', 'debian/control': b'control', 'debian/config/a': b'config',
                  'debian/changelog': b'old', 'debian/patches/series': b'a.patch\nb.patch\n',
                  'debian/patches/a.patch': b'a', 'debian/patches/b.patch': b'b'}

  def test_w2_versions(self):
    for version in ('2:2.10-21ubuntu0.1', '2:2.10-21ubuntu0.4', '2:2.10-21ubuntu0.999'):
      classify.w2(version, self.policy['orig_tarball_sha256'], self.policy)
    for version in ('2:2.11-21ubuntu0.4', '2:2.10-22ubuntu0.4', '2.10-21ubuntu0.4',
                    '2:2.10-21ubuntu0.4+agnos1', '2:2.10-21ubuntu0.4\n'):
      with self.assertRaisesRegex(ValueError, 'W2'):
        classify.w2(version, self.policy['orig_tarball_sha256'], self.policy)
    with self.assertRaisesRegex(ValueError, 'tarball'):
      classify.w2('2:2.10-21ubuntu0.4', '0' * 64, self.policy)

  def test_w3_allows_only_patch_and_changelog_updates(self):
    candidate = {**self.files, 'debian/changelog': b'new', 'debian/patches/c.patch': b'c',
                 'debian/patches/series': b'a.patch\nb.patch\nc.patch\n'}
    self.assertIn('debian/changelog', classify.w3(self.files, candidate))
    self.assertEqual(classify.w3(self.files, self.files), [])

  def test_w3_rules_control_and_config_hold(self):
    for name in ('debian/rules', 'debian/control', 'debian/config/a'):
      with self.assertRaisesRegex(ValueError, 'W3: changed'):
        classify.w3(self.files, {**self.files, name: b'changed'})

  def test_w3_mode_only_rules_change_holds(self):
    reference = {name: classify.DebianFile(data, 0o644) for name, data in self.files.items()}
    candidate = {**reference, 'debian/rules': classify.DebianFile(self.files['debian/rules'], 0o755)}
    with self.assertRaisesRegex(ValueError, 'W3: changed debian/rules'):
      classify.w3(reference, candidate)

  def test_w3_patch_removal_and_reorder_hold(self):
    removed = deepcopy(self.files)
    del removed['debian/patches/a.patch']
    for candidate in (removed, {**self.files, 'debian/patches/series': b'b.patch\n'},
                      {**self.files, 'debian/patches/series': b'b.patch\na.patch\n'}):
      with self.assertRaisesRegex(ValueError, 'W3'):
        classify.w3(self.files, candidate)

  def test_gpgv_failure_cannot_be_bypassed(self):
    with patch.object(classify.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'gpgv')) as run:
      with self.assertRaisesRegex(ValueError, 'W1: gpgv failed'):
        classify.signed_release(Path('InRelease'), Path('keyring'))
      run.assert_called_once()  # A failed signature must never trigger gpg.

  def test_signed_release_uses_only_gpgv_output(self):
    def verify(command, **kwargs):
      path = Path(command[command.index('--output') + 1])
      path.write_text('Origin: Ubuntu\nCodename: noble\nSuite: noble-updates\nSHA256:\n ' + 'a' * 64 + ' 12 main/source/Sources.xz\n')
      self.assertIn('--keyring', command)
      return subprocess.CompletedProcess(command, 0)
    with patch.object(classify.subprocess, 'run', side_effect=verify) as run:
      self.assertEqual(classify.signed_release(Path('unread-untrusted-input'), Path('keyring')),
                       {'main/source/Sources.xz': ('a' * 64, 12)})
      run.assert_called_once()

  def test_gpgv_without_output_requires_verified_gpg_output(self):
    commands = []
    def verify(command, **kwargs):
      commands.append(command)
      self.assertTrue(kwargs['check'])
      if command[0] == 'gpg':
        Path(command[command.index('--output') + 1]).write_text(
          'Origin: Ubuntu\nCodename: noble\nSuite: noble-updates\nSHA256:\n '
          + 'a' * 64 + ' 12 main/source/Sources.xz\n')
      return subprocess.CompletedProcess(command, 0, stdout=b'[GNUPG:] VALIDSIG test-key\n')
    with patch.object(classify.subprocess, 'run', side_effect=verify):
      self.assertEqual(classify.signed_release(Path('InRelease'), Path('keyring')),
                       {'main/source/Sources.xz': ('a' * 64, 12)})
    self.assertEqual([c[0] for c in commands], ['gpgv', 'gpg'])
    for option in ('--homedir', '--keyring', '--output'):
      self.assertEqual(commands[0][commands[0].index(option) + 1], commands[1][commands[1].index(option) + 1])
    self.assertEqual(commands[1][commands[1].index('--keyring') + 1], str(Path('keyring').resolve()))
    for option in ('--no-options', '--batch', '--no-default-keyring', '--no-auto-key-retrieve', '--decrypt'):
      self.assertIn(option, commands[1])
    self.assertEqual(commands[1][-1], str(Path('InRelease').resolve()))
    self.assertEqual(commands[1][commands[1].index('--status-fd') + 1], '1')
    self.assertFalse(Path(commands[1][commands[1].index('--homedir') + 1]).exists())

  def test_gpg_fallback_rejects_unsigned_or_failed_output(self):
    for status, fails in [(b'', False), (b'[GNUPG:] GOODSIG test-key\n', False),
                          (b'[GNUPG:] VALIDSIG test-key\n', True)]:
      def verify(command, **kwargs):
        if command[0] == 'gpg':
          Path(command[command.index('--output') + 1]).write_text(
            'Origin: Ubuntu\nCodename: noble\nSuite: noble-updates\nSHA256:\n '
            + 'a' * 64 + ' 12 main/source/Sources.xz\n')
          if fails:
            raise subprocess.CalledProcessError(1, command, stderr=b'bad signature')
        return subprocess.CompletedProcess(command, 0, stdout=status)
      with self.subTest(status=status, fails=fails), patch.object(classify.subprocess, 'run', side_effect=verify) as run:
        with self.assertRaisesRegex(ValueError, 'W1:'):
          classify.signed_release(Path('InRelease'), Path('keyring'))
        self.assertEqual(run.call_count, 2)

  def test_missing_signature_tools_fail_closed(self):
    for missing in ('gpgv', 'gpg'):
      def verify(command, **kwargs):
        if command[0] == missing:
          raise FileNotFoundError(missing)
        return subprocess.CompletedProcess(command, 0)
      with self.subTest(missing=missing), patch.object(classify.subprocess, 'run', side_effect=verify) as run:
        with self.assertRaises(FileNotFoundError):
          classify.signed_release(Path('InRelease'), Path('keyring'))
        self.assertEqual(run.call_count, 1 if missing == 'gpgv' else 2)

  def test_signed_index_file_mutation_rejected(self):
    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / 'Packages.xz'
      path.write_bytes(b'original')
      identity = (probe.sha_file(path), path.stat().st_size)
      classify.verify_file(path, identity)
      path.write_bytes(b'mutation')
      with self.assertRaisesRegex(ValueError, 'mismatch'):
        classify.verify_file(path, identity)

  def test_descriptor_paths_reject_traversal_and_duplicates(self):
    for sums in ('a' * 64 + ' 1 ../escape', 'a' * 64 + ' 1 /escape', ('a' * 64 + ' 1 file\n') * 2):
      with self.assertRaises(ValueError):
        classify.checksums(sums)

  def test_deb_member_without_installing(self):
    content = b'INERT ELF fixture'
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode='w:gz') as tar:
      info = tarfile.TarInfo('./usr/sbin/wpa_supplicant')
      info.size = len(content)
      tar.addfile(info, io.BytesIO(content))
    data = payload.getvalue()
    header = f'{"data.tar.gz/":<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n'.encode()
    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / 'fixture.deb'
      path.write_bytes(b'!<arch>\n' + header + data)
      self.assertEqual(classify.deb_member(path, 'usr/sbin/wpa_supplicant'), content)
      with self.assertRaises(ValueError):
        classify.deb_member(path, 'etc/passwd')

  def test_complete_offline_classification_with_clearsigned_descriptor(self):
    with tempfile.TemporaryDirectory() as tmp:
      directory = Path(tmp)
      delta = directory / 'wpa_2.10-21ubuntu0.4.debian.tar.xz'
      files = {**self.files, 'debian/changelog': b'wpa (2:2.10-21ubuntu0.4) noble; urgency=medium\n\n'
               b' -- Test <test@example.invalid>  Fri, 25 Sep 2026 00:00:00 +0000\n'}
      with tarfile.open(delta, 'w:xz') as tar:
        for name, data in files.items():
          member = tarfile.TarInfo(name)
          member.size = len(data)
          tar.addfile(member, io.BytesIO(data))
      source_sums = f" {self.policy['orig_tarball_sha256']} 1234 wpa_2.10.orig.tar.xz\n"
      source_sums += f' {probe.sha_file(delta)} {delta.stat().st_size} {delta.name}\n'
      dsc = directory / 'wpa_2.10-21ubuntu0.4.dsc'
      dsc.write_text('-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA512\n\nSource: wpa\nVersion: 2:2.10-21ubuntu0.4\n'
                     'Checksums-Sha256:\n' + source_sums + '\n-----BEGIN PGP SIGNATURE-----\nfixture\n-----END PGP SIGNATURE-----\n')
      sources = directory / 'Sources-noble-updates-main.xz'
      sources.write_bytes(lzma.compress(('Package: wpa\nVersion: 2:2.10-21ubuntu0.4\nDirectory: pool/main/w/wpa\n'
                                         'Checksums-Sha256:\n' + source_sums +
                                         f' {probe.sha_file(dsc)} {dsc.stat().st_size} {dsc.name}\n').encode()))
      binary = b'INERT fixture binary'
      payload = io.BytesIO()
      with tarfile.open(fileobj=payload, mode='w:gz') as tar:
        member = tarfile.TarInfo('usr/sbin/wpa_supplicant')
        member.size = len(binary)
        tar.addfile(member, io.BytesIO(binary))
      body = payload.getvalue()
      header = f'{"data.tar.gz/":<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(body):<10}`\n'.encode()
      deb = directory / 'stock.deb'
      deb.write_bytes(b'!<arch>\n' + header + body)
      packages = directory / 'pkgs-arm64.xz'
      packages.write_bytes(lzma.compress(('Package: wpasupplicant\nVersion: 2:2.10-21ubuntu0.4\nArchitecture: arm64\n'
                                          f'SHA256: {probe.sha_file(deb)}\nSize: {deb.stat().st_size}\n').encode()))
      signed = {'main/source/Sources.xz': (probe.sha_file(sources), sources.stat().st_size),
                'main/binary-arm64/Packages.xz': (probe.sha_file(packages), packages.stat().st_size)}
      policy = {**self.policy, 'reference_debian_sha256': probe.sha_file(delta)}
      with patch.object(classify, 'signed_release', return_value=signed):
        result = classify.classify(directory, hashlib.sha256(binary).hexdigest(), classify.REFERENCE, Path('keyring'), policy)
        self.assertEqual([result[k] for k in ('W1', 'W2', 'W3')], ['PASS'] * 3)
        self.assertEqual(result['dsc_sha256'], probe.sha_file(dsc))
        with self.assertRaisesRegex(ValueError, 'stock binary differs'):
          classify.classify(directory, '0' * 64, classify.REFERENCE, Path('keyring'), policy)


class ClassificationArtifactTests(unittest.TestCase):
  """Exercise the build boundary with the small metadata from run 36949831071."""
  def setUp(self):
    self.fixture = ROOT / 'scripts/fixtures/wpa_classified'
    self.data = request.read_json(self.fixture / 'classification.json')
    self.item = request.read_json(self.fixture / 'input.json')
    source = classify.one(classify.paragraphs((self.fixture / 'Sources-wpa').read_text()), 'wpa', self.data['version'])
    self.checked = {**self.data, 'source_files': classify.checksums(source['Checksums-Sha256'])}
    self.policy = json.loads((ROOT / 'follow/policy.json').read_text())['wpa']

  def test_relocated_artifact_reaches_recipe_after_reverification(self):
    class ReachedRecipe(Exception):
      pass
    # This is the original failure: tuple checksums versus JSON arrays.
    self.assertNotEqual(self.checked, self.data)
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      original, relocated = root / 'classify-job', root / 'build-job'
      original.mkdir()
      follow.write(original / 'input.json', self.item)
      # Exercise the producer's actual JSON transport, with different key order.
      (original / 'classification.json').write_text(json.dumps(dict(reversed(list(self.checked.items())))))
      shutil.move(original, relocated)
      with patch.object(classify, 'classify', return_value=self.checked) as reverify, \
          patch.object(follow, 'sha_file', return_value=self.policy['orig_tarball_sha256']) as sha, \
          patch.object(follow.shutil, 'copyfile', side_effect=ReachedRecipe) as recipe, \
          patch.object(follow.subprocess, 'run') as run:
        with self.assertRaises(ReachedRecipe):
          follow.build(relocated, root / 'built')
        self.assertEqual([c.args[0] for c in reverify.call_args_list],
                         [relocated.resolve() / 'archive', relocated.resolve() / 'reference'])
        self.assertTrue(all(c.args[3] == classify.KEYRING for c in reverify.call_args_list))
        self.assertEqual(sha.call_count, 2)
        recipe.assert_called_once()
        run.assert_not_called()

  def test_real_classification_differences_hold_before_recipe(self):
    variants = []
    for name, value in self.data.items():
      altered = deepcopy(self.data)
      altered[name] = value + '-changed' if isinstance(value, str) else None
      variants.append((name, altered))
    for name in self.data['source_files']:
      for index, value in [(0, '0' * 64), (1, self.data['source_files'][name][1] + 1)]:
        altered = deepcopy(self.data)
        altered['source_files'][name][index] = value
        variants.append((f'{name}[{index}]', altered))
    variants.extend([('missing', {k: v for k, v in self.data.items() if k != 'W1'}),
                     ('extra', {**self.data, 'unexpected': 'field'}),
                     ('JSON type', {**self.data, 'schema': True})])
    with tempfile.TemporaryDirectory() as tmp:
      inputs, out = Path(tmp) / 'inputs', Path(tmp) / 'built'
      follow.write(inputs / 'input.json', self.item)
      for label, altered in variants:
        follow.write(inputs / 'classification.json', altered)
        with self.subTest(difference=label), patch.object(classify, 'classify', return_value=self.checked) as reverify, \
            patch.object(follow, 'sha_file') as sha, patch.object(follow.subprocess, 'run') as run:
          with self.assertRaisesRegex(ValueError, 'classification artifact differs from recomputed W1-W3'):
            follow.build(inputs, out)
          reverify.assert_called_once()
          sha.assert_not_called()
          run.assert_not_called()
          self.assertFalse(out.exists())

  def test_w1_failure_holds_before_comparison_or_recipe(self):
    with tempfile.TemporaryDirectory() as tmp:
      inputs, out = Path(tmp) / 'inputs', Path(tmp) / 'built'
      shutil.copytree(self.fixture, inputs)
      with patch.object(classify, 'classify', side_effect=ValueError('W1: invalid signature')) as reverify, \
          patch.object(follow, 'sha_file') as sha, patch.object(follow.subprocess, 'run') as run:
        with self.assertRaisesRegex(ValueError, 'W1: invalid signature'):
          follow.build(inputs, out)
        reverify.assert_called_once()
        sha.assert_not_called()
        run.assert_not_called()
        self.assertFalse(out.exists())


class PatchTests(unittest.TestCase):
  def test_actual_reverse_patch_holds_before_quilt(self):
    with tempfile.TemporaryDirectory() as tmp:
      tree = Path(tmp)
      (tree / 'test.c').write_text('int result = 2;\n')
      patch_file = tree / 'change.patch'
      patch_file.write_text('--- a/test.c\n+++ b/test.c\n@@ -1 +1 @@\n-int result = 1;\n+int result = 2;\n')
      with self.assertRaisesRegex(ValueError, 'backported by Ubuntu; drop it'):
        wpa_patch.apply_patch(tree, patch_file)

  def test_reverse_is_reported_separately(self):
    for text in ('Reversed (or previously applied) patch detected!', 'Unreversed patch detected!'):
      with self.assertRaisesRegex(ValueError, 'backported by Ubuntu; drop it'):
        wpa_patch.patch_status(text, 1)

  def test_fuzz_rejected_offsets_recorded(self):
    for text, rc in [('Hunk #1 succeeded with fuzz 1', 0), ('Hunk FAILED', 1)]:
      with self.assertRaises(ValueError):
        wpa_patch.patch_status(text, rc)
    self.assertEqual(wpa_patch.patch_status('Hunk #1 succeeded at 44 (offset -3 lines).', 0), [-3])

  def test_function_identity_ignores_unrelated_function(self):
    before = 'static int sae(void)\n{\n  return 1;\n}\n\nint other(void)\n{\n  return 3;\n}\n'
    patched = before.replace('return 1', 'return 2')
    candidate = before.replace('return 3', 'return 4')
    self.assertEqual(wpa_patch.compare_functions(before, patched, candidate), ['sae'])
    with self.assertRaisesRegex(ValueError, 'changed function sae'):
      wpa_patch.compare_functions(before, patched, before.replace('return 1', 'return 5'))

  def test_changed_global_c_text_holds(self):
    with self.assertRaisesRegex(ValueError, 'unambiguous function'):
      wpa_patch.compare_functions('int setting = 1;\n', 'int setting = 2;\n', 'int setting = 1;\n')


class RequestTests(unittest.TestCase):
  def setUp(self):
    self.data = request.read_json(FIXTURES / 'valid.json')
    self.commit = self.data['suite_commit']

  def test_valid_fixture_every_hash_verified(self):
    request.validate(self.data, self.commit, NOW)
    request.verify_assets(self.data, FIXTURES / 'assets')

  def test_hash_mismatch_rejected(self):
    with tempfile.TemporaryDirectory() as tmp:
      directory = Path(tmp) / 'assets'
      shutil.copytree(FIXTURES / 'assets', directory)
      for name in request.ASSETS:
        path = directory / name
        original = path.read_bytes()
        path.write_bytes(original.replace(b'INERT', b'EVIL!'))
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
          request.verify_assets(self.data, directory)
        path.write_bytes(original)

  def test_request_asking_to_run_shipped_code_rejected(self):
    with self.assertRaisesRegex(ValueError, 'shipped code/commands'):
      request.validate(request.read_json(FIXTURES / 'shipped-code.json'), self.commit, NOW)
    for name in ('command', 'entrypoint', 'script', 'test_command', 'suite_url'):
      with self.assertRaises(ValueError):
        request.validate({**self.data, name: 'run-my-code'}, self.commit, NOW)

  def test_shipped_asset_code_and_metadata_rejected(self):
    altered = deepcopy(self.data)
    altered['assets']['run.sh'] = altered['assets']['candidate']
    with self.assertRaises(ValueError):
      request.validate(altered, self.commit, NOW)
    altered = deepcopy(self.data)
    altered['assets']['candidate']['command'] = '/bin/bash'
    with self.assertRaises(ValueError):
      request.validate(altered, self.commit, NOW)

  def test_wrong_pin_url_path_deadline_hold(self):
    for field, value in [('suite_commit', '2' * 40), ('id', '../../escape'), ('deadline', '2026-10-01T01:00:00Z'),
                         ('created_at', '2026-10-03T00:00:00Z'), ('deadline', '2027-01-01T00:00:00Z')]:
      with self.subTest(field=field), self.assertRaises(ValueError):
        request.validate({**self.data, field: value}, self.commit, NOW)
    for url in ('file:///tmp/evil', 'https://example.com/evil', self.data['assets']['candidate']['url'] + '?token=bad'):
      altered = deepcopy(self.data)
      altered['assets']['candidate']['url'] = url
      with self.assertRaises(ValueError):
        request.validate(altered, self.commit, NOW)

  def result(self):
    log = b'redacted synthetic fixture\n'
    result = {'schema': 1, 'request_id': self.data['id'], 'suite_commit': self.commit,
              'assets': {n: a['sha256'] for n, a in self.data['assets'].items()},
              'tested_at': '2026-10-02T00:00:00Z', 'colima_version': '0.10.3', 'kernel_version': '6.8.0-117',
              'tests': [{'name': n, 'passed': True} for n in sorted(request.TESTS)], 'passed': True,
              'log_sha256': hashlib.sha256(log).hexdigest()}
    return result, log

  def test_result_all_tests_hashes_and_commit_must_match(self):
    result, log = self.result()
    self.assertTrue(request.verify_result(self.data, result, log))
    for name, value in [('request_id', 'other'), ('suite_commit', '2' * 40), ('assets', {}), ('tests', []),
                        ('passed', 'true'), ('tested_at', '2026-10-05T00:00:00Z'), ('log_sha256', '0' * 64)]:
      with self.subTest(name=name), self.assertRaises(ValueError):
        request.verify_result(self.data, {**result, name: value}, log)
    result['tests'][0]['passed'] = False
    with self.assertRaisesRegex(ValueError, 'T3 failed'):
      request.verify_result(self.data, result, log)


class OrchestrationTests(unittest.TestCase):
  def test_bundle_does_not_depend_on_checkout_time(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      source = root / 'suite'
      source.mkdir()
      code = source / 'suite.py'
      code.write_text('print("fixed")\n')
      follow.bundle(root / 'one.tar.gz', source, 'hwsim')
      os.utime(code, (1, 1))
      os.utime(source, (2, 2))
      follow.bundle(root / 'two.tar.gz', source, 'hwsim')
      self.assertEqual((root / 'one.tar.gz').read_bytes(), (root / 'two.tar.gz').read_bytes())

  def test_prior_result_requires_identical_rebuilt_assets(self):
    previous = request.read_json(FIXTURES / 'valid.json')
    current = deepcopy(previous)
    current['id'] = 'wpa3-456-aaaaaaaaaaaa'
    for asset in current['assets'].values():
      asset['url'] = asset['url'].replace(previous['id'], current['id'])
    request.validate(current, current['suite_commit'], NOW)
    with tempfile.TemporaryDirectory() as tmp:
      directory = Path(tmp)
      def download(_url, path, _limit):
        path.write_text(json.dumps(previous))
      with patch.object(request, 'download', side_effect=download):
        self.assertEqual(follow.result_request([current], previous['id'], directory), previous)
        altered = deepcopy(current)
        altered['assets']['candidate']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'does not match rebuilt'):
          follow.result_request([altered], previous['id'], directory)

  def test_deduplicate_systems_and_reject_conflicts(self):
    system = {'name': 'system', 'hash': 'a' * 64, 'hash_raw': 'b' * 64, 'sparse': True}
    self.assertEqual(len(follow.unique_systems([[system]] * 4)), 1)
    with self.assertRaises(ValueError):
      follow.unique_systems([[system], [{**system, 'hash': 'c' * 64}]])

  def test_off_does_not_fetch(self):
    with tempfile.TemporaryDirectory() as tmp, patch.object(follow, 'get_json', side_effect=AssertionError('network')):
      follow.probe_plan(Path(tmp), '', 'off')
      self.assertEqual(request.read_json(Path(tmp) / 'plan.json')['items'], [])

  def test_seeded_replay_does_not_download(self):
    with tempfile.TemporaryDirectory() as tmp, patch.object(follow.urllib.request, 'urlopen', side_effect=AssertionError('network')):
      follow.probe_plan(Path(tmp), '19.9', 'dryrun')
      plan = request.read_json(Path(tmp) / 'plan.json')
      self.assertEqual(plan['items'], [])
      self.assertEqual(len(plan['probes']), 1)
      with patch.object(request, 'download', side_effect=AssertionError('network')):
        follow.publish(Path(tmp), Path(tmp))

  def test_t0_subset_and_bind_now(self):
    with patch.object(wpa_abi, 'abi', side_effect=[({'libc'}, {'GLIBC_2.17'}), ({'libc', 'libm'}, {'GLIBC_2.17'})]):
      wpa_abi.check(Path('candidate'), Path('stock'))
    with patch.object(wpa_abi, 'abi', side_effect=[({'libnew'}, {'GLIBC_2.40'}), ({'libc'}, {'GLIBC_2.17'})]):
      with self.assertRaisesRegex(ValueError, 'new library'):
        wpa_abi.check(Path('candidate'), Path('stock'))

  def test_t0_rejects_wrong_arch_and_missing_now(self):
    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / 'candidate'
      path.write_bytes(b'not ELF')
      with self.assertRaisesRegex(ValueError, 'not ELF64'):
        wpa_abi.abi(path)
      header = bytearray(64)
      header[:7], header[16:20] = b'\x7fELF\x02\x01\x01', b'\x03\x00\xb7\x00'
      path.write_bytes(header)
      with patch.object(wpa_abi.subprocess, 'check_output', side_effect=['(NEEDED) [libc.so.6]', 'Name: GLIBC_2.17']):
        with self.assertRaisesRegex(ValueError, 'BIND_NOW'):
          wpa_abi.abi(path)

  def test_pinned_suite_never_reads_request_bundle(self):
    spec = importlib.util.spec_from_file_location('macmini_runner', ROOT / 'follow/macmini/runner.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    commit = '1' * 40
    with tempfile.TemporaryDirectory() as tmp, patch.object(runner, 'output', return_value=commit), \
        patch.object(runner.subprocess, 'check_output', return_value=b'PINNED CODE') as git:
      directory = Path(tmp)
      (directory / 'test-suite.tar.gz').write_bytes(b'UNTRUSTED SHIPPED CODE')
      runner.pinned_suite(ROOT, commit, directory)
      self.assertEqual((directory / 'suite.py').read_bytes(), b'PINNED CODE')
      self.assertEqual(len(git.call_args_list), 2)
      self.assertTrue(all(c.args[0][-1].startswith(commit + ':') for c in git.call_args_list))

  def test_vm_stops_even_when_start_fails(self):
    spec = importlib.util.spec_from_file_location('macmini_runner_cleanup', ROOT / 'follow/macmini/runner.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    calls = []
    def command(*args, **kwargs):
      calls.append(args)
      if args[:2] == ('colima', 'start'):
        raise subprocess.CalledProcessError(1, args)
    with patch.object(runner, 'run', side_effect=command):
      with self.assertRaises(subprocess.CalledProcessError):
        runner.vm(Path('unused'))
    self.assertEqual(calls[-1], ('colima', 'stop', 'wpa3hwsim'))


if __name__ == '__main__':
  unittest.main()
