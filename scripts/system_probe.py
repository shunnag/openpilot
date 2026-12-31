#!/usr/bin/env python3
"""Verify an Android sparse system image and inspect ext4 with read-only debugfs."""
import argparse
import gzip
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zlib

BLOCK = 1024 * 1024
MAX_RAW = 16 * 1024**3
# Where an image keeps dpkg's status file. AGNOS moves /var to /usr/default (agnos-builder readonly_setup.sh) in every
# image so far, 21 included; /var/lib/dpkg/status is Debian's usual place. Both are read when present and must agree.
DPKG_STATUS = ('/usr/default/var/lib/dpkg/status', '/var/lib/dpkg/status')
# v3: the runit frame (AGNOS 21). services.sh generates /run/service/<name>/{run,finish} and holds one run_service line
# per service; the frame is the text the fork's runit launchers and finish wrappers would rely on.
SERVICES_SH = '/usr/comma/services.sh'
SERVICE_NAMES = ('networkd', 'modem')
FRAME_DISPATCH = 'ACTION=$1 NAME=$2 CODE=$3 SIGNAL=$4'
# Every function on a service's path: the dispatch (run_service), its run, log and finish actions and what they call.
FRAME_FUNCTIONS = ('run_service', 'run', 'finish', 'log', 'hook', 'enter_background', 'kill_all')
# Recorded as present or absent: a hook that appears or changes later changes the frame.
FRAME_HOOKS = tuple(f'{when}_{name}' for name in SERVICE_NAMES for when in ('before', 'after'))
FRAME_GENERATOR = 'mkdir -p /run/service'
# Top-level shapes services.sh is read with. Anything at the top level that is not a comment, a function definition in one
# of these two shapes or a run_service line is a statement every service runs when it sources the file, so the frame
# hashes it, in order; a line it cannot read with certainty (a continuation, an open quote) makes the frame unclear.
FUNCTION_BLOCK = re.compile(r'function ([A-Za-z_][A-Za-z0-9_]*) \{')
FUNCTION_LINE = re.compile(r'function ([A-Za-z_][A-Za-z0-9_]*) \{ .*\}')
# The first three run_service arguments (tier, user, name) must be literal words: bash expands anything else when every
# service sources services.sh.
SERVICE_WORD = r'[A-Za-z0-9_.-]+'
SERVICE_LINE = re.compile(rf'run_service {SERVICE_WORD} {SERVICE_WORD} ({SERVICE_WORD})(?: [^\r\0]*)?')
UNCLEAR = '?'  # quote_scan: bash could read the line differently than the scan does
# A '}' that bash can read as the reserved word closing a function or a group: a word of its own, at the start of a line
# or after a blank or an operator (';', '&', ')' as in 'fi }', 'done }', 'esac }', '(cmd)}'), up to a blank or an operator.
# '${x}', '{0..30}', '{} +' and perl's '.1 }'' are not.
CLOSING_BRACE = re.compile(r'(?:^|(?<=[\s;&|()]))\}(?=$|[\s;&|()<>])')
SERVICE_NAME = re.compile(r'[A-Za-z0-9_.-]+')
CONTROL = set('();<>|&')


def require(ok, message):
  if not ok:
    raise ValueError(message)


def sha_file(path):
  with open(path, 'rb') as stream:
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def exact(stream, size):
  data = stream.read(size)
  require(len(data) == size, 'truncated sparse image')
  return data


class HashReader:
  def __init__(self, stream):
    self.stream, self.digest = stream, hashlib.sha256()

  def read(self, size):
    data = self.stream.read(size)
    self.digest.update(data)
    return data


def expand(stream, output):
  """Hash all sparse bytes and expanded bytes; DONT_CARE is deterministic zero."""
  source = HashReader(stream)
  magic, major, minor, fh, ch, block, blocks, chunks, checksum = struct.unpack('<I4H4I', exact(source, 28))
  require(magic == 0xed26ff3a and major == 1 and minor == 0, 'unsupported sparse header')
  require(28 <= fh <= 4096 and 12 <= ch <= 4096, 'bad sparse header length')
  require(0 < block <= BLOCK and block % 4 == 0 and 0 < blocks * block <= MAX_RAW,
          'invalid sparse block size/count')
  require(0 < chunks <= 1000000, 'invalid sparse chunk count')
  exact(source, fh - 28)
  digest, crc, written = hashlib.sha256(), 0, 0
  for _ in range(chunks):
    kind, reserved, count, length = struct.unpack('<2H2I', exact(source, 12))
    exact(source, ch - 12)
    size = count * block
    require(written + size <= blocks * block, 'sparse chunk exceeds total length')
    payload = {0xcac1: size, 0xcac2: 4, 0xcac3: 0, 0xcac4: 4}.get(kind)
    require(payload is not None and length == ch + payload, 'bad sparse chunk length/type')
    if kind == 0xcac4:
      require(count == 0, 'CRC chunk has output blocks')
      require(struct.unpack('<I', exact(source, 4))[0] == crc, 'bad sparse CRC')
      continue
    fill = exact(source, 4) if kind == 0xcac2 else b'\0' * 4
    remaining = size
    while remaining:
      n = min(BLOCK, remaining)
      data = exact(source, n) if kind == 0xcac1 else fill * (n // 4)
      digest.update(data)
      crc = zlib.crc32(data, crc)
      if kind == 0xcac3:
        output.seek(n, os.SEEK_CUR)
      else:
        output.write(data)
      remaining -= n
    written += size
  require(written == blocks * block and not source.read(1), 'bad sparse total length/trailing bytes')
  require(checksum == 0 or checksum == crc, 'bad sparse header CRC')
  output.truncate(written)
  return source.digest.hexdigest(), digest.hexdigest()


def service_lines(text):
  """The one run_service line of each service, or None for a service with none or several. A line continued with a
  backslash, or one that continues the line before it, is not the whole command: None too."""
  lines = text.split('\n')
  result = {}
  for name in SERVICE_NAMES:
    found = [i for i, line in enumerate(lines)
             if re.fullmatch(rf'run_service {SERVICE_WORD} {SERVICE_WORD} ' + name + r'(?: [^\r\0]*)?', line)]
    whole = len(found) == 1 and not lines[found[0]].endswith('\\') and not (found[0] and lines[found[0] - 1].endswith('\\'))
    result[name] = lines[found[0]] if whole else None
  return result


def quote_scan(line, state=None):
  """bash quoting over one line that starts in quote state state (None, "'" or '"'): '...' literal, "..." and bare words
  with \\ escapes, and # starting a word outside quotes begins a comment. Returns the state at the end of the line and
  whether a backslash there continues it on the next line.

  The state is UNCLEAR when a '${' is still open where this scan would see a comment (bash reads '${x:- #}' as one
  word) or at the end of the line (the expansion goes on past it): the callers then treat the line as unclear."""
  i, braces = 0, []  # the quote state at each '${' still open
  while i < len(line):
    char = line[i]
    if state == "'":
      state = None if char == "'" else state
    elif char == '\\':
      if i + 1 == len(line):
        return (UNCLEAR, False) if braces else (state, True)
      i += 1
    elif char == '$' and line[i + 1:i + 2] == '{':
      braces.append(state)
      i += 1
    elif char == '}' and braces and braces[-1] == state:
      braces.pop()
    elif state == '"':
      state = None if char == '"' else state
    elif char in '\'"':
      state = char
    elif char == '#' and (i == 0 or line[i - 1] in ' \t;&|()'):
      if braces:
        return UNCLEAR, False
      break
    i += 1
  return (UNCLEAR, False) if braces else (state, False)


def quotes_closed(line):
  """True when every quote opened on a line closes on it (see quote_scan)."""
  return quote_scan(line)[0] is None


def comment_or_blank(line):
  """A blank line or a comment, as bash reads a line that starts outside quotes and continuations: only spaces and tabs
  before it."""
  return not line.strip(' \t') or line.lstrip(' \t').startswith('#')


def block_end(lines, start):
  """The index of the line that closes the multi-line function opened at lines[start]: the first line that is exactly
  '}'. None when bash could close it elsewhere, so that a statement after it would run outside any function: a column-0
  line in the block other than a comment ('} 2> /dev/null', 'cmd; }', a statement), or a '}' word in an indented line
  ('  cmd; }', '  fi }', '  done }', '  (cmd)}', '  }'). Blank lines, comments and other indented lines are the body.

  Quote and continuation state carries across the lines of the block (rsyslog_hangs' perl -e '...' spans five). A line
  that starts inside an open quote or after a backslash continuation is neither a comment nor the closing '}' (bash
  reads the quote on, or the line as part of the one before): it is scanned like any other line, and a '}' word anywhere
  in it is unclear too.

  A body line that ends with a backslash the scan does not read as a continuation (it stopped at what it took for a
  comment), and a line with a '${' open where it sees a comment or at its end (see quote_scan), are unclear: bash may
  join the next line to it, and a '#' line after it would close the function where the scan sees a comment."""
  state, continued = None, False
  for j in range(start + 1, len(lines)):
    line = lines[j]
    if state is None and not continued:
      if line == '}':
        return j
      if comment_or_blank(line):
        continue
      if line[0] not in ' \t':
        return None
    if CLOSING_BRACE.search(line):
      return None
    state, continued = quote_scan(line, state)
    if state == UNCLEAR or (line.endswith('\\') and not continued):
      return None
  return None


def plain_service_line(line, name):
  """True for another service's run_service line that only adds its name: bash expands its words when every service
  sources services.sh, so a control operator (a second command, a redirection, a subshell), a command substitution
  (also inside double quotes) or a name that is quoted or escaped would hide a statement there. Plain $VAR words and
  quoted arguments are fine. A quoted word made only of control characters counts as one too (fail closed)."""
  if '$(' in line or '`' in line or not SERVICE_NAME.fullmatch(name):
    return False
  lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
  lexer.whitespace_split, lexer.commenters = True, ''  # bash starts a comment only at a word, shlex anywhere
  try:
    tokens = list(lexer)
  except ValueError:  # an open quote or a trailing backslash
    return False
  return tokens[3:4] == [name] and not any(token and set(token) <= CONTROL for token in tokens)


def top_level(lines):
  """The statements of services.sh outside function definitions, in order, as one text; None when a line is unclear.

  Left out: blank and comment lines, function definitions (the ones on a service's path are hashed by name) and the
  run_service lines of other services. networkd's and modem's run_service lines stay as markers without their text
  (a pin records that text itself), so a statement that moves from before them to after them changes the frame. A
  definition that bash could end before its last line (see block_end), a one-line definition with a '}' word before
  its end or without '; }' at its end, and another service's line that is not plain (see plain_service_line) are
  unclear."""
  parts, i = [], 0
  while i < len(lines):
    line = lines[i]
    if comment_or_blank(line):
      i += 1
      continue
    if line.endswith('\\') or not quotes_closed(line):
      return None
    if FUNCTION_BLOCK.fullmatch(line):
      end = block_end(lines, i)
      if end is None:
        return None
      i = end + 1
      continue
    if FUNCTION_LINE.fullmatch(line):
      if len(CLOSING_BRACE.findall(line)) != 1 or not re.search(r'[;&]\s*\}$', line):
        return None  # closed before its end (what follows runs at the top level), or not after a ';' at its end
      i += 1
      continue
    if re.match(r'\s*(?:function\b|[A-Za-z_][A-Za-z0-9_]*\s*\(\s*\))', line):
      return None  # another way to define a function
    service = SERVICE_LINE.fullmatch(line)
    if service:
      if service[1] in SERVICE_NAMES:
        parts.append(f'# service {service[1]}')
      elif not plain_service_line(line, service[1]):
        return None
      i += 1
      continue
    if re.match(r'\s*run_service\b', line):
      return None  # a service line in another shape (indented, in a block)
    parts.append(line)
    i += 1
  return '\n'.join(parts) + '\n'


def shell_function(lines, name, required):
  """Text of 'function <name> {' ... '}' (or a one-line body), '' if absent and not required, None if unclear."""
  defined = [i for i, line in enumerate(lines)
             if re.match(r'\s*(?:function\s+' + re.escape(name) + r'\b|' + re.escape(name) + r'\s*\(\s*\))', line)]
  if not defined:
    return None if required else ''
  if len(defined) != 1:
    return None
  start = defined[0]
  line = lines[start]
  if line == f'function {name} {{':
    for end in range(start + 1, len(lines)):
      if lines[end] == '}':
        return '\n'.join(lines[start:end + 1])
    return None
  if line.startswith(f'function {name} {{ ') and line.endswith('}'):
    return line
  return None


def service_frame(text):
  """SHA-256 over the dispatch line, the frame functions, the networkd/modem hooks (or their absence), every other
  top-level statement before the generator (in order, see top_level) and the generator block to the end of services.sh.
  None when any part cannot be found exactly once or a top-level line is unclear: the consumer holds."""
  # ANSI-C quoting ($'...'), and any byte that is not printable ASCII, a tab or a newline (CR and FF included), are read
  # differently by bash than here: unclear
  if "$'" in text or any(not (' ' <= char <= '~' or char in '\t\n') for char in text):
    return None
  lines = text.split('\n')
  if lines.count(FRAME_DISPATCH) != 1 or lines.count(FRAME_GENERATOR) != 1:
    return None
  generator = lines.index(FRAME_GENERATOR)
  # Here-documents are not modelled: their body lines are not commands, and a delimiter such as '#' hides a statement
  # from top_level (a '<<<' here-string or a '<<' in a comment or a string is unclear too: fail closed)
  if any('<<' in line for line in lines[:generator]):
    return None
  parts = ['# dispatch\n' + FRAME_DISPATCH + '\n']
  for name, required in [(name, True) for name in FRAME_FUNCTIONS] + [(name, False) for name in FRAME_HOOKS]:
    body = shell_function(lines, name, required)
    if body is None:
      return None
    parts.append(f'# {name}\n{body}\n' if body else f'# {name}: absent\n')
  statements = top_level(lines[:generator])
  if statements is None:
    return None
  parts.append('# top level\n' + statements)
  parts.append('# generator\n' + '\n'.join(lines[generator:]))
  return hashlib.sha256(''.join(parts).encode()).hexdigest()


def debugfs_path():
  return shutil.which('debugfs') or '/opt/homebrew/opt/e2fsprogs/sbin/debugfs'


def inspect(raw, directory, debugfs=None):
  def debug(command, allow_missing=False):
    # Never -w, never a mount. debugfs can return 0 for filesystem errors.
    result = subprocess.run([debugfs or debugfs_path(), '-R', command, str(raw)],
                            capture_output=True, text=True, check=True)
    if allow_missing and 'File not found' in result.stderr:
      return ''
    require(not re.search(r'(not found|short read|bad magic|Filesystem not open)', result.stderr, re.I),
            'debugfs: ' + result.stderr.strip())
    return result.stdout

  def kind(source):
    """The inode type debugfs reports ('regular', 'symlink', ...), or None when the path does not exist."""
    stat = debug('stat ' + source, allow_missing=True)
    if not stat:
      return None
    found = re.search(r'\bType: (\S+)', stat)
    require(found, 'debugfs: no inode type for ' + source)
    return found[1]

  def dump(source, name, maximum, optional=False):
    stat = debug('stat ' + source, allow_missing=optional)
    if optional and not stat:
      return None
    size = re.search(r'\bSize:\s+(\d+)', stat)
    require(size and 0 < int(size[1]) <= maximum and 'Type: regular' in stat, 'invalid inode: ' + source)
    target = directory / name
    # Paths generated by tempfile, quoted for debugfs's own parser.
    require('"' not in str(target) and '\n' not in str(target), 'unsafe output path')
    debug(f'dump {source} "{target}"')
    require(target.is_file() and target.stat().st_size == int(size[1]), 'debugfs dump failed')
    return target.read_bytes()

  binary = dump('/usr/sbin/wpa_supplicant', 'stock-wpa_supplicant', 32 * BLOCK)
  versions = set()
  for index, path in enumerate(DPKG_STATUS):
    status = dump(path, f'dpkg-status-{index}', 32 * BLOCK, optional=True)
    if status is None:
      continue
    found = [re.search(r'^Version: (.+)$', stanza, re.M)[1] for stanza in status.decode().split('\n\n')
             if re.search(r'^Package: wpasupplicant$', stanza, re.M)]
    require(len(found) == 1, f'missing/ambiguous wpasupplicant dpkg stanza in {path}')
    versions.add(found[0])
  require(len(versions) == 1, 'no dpkg status file, or the status files disagree on wpasupplicant')
  version = versions.pop()
  # v3: AGNOS 21 deletes the package changelogs (agnos-builder #798). Without one the dpkg version stands alone and
  # changelog_head is null; when it is there, it must still name the same version.
  changelog = dump('/usr/share/doc/wpasupplicant/changelog.Debian.gz', 'changelog.gz', 4 * BLOCK, optional=True)
  head = None
  if changelog is not None:
    head = gzip.decompress(changelog).decode().splitlines()[0]
    require(head.startswith(f'wpa ({version}) '), 'dpkg/changelog version mismatch')
  listing = debug('ls -p /lib/modules', allow_missing=True)
  modules = False
  for line in listing.splitlines():
    fields = line.split('/')
    if len(fields) > 5 and re.fullmatch(r'4\.9\.[A-Za-z0-9_.+-]+', fields[5]):
      children = debug('ls -p /lib/modules/' + fields[5])
      modules |= any(len(row.split('/')) > 5 and row.split('/')[5] not in ('.', '..', '')
                     for row in children.splitlines())
  # v2: the stock modem helper and its unit (AGNOS &gt;= 20). A derived pin holds when they differ from its base
  # pin's modem block; null means the image does not ship the file.
  modem = {key: None if data is None else hashlib.sha256(data).hexdigest() for key, data in (
    ('stock_modem_sha256', dump('/usr/comma/modem.py', 'stock-modem.py', 4 * BLOCK, optional=True)),
    ('modem_service_sha256', dump('/usr/lib/systemd/system/modem.service', 'modem.service', BLOCK, optional=True)))}
  # v3: the init system and what the fork's overrides would attach to. /sbin/init is a symlink (to runit-init on
  # AGNOS 21), so the init system is told by its own files: systemd's binary, or runit's stage 1 plus comma's services.sh.
  systemd = kind('/usr/lib/systemd/systemd') == 'regular'
  runit = kind('/etc/runit/1') == 'regular' and kind(SERVICES_SH) == 'regular'
  init = 'unknown' if systemd == runit else 'systemd' if systemd else 'runit'
  # The systemd launcher's drop-in needs wpa_supplicant's unit.
  unit = kind('/usr/lib/systemd/system/wpa_supplicant.service')
  require(unit in (None, 'regular', 'symlink'), f'unexpected inode type {unit} for wpa_supplicant.service')
  networkd = dump('/usr/comma/networkd.py', 'stock-networkd.py', 4 * BLOCK, optional=True)
  services = dump(SERVICES_SH, 'services.sh', BLOCK, optional=True)
  text = None
  if services is not None:
    try:
      text = services.decode()
    except UnicodeDecodeError:
      text = None
  v3 = {'init': init, 'wpa_supplicant_unit': unit is not None,
        'stock_networkd_sha256': None if networkd is None else hashlib.sha256(networkd).hexdigest(),
        'services_sh_sha256': None if services is None else hashlib.sha256(services).hexdigest(),
        'service_lines': None if text is None else service_lines(text),
        'service_frame_sha256': None if text is None else service_frame(text)}
  return {'stock_wpa_sha256': hashlib.sha256(binary).hexdigest(), 'dpkg_version': version,
          'changelog_head': head, 'kernel_modules_present': modules, **modem, **v3, 'probed_by': 'system_probe.py v3'}


def probe(stream, expect_hash, expect_raw, *, keep=None, debugfs=None):
  for value in (expect_hash, expect_raw):
    require(re.fullmatch('[0-9a-f]{64}', value), 'invalid expected hash')
  if keep:
    require(not keep.exists(), 'probe destination already exists')
    keep.parent.mkdir(parents=True, exist_ok=True)
  with tempfile.TemporaryDirectory(prefix='wpa-probe-', dir=keep.parent if keep else None) as temporary:
    work = Path(temporary)
    raw = work / 'system.raw'
    with raw.open('w+b') as out:
      sparse_hash, raw_hash = expand(stream, out)
    require(sparse_hash == expect_hash, 'sparse hash mismatch; discarding probe')
    require(raw_hash == expect_raw, 'raw hash mismatch; discarding probe')
    result = inspect(raw, work, debugfs)
    result = {'hash': sparse_hash, 'hash_raw': raw_hash, **result}
    (work / 'probe.json').write_text(json.dumps(result, indent=2) + '\n')
    if keep:
      os.rename(work, keep)
    return result


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  source = parser.add_mutually_exclusive_group(required=True)
  source.add_argument('--sparse', type=Path)
  source.add_argument('--url')
  parser.add_argument('--expect-hash', required=True)
  parser.add_argument('--expect-hash-raw', required=True)
  parser.add_argument('--out', type=Path, required=True)
  parser.add_argument('--keep', type=Path, help='retain verified raw image for T1')
  parser.add_argument('--debugfs', default=debugfs_path())
  args = parser.parse_args()
  try:
    if args.sparse:
      stream = args.sparse.open('rb')
    else:
      require(args.url.startswith('https://'), 'HTTPS required')
      stream = lzma.LZMAFile(urllib.request.urlopen(args.url, timeout=120))
    with stream:
      result = probe(stream, args.expect_hash, args.expect_hash_raw, keep=args.keep, debugfs=args.debugfs)
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    print('PROBE: OK: ' + result['hash_raw'])
    return 0
  except Exception as error:
    args.out.unlink(missing_ok=True)
    print(f'PROBE: HOLD: {error}', file=sys.stderr)
    return 1


if __name__ == '__main__':
  sys.exit(main())
