"""WPA3-Personal (SAE) in networkd and in the UI's security types, from the WPA3 fork. Only the standard library, without a device"""
import configparser
import hashlib
import os
import socket
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from openpilot.system import networkd
from openpilot.system.ui.lib import wifi_manager
from openpilot.system.ui.lib.wifi_manager import SecurityType, get_security_type, parse_scan_results

S = SecurityType
# BSS flags as wpa_supplicant 2.10 writes them: (flags, upstream's type, the type with SAE support)
FLAGS = [
  ("[ESS]", S.OPEN, S.OPEN),
  ("[WPS][ESS]", S.OPEN, S.OPEN),
  ("[WPA2-PSK-CCMP][ESS]", S.WPA, S.WPA),
  ("[WPA-PSK-TKIP][WPA2-PSK-CCMP+TKIP][ESS]", S.WPA, S.WPA),
  ("[WPA2-PSK+SAE-CCMP][ESS]", S.WPA, S.WPA),  # WPA2/WPA3 transition: stays WPA
  ("[WPA2-PSK+PSK-SHA256+SAE-CCMP][SAE-H2E][ESS]", S.WPA, S.WPA),
  ("[WPA2-PSK+SAE+FT/PSK+FT/SAE-CCMP][ESS]", S.WPA, S.WPA),
  ("[WPA2-PSK-SHA256-CCMP][ESS]", S.WPA, S.WPA),
  ("[WPA2-PSK+FT/PSK-CCMP][ESS]", S.WPA, S.WPA),
  ("[WPA2-SAE-CCMP][ESS]", S.UNSUPPORTED, S.WPA3),
  ("[WPA2-SAE-CCMP][SAE-H2E][ESS]", S.UNSUPPORTED, S.WPA3),
  ("[WPA2-SAE-CCMP][SAE-H2E][SAE-PK][ESS]", S.UNSUPPORTED, S.WPA3),
  ("[WPA2-SAE+FT/SAE-CCMP][ESS]", S.UNSUPPORTED, S.WPA3),
  ("[WPA2-SAE-CCMP-preauth][WPS][ESS]", S.UNSUPPORTED, S.WPA3),
  ("[WPA2-SAE+FT/PSK-CCMP][ESS]", S.UNSUPPORTED, S.WPA3),  # FT/PSK alone can't be joined, SAE can
  ("[WPA2-FT/SAE-CCMP][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[WPA2-FT/SAE-CCMP][SAE-H2E][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[WPA2-FT/PSK-CCMP][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[WPA2-EAP-CCMP][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[WPA2-EAP-SUITE-B-192-GCMP-256][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[WPA2-OWE-CCMP][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[OWE-TRANS][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[OWE-TRANS-OPEN][ESS]", S.OPEN, S.OPEN),
  ("[RSN-SAE-CCMP][ESS][MESH]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[WPA2-?][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
  ("[WEP][ESS]", S.UNSUPPORTED, S.UNSUPPORTED),
]
SAE_ONLY = "[WPA2-SAE-CCMP][SAE-H2E][ESS]"
TRANSITION = "[WPA2-PSK+SAE-CCMP][ESS]"
WPA2 = "[WPA2-PSK-CCMP][ESS]"
PASSWORDS = ["password123", 'pa ss"wo#rd\\;=', "パスワードです", "x" * 63, "8chars!!", "0123456789abcdef" * 4]


def upstream_settings(ssid: str, password: str, hidden: bool = False) -> dict[str, str]:
  """client_settings() of openpilot 9d2c41b2f, written out"""
  if not password:
    return {"ssid": ssid.encode().hex(), "scan_ssid": str(int(hidden)), "key_mgmt": "NONE"}
  psk = password if len(password) == 64 else hashlib.pbkdf2_hmac("sha1", password.encode(), ssid.encode(), 4096, 32).hex()
  return {"ssid": ssid.encode().hex(), "scan_ssid": str(int(hidden)), "key_mgmt": "WPA-PSK WPA-PSK-SHA256", "ieee80211w": "1", "psk": psk}


def sae_settings(ssid: str, password: str, hidden: bool = False) -> dict[str, str]:
  return {"ssid": ssid.encode().hex(), "scan_ssid": str(int(hidden)), "key_mgmt": "SAE", "ieee80211w": "2", "sae_password": password.encode().hex()}


class FakeCtrl(networkd.WpaCtrl):
  """wpa_supplicant's control socket: OK to everything, with the given auth_alg capability"""
  def __init__(self, auth_alg: str | Exception = "OPEN SHARED LEAP SAE"):
    self.unread: list[str] = []
    self.sent: list[str] = []
    self.auth_alg = auth_alg
    self.ids = 0
    self.state = {"wpa_state": "SCANNING"}
    self.replies: dict[str, str | Exception] = {}  # instead of the usual ones
    self.sock = None  # select() is mocked

  def request(self, cmd: str) -> str:
    self.sent.append(cmd)
    if isinstance(reply := self.replies.get(cmd), Exception):
      raise reply
    if reply is not None:
      return reply
    if cmd == "ADD_NETWORK":
      self.ids += 1
      return str(self.ids - 1)
    if cmd == "GET_CAPABILITY auth_alg":
      if isinstance(self.auth_alg, Exception):
        raise self.auth_alg
      return self.auth_alg
    if cmd == "STATUS":
      return "\n".join(f"{k}={v}" for k, v in self.state.items())
    return "PONG" if cmd == "PING" else "OK"

  def settings(self, nid: int) -> dict[str, str]:
    prefix = f"SET_NETWORK {nid} "
    return dict(cmd[len(prefix):].split(" ", 1) for cmd in self.sent if cmd.startswith(prefix))


def make_networkd(ctrl: FakeCtrl) -> networkd.Networkd:
  nd = networkd.Networkd.__new__(networkd.Networkd)  # no socket in /run
  nd.ifindex, nd.leases, nd.dnsmasq, nd.clients = {networkd.IFACE: 3}, {}, None, {}
  nd.hotspot_password, nd.used, nd.networks, nd.next_start, nd.last_scan, nd.failures = "swagswagcomma", 0, [], 0., 0., []
  nd.unbound = None
  nd.supplicant_started, nd.started_at = None, 0.
  with mock.patch.object(networkd, "run", return_value=True), mock.patch.object(networkd, "flush"):
    nd.reset(networkd.IFACE)
  nd.ctrl, nd.running = ctrl, True
  return nd


def nm_keyfile(ssid: str, password: str | None, key_mgmt: str = "sae", section: str = "wifi-security", hidden: bool = False) -> str:
  """As the fork's NetworkManager wrote it"""
  text = f"[connection]\nid={ssid}\nuuid=8c8e5d6e-7b8a-4f3e-9a51-5e7f2a1b3c4d\ntype=wifi\n\n"
  text += f"[wifi]\nmode=infrastructure\nssid={ssid}\n" + ("hidden=true\n" if hidden else "") + "\n"
  if password is not None:
    text += f"[{section}]\nkey-mgmt={key_mgmt}\npsk={password}\n\n"
  return text + "[ipv4]\nmethod=auto\n\n[ipv6]\naddr-gen-mode=default\nmethod=auto\n\n[proxy]\n"


class TestSecurityType(unittest.TestCase):
  def test_types(self):
    for flags, upstream, with_sae in FLAGS:
      with self.subTest(flags=flags):
        self.assertEqual(get_security_type(flags), upstream)
        self.assertEqual(get_security_type(flags, sae=False), upstream)
        self.assertEqual(get_security_type(flags, sae=True), with_sae)
        self.assertEqual(networkd.sae_only(flags), with_sae == S.WPA3)

  def test_strongest_access_point(self):
    results = [["1", "-80", WPA2, "Net"], ["2", "-50", SAE_ONLY, "Net"], ["3", "-60", SAE_ONLY, "Other"]]
    for sae, expected in ((False, S.UNSUPPORTED), (True, S.WPA3)):
      with self.subTest(sae=sae):
        networks = {n.ssid: n for n in parse_scan_results(results, "weedle", sae)}
        self.assertEqual(networks["Net"].security_type, expected)
        self.assertEqual(networks["Other"].security_type, expected)
        self.assertEqual(networks["weedle"].security_type, S.WPA)
    self.assertEqual(parse_scan_results(results, None), parse_scan_results(results, None, False))


class TestSaeCapability(unittest.TestCase):
  def ask(self, replies):
    with mock.patch.object(wifi_manager.socket, "socket") as factory:
      sock = factory.return_value.__enter__.return_value
      sock.recv.side_effect = replies
      return wifi_manager._supports_sae(), factory, sock

  def test_reply_is_cached(self):
    for reply, expected in ((b"OPEN SHARED LEAP SAE\n", True), (b"OPEN SHARED LEAP\n", False), (b"OPEN NOT_SAE\n", False)):
      with self.subTest(reply=reply), mock.patch.object(wifi_manager, "_sae_supported", None):
        supported, factory, sock = self.ask([b"<3>CTRL-EVENT-SCAN-RESULTS ", reply])
        self.assertIs(supported, expected)
        factory.assert_called_once_with(socket.AF_UNIX, socket.SOCK_DGRAM)
        sock.connect.assert_called_once_with(networkd.CTRL_PATH)
        sock.send.assert_called_once_with(b"GET_CAPABILITY auth_alg")
        supported, factory, _ = self.ask([b"OPEN"])
        self.assertIs(supported, expected)
        factory.assert_not_called()

  def test_failure_is_not_cached(self):
    for failure in (OSError("no socket"), TimeoutError("timed out"), b"FAIL\n", b""):
      with self.subTest(failure=failure), mock.patch.object(wifi_manager, "_sae_supported", None):
        self.assertIs(self.ask([failure])[0], False)
        self.assertIsNone(wifi_manager._sae_supported)
        self.assertIs(self.ask([b"OPEN SHARED LEAP SAE"])[0], True)

  def test_reply_expires(self):
    # networkd goes back to a stock wpa_supplicant without SAE if the fork's fails: the UI has to see that, and the other way around
    with mock.patch.object(wifi_manager, "_sae_supported", None), mock.patch.object(wifi_manager.time, "monotonic", return_value=1000.) as clock:
      for later, reply, expected, asked in ((0, b"OPEN SHARED LEAP SAE", True, True), (wifi_manager.SAE_CACHE_TIME - 1, b"OPEN", True, False),
                                            (2, b"OPEN SHARED LEAP", False, True), (1, b"OPEN SHARED LEAP SAE", False, False),
                                            (wifi_manager.SAE_CACHE_TIME, b"OPEN SHARED LEAP SAE", True, True),
                                            (wifi_manager.SAE_CACHE_TIME + 1, OSError("gone"), False, True),  # not the old reply either
                                            (0, b"OPEN SHARED LEAP SAE", True, True)):
        clock.return_value += later
        with self.subTest(at=clock.return_value, reply=reply):
          supported, factory, _ = self.ask([reply])
          self.assertIs(supported, expected)
          self.assertEqual(factory.called, asked)

  def test_asked_only_for_wpa3_only_networks(self):
    with mock.patch.object(wifi_manager, "Params", None):
      wm = wifi_manager.WifiManager()
    for networks, asked in (([["1", "-50", WPA2, "A"], ["2", "-50", TRANSITION, "B"]], False), ([["1", "-50", SAE_ONLY, "A"]], True)):
      for supported in (False, True):
        with self.subTest(networks=networks, supported=supported), mock.patch.object(wifi_manager, "_supports_sae", return_value=supported) as ask:
          wm._update({**wifi_manager.NO_STATE, "networks": networks})
          self.assertEqual(ask.called, asked)
          expected = {"A": S.WPA3 if asked and supported else S.UNSUPPORTED if asked else S.WPA, "B": S.WPA}
          self.assertEqual({n.ssid: n.security_type for n in wm._networks}, {k: v for k, v in expected.items() if any(k == n[3] for n in networks)})


class TestClientSettings(unittest.TestCase):
  def test_without_sae_it_is_upstream(self):
    for password in ("", *PASSWORDS):
      for hidden in (False, True):
        with self.subTest(password=password, hidden=hidden):
          self.assertEqual(networkd.client_settings("Net", password, hidden), upstream_settings("Net", password, hidden))
          self.assertEqual(networkd.client_settings("Net", password, hidden, sae=False), upstream_settings("Net", password, hidden))

  def test_sae_sends_the_passphrase_in_hex(self):
    for password in PASSWORDS:
      with self.subTest(password=password):
        settings = networkd.client_settings("Net", password, False, sae=True)
        self.assertEqual(settings, sae_settings("Net", password))
        self.assertEqual(bytes.fromhex(settings["sae_password"]).decode(), password)  # not the PBKDF2 key
        self.assertNotIn("psk", settings)
        self.assertTrue(all(c in "0123456789abcdef" for c in settings["sae_password"]))  # no quotes, spaces or #
    self.assertEqual(networkd.client_settings("Open", "", False, sae=True), upstream_settings("Open", ""))

  def test_new_keyfile(self):
    for sae, key_mgmt in ((False, "wpa-psk"), (True, "sae")):
      cp = networkd.new_keyfile("Net", "pass word", sae=sae)
      self.assertEqual(cp["wifi-security"]["key-mgmt"], key_mgmt)
      self.assertEqual(networkd.get_password(cp), "pass word")
      self.assertEqual(networkd.is_sae(cp), sae)
    self.assertEqual(networkd.new_keyfile("weedle", "swagswagcomma", hotspot=True)["wifi-security"]["key-mgmt"], "wpa-psk")


class NetworkdCase(unittest.TestCase):
  def setUp(self):
    temp = tempfile.TemporaryDirectory()
    self.addCleanup(temp.cleanup)
    self.dir = Path(temp.name)
    (self.dir / "keyfiles").mkdir()
    (self.dir / "run").mkdir()
    for patcher in (mock.patch.object(networkd, "KEYFILE_DIR", str(self.dir / "keyfiles")), mock.patch.object(networkd, "RUN", self.dir / "run"),
                    mock.patch.object(networkd, "run", return_value=True), mock.patch.object(networkd, "flush")):
      patcher.start()
      self.addCleanup(patcher.stop)

  def keyfile(self, name: str, text: str, mtime: int = 1_700_000_000):
    path = self.dir / "keyfiles" / f"{name}.nmconnection"
    path.write_text(text)
    os.utime(path, (mtime, mtime))
    return path

  def start(self, ctrl: FakeCtrl) -> networkd.Networkd:
    nd = make_networkd(ctrl)
    nd.running = False
    with mock.patch.object(networkd, "WpaCtrl", return_value=ctrl):
      nd.start_supplicant()
    return nd

  def saved_settings(self, nd: networkd.Networkd, ctrl: FakeCtrl, ssid: str) -> dict[str, str]:
    settings = ctrl.settings(nd.saved[ssid].nid)
    for key in ("priority", "id_str"):
      settings.pop(key)
    return settings


class TestMigration(NetworkdCase):
  """Networks the fork saved as WPA3 under NetworkManager keep working, and nothing else changes"""
  def test_sae_keyfile_gives_sae(self):
    for i, (password, section) in enumerate((p, s) for p in PASSWORDS for s in ("wifi-security", "802-11-wireless-security")):
      with self.subTest(password=password, section=section):
        ssid = f"Home{i}"
        escaped = password.replace("\\", "\\\\").replace(" ", "\\s")  # NetworkManager's escapes
        self.keyfile(ssid, nm_keyfile(ssid, escaped, "sae", section))
        ctrl = FakeCtrl()
        nd = self.start(ctrl)
        self.assertEqual(self.saved_settings(nd, ctrl, ssid), sae_settings(ssid, password))
        self.assertTrue(nd.saved[ssid].sae)
        (self.dir / "keyfiles" / f"{ssid}.nmconnection").unlink()

  def test_wpa_psk_keyfile_is_upstream(self):
    for i, password in enumerate(PASSWORDS):
      ssid = f"Home{i}"
      self.keyfile(ssid, nm_keyfile(ssid, password.replace("\\", "\\\\").replace(" ", "\\s"), "wpa-psk"))
    self.keyfile("Hidden", nm_keyfile("Hidden", "password123", "wpa-psk", hidden=True))
    self.keyfile("Open", nm_keyfile("Open", None))
    for auth_alg in ("OPEN SHARED LEAP SAE", "OPEN SHARED LEAP"):
      with self.subTest(auth_alg=auth_alg):
        ctrl = FakeCtrl(auth_alg)
        nd = self.start(ctrl)
        for i, password in enumerate(PASSWORDS):
          self.assertEqual(self.saved_settings(nd, ctrl, f"Home{i}"), upstream_settings(f"Home{i}", password))
        self.assertEqual(self.saved_settings(nd, ctrl, "Hidden"), upstream_settings("Hidden", "password123", True))
        self.assertEqual(self.saved_settings(nd, ctrl, "Open"), upstream_settings("Open", ""))
        self.assertFalse(any(s.sae for s in nd.saved.values()))
        self.assertNotIn("GET_CAPABILITY auth_alg", ctrl.sent)  # nobody needed to ask

  def test_without_sae_support_sae_keyfile_is_upstream(self):
    self.keyfile("Home", nm_keyfile("Home", "password123", "sae"))
    self.keyfile("Hidden", nm_keyfile("Hidden", "password123", "sae", hidden=True))
    for auth_alg in ("OPEN SHARED LEAP", "FAIL", "", OSError("gone")):
      with self.subTest(auth_alg=auth_alg):
        ctrl = FakeCtrl(auth_alg)
        if isinstance(auth_alg, OSError):
          with self.assertRaises(OSError):  # step() starts over, as with any request
            self.start(ctrl)
          continue
        nd = self.start(ctrl)
        self.assertEqual(self.saved_settings(nd, ctrl, "Home"), upstream_settings("Home", "password123"))
        self.assertEqual(self.saved_settings(nd, ctrl, "Hidden"), upstream_settings("Hidden", "password123", True))
        self.assertFalse(nd.saved["Home"].sae)

  def test_damaged_sae_keyfiles_are_skipped_as_upstream(self):
    for name, password in (("Short", "12345"), ("Long", "x" * 70)):
      self.keyfile(name, nm_keyfile(name, password, "sae"))
    self.keyfile("NoPsk", nm_keyfile("NoPsk", "x", "sae").replace("psk=x\n", "psk-flags=1\n"))
    self.keyfile("Owe", nm_keyfile("Owe", "x", "owe").replace("psk=x\n", ""))
    nd = self.start(FakeCtrl())
    self.assertEqual(nd.saved, {})


class TestConnect(NetworkdCase):
  def connect(self, ctrl: FakeCtrl, flags: list[str], ssid: str = "Home", password: str = "password123", hidden: bool = False):
    nd = make_networkd(ctrl)
    nd.networks = [(str(i), "-50", f, ssid) for i, f in enumerate(flags)] + [("9", "-40", SAE_ONLY, "Neighbor")]
    nd.do_connect(ssid, password, hidden)
    return nd

  def test_wpa3_only_joins_with_sae_and_saves_sae(self):
    for flags in ([SAE_ONLY], ["[WPA2-SAE+FT/SAE-CCMP][ESS]", "[WPA2-FT/SAE-CCMP][ESS]"], ["[WPA2-SAE+FT/PSK-CCMP][ESS]"]):
      with self.subTest(flags=flags):
        ctrl = FakeCtrl()
        nd = self.connect(ctrl, flags)
        attempt = nd.attempt
        self.assertTrue(attempt.sae)
        self.assertEqual(ctrl.settings(attempt.nid), {"id_str": '"0"', **sae_settings("Home", "password123")})
        self.assertEqual(attempt.cp["wifi-security"]["key-mgmt"], "sae")
        # joined: saved as NetworkManager would, and the next start uses SAE again
        nd.ip = "192.168.1.5"
        nd.joined(attempt)
        self.assertTrue(nd.saved["Home"].sae)
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(nd.saved["Home"].path)
        self.assertEqual(dict(cp["wifi-security"]), {"key-mgmt": "sae", "psk": "password123"})
        ctrl2 = FakeCtrl()
        restarted = self.start(ctrl2)
        self.assertEqual(self.saved_settings(restarted, ctrl2, "Home"), sae_settings("Home", "password123"))
        Path(nd.saved["Home"].path).unlink()

  def test_others_join_as_upstream(self):
    for flags, hidden, auth_alg in (([TRANSITION], False, "OPEN SHARED LEAP SAE"),  # mixed APs stay WPA-PSK
                                    ([SAE_ONLY, WPA2], False, "OPEN SHARED LEAP SAE"),  # one network, two kinds of access points
                                    ([SAE_ONLY], True, "OPEN SHARED LEAP SAE"),  # hidden stays WPA-PSK
                                    ([], True, "OPEN SHARED LEAP SAE"),
                                    ([], False, "OPEN SHARED LEAP SAE"),  # not in the last scan
                                    ([WPA2], False, "OPEN SHARED LEAP SAE"),
                                    ([SAE_ONLY], False, "OPEN SHARED LEAP"),  # no SAE support
                                    ([SAE_ONLY], False, "FAIL")):
      with self.subTest(flags=flags, hidden=hidden, auth_alg=auth_alg):
        ctrl = FakeCtrl(auth_alg)
        nd = self.connect(ctrl, flags, hidden=hidden)
        self.assertFalse(nd.attempt.sae)
        self.assertEqual(ctrl.settings(nd.attempt.nid), {"id_str": '"0"', **upstream_settings("Home", "password123", hidden)})
        self.assertEqual(nd.attempt.cp["wifi-security"]["key-mgmt"], "wpa-psk")
        self.assertEqual([c for c in ctrl.sent if c != "GET_CAPABILITY auth_alg"],
                         ["ADD_NETWORK", *(f"SET_NETWORK 0 {k} {v}" for k, v in {"id_str": '"0"', **upstream_settings("Home", "password123", hidden)}.items()),
                          "PING", "SELECT_NETWORK 0"])
    ctrl = FakeCtrl()
    nd = self.connect(ctrl, [SAE_ONLY], password="")  # an open network of that name
    self.assertEqual(ctrl.settings(nd.attempt.nid), {"id_str": '"0"', **upstream_settings("Home", "")})

  def test_capability_is_asked_once_per_wpa_supplicant(self):
    ctrl = FakeCtrl()
    nd = self.connect(ctrl, [SAE_ONLY])
    nd.do_connect("Home", "password123", False)
    self.assertEqual(ctrl.sent.count("GET_CAPABILITY auth_alg"), 1)
    with mock.patch.object(networkd, "run", return_value=True), mock.patch.object(networkd, "flush"):
      nd.reset(networkd.IFACE)
    nd.ctrl, nd.running, nd.networks = ctrl, True, [("0", "-50", SAE_ONLY, "Home")]
    nd.do_connect("Home", "password123", False)
    self.assertEqual(ctrl.sent.count("GET_CAPABILITY auth_alg"), 2)
    ctrl = FakeCtrl("FAIL")
    nd = self.connect(ctrl, [SAE_ONLY])
    ctrl.auth_alg = "OPEN SAE"
    nd.do_connect("Home", "password123", False)
    self.assertTrue(nd.attempt.sae)  # a failed reply wasn't kept


class TestWrongPassword(NetworkdCase):
  """wpa_supplicant never says WRONG_KEY for SAE. Its other failures have to ask for the password the same way"""
  NOW = 1000.

  def attempt(self, flags: str, saved: bool, auth_alg: str) -> tuple[networkd.Networkd, FakeCtrl]:
    ctrl = FakeCtrl(auth_alg)
    with mock.patch.object(networkd.time, "monotonic", return_value=self.NOW):
      if saved:  # as the fork saved it: SAE for WPA3-only networks
        self.keyfile("Home", nm_keyfile("Home", "password123", "sae" if flags == SAE_ONLY else "wpa-psk"))
        nd = self.start(ctrl)
        nd.do_activate("Home")
      else:
        nd = make_networkd(ctrl)
        nd.networks = [("0", "-50", flags, "Home")]
        nd.do_connect("Home", "password123", False)
    return nd, ctrl

  def outcome(self, flags: str, saved: bool, events: list[str], late: bool = False, auth_alg: str = "OPEN SHARED LEAP SAE",
              states: tuple[str, ...] = ("SCANNING",)) -> str | None:
    """The wrong_password networkd tells the UI, or None while it still tries. states: the wpa_state at each look, with " id=" for
    another network's. The events come with the last look. DHCP never gives an address"""
    nd, ctrl = self.attempt(flags, saved, auth_alg)
    nid = nd.attempt.nid
    with mock.patch.object(networkd, "Dhcp") as dhcp:
      dhcp.return_value.bound, dhcp.return_value.expires = "", float("inf")
      for i, look in enumerate(states):
        state, _, other = look.partition(" id=")
        ctrl.state = {"wpa_state": state}
        if state in ("ASSOCIATED", "4WAY_HANDSHAKE", "GROUP_HANDSHAKE", "COMPLETED"):  # STATUS has the network from then on
          ctrl.state |= {"bssid": "00:11:22:33:44:55", "ssid": "Other" if other else "Home", "id": other or str(nid), "mode": "station"}
        last = i == len(states) - 1
        ctrl.unread = [e.format(nid=nid) for e in events] if last else []
        with mock.patch.object(networkd.time, "monotonic", return_value=self.NOW + i + (networkd.CONNECT_TIMEOUT + 1 if late and last else 1)):
          nd.wifi()
    return None if nd.attempt is not None else nd.wrong_password

  REJECT = "CTRL-EVENT-AUTH-REJECT 00:11:22:33:44:55 auth_type=3 auth_transaction=2 status_code=15"
  REJECT_COMMIT = "CTRL-EVENT-AUTH-REJECT 00:11:22:33:44:55 auth_type=3 auth_transaction=1 status_code=1"
  WRONG_KEY = 'CTRL-EVENT-SSID-TEMP-DISABLED id={nid} ssid="Home" auth_failures=1 duration=10 reason=WRONG_KEY'
  CONN_FAILED = 'CTRL-EVENT-SSID-TEMP-DISABLED id={nid} ssid="Home" auth_failures=1 duration=10 reason=CONN_FAILED'
  OTHER_CONN_FAILED = 'CTRL-EVENT-SSID-TEMP-DISABLED id=77 ssid="Other" auth_failures=1 duration=10 reason=CONN_FAILED'
  CONNECTED = "CTRL-EVENT-CONNECTED - Connection to 00:11:22:33:44:55 completed [id={nid} id_str=0]"

  def test_new_wpa3_network(self):
    for events, late, expected in (([self.REJECT], False, "Home"), ([self.WRONG_KEY], False, "Home"), ([self.CONN_FAILED], False, "Home"),
                                   ([], True, "Home"), ([self.REJECT_COMMIT], False, None), ([self.OTHER_CONN_FAILED], False, None),
                                   ([], False, None)):
      with self.subTest(events=events, late=late):
        self.assertEqual(self.outcome(SAE_ONLY, False, events, late), expected)

  def test_new_wpa3_network_that_associated(self):
    """Past SAE the password was right. What fails after that, DHCP say, is told as upstream does"""
    for states, events, late, expected in ((("COMPLETED",), [], True, ""),  # associated, but no address in time
                                           (("COMPLETED", "COMPLETED"), [], True, ""),
                                           (("ASSOCIATED", "DISCONNECTED"), [], True, ""),
                                           (("COMPLETED", "SCANNING"), [self.CONN_FAILED], False, None),
                                           (("4WAY_HANDSHAKE", "SCANNING"), [self.CONN_FAILED], False, None),
                                           (("GROUP_HANDSHAKE", "DISCONNECTED"), [self.CONN_FAILED], False, None),
                                           (("SCANNING",), [self.CONNECTED, self.CONN_FAILED], False, None),  # between two looks
                                           (("COMPLETED", "SCANNING"), [self.REJECT], False, "Home"),  # refused after all
                                           # never associated: still the wrong password
                                           (("AUTHENTICATING", "ASSOCIATING", "SCANNING"), [self.CONN_FAILED], False, "Home"),
                                           (("AUTHENTICATING", "ASSOCIATING"), [], True, "Home"),
                                           (("COMPLETED id=77", "SCANNING"), [self.CONN_FAILED], False, "Home"),  # another network
                                           (("SCANNING",), [self.CONNECTED.replace("{nid}", "77"), self.CONN_FAILED], False, "Home")):
      with self.subTest(states=states, events=events, late=late):
        self.assertEqual(self.outcome(SAE_ONLY, False, events, late, states=states), expected)

  def test_saved_wpa3_network(self):
    for events, late, expected in (([self.REJECT], False, "Home"), ([self.WRONG_KEY], False, "Home"), ([self.CONN_FAILED], False, None),
                                   ([], True, ""), ([], False, None)):
      with self.subTest(events=events, late=late):
        self.assertEqual(self.outcome(SAE_ONLY, True, events, late), expected)

  def test_wpa_psk_is_upstream(self):
    for flags, auth_alg in ((WPA2, "OPEN SHARED LEAP SAE"), (TRANSITION, "OPEN SHARED LEAP SAE"), (SAE_ONLY, "OPEN SHARED LEAP")):
      for saved in (False, True):
        for events, late, expected in (([self.WRONG_KEY], False, "Home"), ([self.REJECT], False, None), ([self.CONN_FAILED], False, None),
                                       ([], True, ""), ([], False, None)):
          with self.subTest(flags=flags, auth_alg=auth_alg, saved=saved, events=events, late=late):
            self.assertEqual(self.outcome(flags, saved, events, late, auth_alg), expected)  # a saved SAE one without support too
        for states, events, late, expected in ((("COMPLETED",), [], True, ""), (("COMPLETED", "SCANNING"), [self.CONN_FAILED], False, None)):
          with self.subTest(flags=flags, auth_alg=auth_alg, saved=saved, states=states, events=events, late=late):
            self.assertEqual(self.outcome(flags, saved, events, late, auth_alg, states), expected)


class TestFallback(NetworkdCase):
  """The fork's wpa_supplicant fails, so networkd unbinds it and goes on with the stock one"""
  def setUp(self):
    super().setUp()
    self.sbin = self.dir / "usr/sbin"
    self.sbin.mkdir(parents=True)
    self.binary = self.sbin / "wpa_supplicant"
    self.binary.write_bytes(b"\x7fELF the fork's wpa_supplicant")
    self.digest = hashlib.sha256(self.binary.read_bytes()).hexdigest()
    self.mountinfo = self.dir / "mountinfo"
    self.other_mounts = b""
    self.mount(True)
    self.failed = self.dir / "wpa3_supplicant_failed"
    for patcher in (mock.patch.object(networkd, "SUPPLICANT", str(self.binary)), mock.patch.object(networkd, "MOUNTINFO", str(self.mountinfo)),
                    mock.patch.object(networkd, "SUPPLICANT_FAILED", str(self.failed)),
                    mock.patch.object(networkd.shutil, "which", side_effect=lambda name: str(self.binary) if name == "wpa_supplicant" else None)):
      patcher.start()
      self.addCleanup(patcher.stop)

  def mount(self, bound: bool):
    lines = ["22 1 179:13 / / ro,relatime shared:1 - ext4 /dev/sde13 ro",
             "25 22 179:12 / /data rw,noatime shared:4 - ext4 /dev/sda12 rw",
             "40 25 0:30 / /data/safe_staging/merged rw - overlay overlay rw"]
    if bound:
      lines.append(f"53 22 179:12 /openpilot/wpa3/wpa_supplicant {os.path.realpath(self.binary)} rw,noatime shared:4 - ext4 /dev/sda12 rw")
    self.mountinfo.write_bytes(("\n".join(lines) + "\n").encode() + self.other_mounts)

  def test_bound_supplicant(self):
    self.assertEqual(networkd.bound_supplicant(), self.digest)
    self.mount(False)
    self.assertIsNone(networkd.bound_supplicant())
    self.mount(True)
    with mock.patch.object(networkd.shutil, "which", return_value="/usr/local/sbin/wpa_supplicant"):  # PATH finds another one
      self.assertIsNone(networkd.bound_supplicant())
    with mock.patch.object(networkd.shutil, "which", return_value=None):
      self.assertIsNone(networkd.bound_supplicant())
    self.mountinfo.write_text(f"53 22 179:12 /x {os.path.realpath(self.binary)}.old rw - ext4 /dev/sda12 rw\n")
    self.assertIsNone(networkd.bound_supplicant())

  def test_mount_points_that_arent_utf8(self):
    """The kernel doesn't escape them in mountinfo (only space, tab, newline and backslash): they mustn't stop networkd"""
    self.other_mounts = b"61 25 0:52 / /data/media/\xff\xfe\x80 rw,relatime shared:9 - vfat /dev/sdb1 rw\n"
    no_socket = FileNotFoundError(2, "No such file or directory")
    for bound in (False, True):
      with self.subTest(bound=bound):
        self.mount(bound)
        self.assertEqual(networkd.bound_supplicant(), self.digest if bound else None)
        nd = make_networkd(FakeCtrl())
        nd.running = False
        calls = [c for at in (100., 102., 104.) for c in self.step(nd, at, False, no_socket)]  # and step() went on each time
        self.assertEqual(calls.count(("umount", "-l", str(self.binary))), int(bound))
        self.assertIsNone(networkd.bound_supplicant())
        self.assertEqual(nd.unbound, self.digest if bound else None)
        self.assertEqual(nd.failures, [] if bound else [100., 102., 104.])

  def supplicant_fails(self, nd: networkd.Networkd, at: float, alive: bool = False, unmount: tuple[bool, bool] = (True, True)):
    """It started, then failed. unmount: what umount returns, and if the bind is gone then"""
    calls = []

    def run(*cmd, may_fail=False):
      calls.append(cmd)
      if cmd == ("umount", "-l", str(self.binary)):
        if unmount[1]:
          self.mount(False)
        return unmount[0]
      return alive if cmd[0] == "pgrep" else True

    nd.supplicant_started = True
    with mock.patch.object(networkd, "run", side_effect=run), mock.patch.object(networkd.time, "monotonic", return_value=at):
      nd.supplicant_failed()
    return calls

  def stock_up(self, nd: networkd.Networkd, at: float):
    """The stock one started more than SUPPLICANT_UP s before at, and answers"""
    nd.supplicant_started, nd.started_at = True, at - networkd.SUPPLICANT_UP - 1
    with mock.patch.object(networkd.time, "monotonic", return_value=at):
      nd.supplicant_up()

  def step(self, nd: networkd.Networkd, at: float, supplicant: bool | OSError = True, ctrl: FakeCtrl | OSError | None = None,
           alive: bool = False, flags: str | OSError = "0x1003", ifaces: tuple = ((3, networkd.IFACE),)):
    """One step with wlan0 there. supplicant: what "wpa_supplicant -B" does, ctrl: what connecting to it gives, alive: what pgrep says"""
    calls = []

    def run(*cmd, may_fail=False):
      calls.append(cmd)
      if cmd[0] == "wpa_supplicant":
        if isinstance(supplicant, OSError):
          raise supplicant
        return supplicant
      if cmd == ("umount", "-l", str(self.binary)):
        self.mount(False)
      return alive if cmd[0] == "pgrep" else True

    def read_flags():
      if isinstance(flags, OSError):
        raise flags
      return flags

    server, other = socket.socketpair()
    self.addCleanup(server.close)
    self.addCleanup(other.close)
    nd.server = server
    path = networkd.Path
    with mock.patch.object(networkd, "run", side_effect=run), mock.patch.object(networkd.time, "monotonic", return_value=at), \
         mock.patch.object(networkd, "WpaCtrl", side_effect=ctrl if isinstance(ctrl, OSError) else lambda: ctrl or FakeCtrl()), \
         mock.patch.object(networkd.socket, "if_nameindex", return_value=list(ifaces)), \
         mock.patch.object(networkd, "Path", side_effect=lambda p: types.SimpleNamespace(read_text=read_flags) if p.endswith("/flags") else path(p)), \
         mock.patch.object(networkd.select, "select", return_value=([], [], [])) as select:
      nd.step()
    self.assertTrue(select.called)  # it went on
    return calls

  def test_three_failures_unbind_and_wait_for_the_stock_one(self):
    self.failed.write_text("older-hash start\n")
    nd = make_networkd(FakeCtrl())
    self.assertEqual(self.supplicant_fails(nd, 100.), [("pgrep", "-x", "wpa_supplicant")])
    self.assertEqual(self.supplicant_fails(nd, 110.), [("pgrep", "-x", "wpa_supplicant")])
    self.assertEqual(self.supplicant_fails(nd, 120.), [("pgrep", "-x", "wpa_supplicant"), ("umount", "-l", str(self.binary))])
    self.assertEqual(self.failed.read_text(), "older-hash start\n")  # not yet
    self.assertEqual(nd.unbound, self.digest)
    self.assertIsNone(networkd.bound_supplicant())
    self.assertEqual(nd.failures, [])
    self.stock_up(nd, 160.)
    self.assertEqual(self.failed.read_text(), f"older-hash start\n{self.digest} networkd\n")
    self.assertIsNone(nd.unbound)
    for at in (170., 171., 172., 173.):  # the stock one fails later: nothing more to do
      self.assertEqual(self.supplicant_fails(nd, at), [("pgrep", "-x", "wpa_supplicant")])
    self.stock_up(nd, 300.)
    self.assertEqual(self.failed.read_text(), f"older-hash start\n{self.digest} networkd\n")

  def test_slow_or_living_failures_keep_it(self):
    nd = make_networkd(FakeCtrl())
    for at in (100., 140., 180., 220., 260.):  # more than a minute between every third
      self.supplicant_fails(nd, at)
    for at in (300., 301., 302.):
      self.supplicant_fails(nd, at, alive=True)  # a timeout while it still runs
    self.assertEqual(networkd.bound_supplicant(), self.digest)
    self.assertFalse(self.failed.exists())

  def test_stock_is_never_unbound(self):
    self.mount(False)
    nd = make_networkd(FakeCtrl())
    for at in range(10):
      self.assertNotIn(("umount", "-l", str(self.binary)), self.supplicant_fails(nd, float(at)))
    self.assertFalse(self.failed.exists())
    self.assertLessEqual(len(nd.failures), 10)

  def test_full_data_still_unbinds(self):
    self.failed.mkdir()  # can't be written
    nd = make_networkd(FakeCtrl())
    calls = [c for at in (1., 2., 3.) for c in self.supplicant_fails(nd, at)]
    self.assertIn(("umount", "-l", str(self.binary)), calls)
    with self.assertLogs("networkd", "WARNING") as logs:
      self.stock_up(nd, 100.)
    self.assertIn("couldn't record the failed wpa_supplicant", "\n".join(logs.output))
    self.assertIsNone(nd.unbound)

  def test_failed_unmount_records_nothing(self):
    for returns in (False, True):  # umount fails, or there's another bind under it
      with self.subTest(returns=returns):
        self.mount(True)
        nd = make_networkd(FakeCtrl())
        with self.assertLogs("networkd", "WARNING") as logs:
          calls = [c for at in (1., 2., 3.) for c in self.supplicant_fails(nd, at, unmount=(returns, False))]
        self.assertIn(("umount", "-l", str(self.binary)), calls)
        self.assertIn(f"couldn't unbind the failed wpa_supplicant {self.digest}", "\n".join(logs.output))
        self.assertFalse(self.failed.exists())
        self.assertEqual(networkd.bound_supplicant(), self.digest)
        self.assertEqual(nd.failures, [])
        self.assertIsNone(nd.unbound)
        for at in (4., 5., 6.):  # three more try again
          self.supplicant_fails(nd, at)
        self.assertEqual(nd.unbound, self.digest)
        self.stock_up(nd, 100.)
        self.assertEqual(self.failed.read_text(), f"{self.digest} networkd\n")
        self.failed.unlink()

  def test_only_its_own_failures_count(self):
    """Counted: "wpa_supplicant -B" fails or can't be run, or it's gone after it started. Nothing else"""
    bad_reply = FakeCtrl()
    bad_reply.replies["ENABLE_NETWORK all"] = "FAIL"
    no_socket = FileNotFoundError(2, "No such file or directory")
    cases = (("the conf can't be written", False, True, None, False, False),  # (why, conf written, -B, connecting, pgrep, counted)
             ("it fails", True, False, no_socket, False, True),
             ("it can't be run", True, OSError(8, "Exec format error"), None, False, True),
             ("it's gone after it started", True, True, ConnectionRefusedError(111, "refused"), False, True),
             ("it hangs", True, True, TimeoutError("timed out"), True, False),
             ("it fails, but an old one still runs", True, False, no_socket, True, False),
             ("a bad reply", True, True, bad_reply, False, False))
    for i, (why, conf, supplicant, ctrl, alive, counted) in enumerate(cases):
      with self.subTest(why=why):
        run_dir = self.dir / f"run{i}"
        run_dir.mkdir()
        if not conf:
          (run_dir / "wpa_supplicant.conf").mkdir()  # as for a full /run: an OSError
        nd = make_networkd(FakeCtrl())
        nd.running = False
        with mock.patch.object(networkd, "RUN", run_dir):
          calls = self.step(nd, 100., supplicant, ctrl, alive)
        self.assertEqual(any(c[0] == "wpa_supplicant" for c in calls), conf)
        self.assertEqual(("pgrep", "-x", "wpa_supplicant") in calls, conf and why != "a bad reply")
        self.assertEqual(nd.failures, [100.] if counted else [])
        self.assertFalse(nd.running)

  def test_three_failed_starts_go_back_to_stock(self):
    """The fork's fails and the stock one runs: one record, once the stock one has answered for SUPPLICANT_UP s"""
    nd = make_networkd(FakeCtrl())
    nd.running = False
    no_socket = FileNotFoundError(2, "No such file or directory")
    with mock.patch.object(networkd, "RUN", self.dir / "gone"):  # the conf can't be written: never counted
      calls = [c for at in (100., 102., 104., 106.) for c in self.step(nd, at, False, no_socket)]
    self.assertFalse(any(c[0] in ("wpa_supplicant", "pgrep", "umount") for c in calls))
    self.assertEqual(nd.failures, [])
    calls = [c for at in (110., 112., 114.) for c in self.step(nd, at, False, no_socket)]
    self.assertIsNone(networkd.bound_supplicant())
    self.assertFalse(self.failed.exists())  # not before the stock one runs
    ctrl = FakeCtrl()
    calls += self.step(nd, 118., ctrl=ctrl)  # the stock one starts
    for at in (120., 130., 140., 148.):
      calls += self.step(nd, at)
    self.assertTrue(nd.running)
    self.assertFalse(self.failed.exists())
    calls += self.step(nd, 148.5)
    self.assertEqual(self.failed.read_text(), f"{self.digest} networkd\n")
    for at in (150., 200.):  # once
      calls += self.step(nd, at)
    ctrl.replies["STATUS"] = ConnectionRefusedError(111, "refused")  # and if the stock one fails later
    for at in (210., 212., 214., 216.):
      calls += self.step(nd, at, False, no_socket)
    self.assertEqual(self.failed.read_text(), f"{self.digest} networkd\n")
    self.assertEqual(calls.count(("umount", "-l", str(self.binary))), 1)

  def test_outage_records_nothing(self):
    """Wi-Fi fails with the stock one too after the unbind, as in an outage: no record, and the fork's stays unbound until the next boot"""
    no_socket = FileNotFoundError(2, "No such file or directory")
    bad_reply = FakeCtrl()
    bad_reply.replies["ENABLE_NETWORK all"] = "FAIL"
    cases = (("it fails", {"supplicant": False, "ctrl": no_socket}), ("it's gone after it started", {"ctrl": ConnectionRefusedError(111, "refused")}),
             ("it hangs", {"ctrl": TimeoutError("timed out"), "alive": True}), ("a bad reply", {"ctrl": bad_reply}),
             ("the conf can't be written", {}), ("wlan0 goes away", {"ifaces": ()}))
    for how, stock in cases:
      with self.subTest(how=how):
        self.mount(True)
        nd = make_networkd(FakeCtrl())
        nd.running = False
        calls = [c for at in (100., 102., 104.) for c in self.step(nd, at, False, no_socket)]
        self.assertEqual(nd.unbound, self.digest)
        with self.assertLogs("networkd", "WARNING") as logs, mock.patch.object(networkd, "RUN", self.dir / ("gone" if how.startswith("the conf") else "run")):
          calls += self.step(nd, 106., **stock)  # the stock one
        self.assertIn(f"Wi-Fi fails with the stock wpa_supplicant too, so {self.digest} isn't recorded", "\n".join(logs.output))
        self.assertIsNone(nd.unbound)
        for at in (108., 120., 140., 160., 200.):  # then it runs
          calls += self.step(nd, at)
        self.assertTrue(nd.running)
        self.assertEqual(calls.count(("umount", "-l", str(self.binary))), 1)
        self.assertFalse(self.failed.exists())
        self.assertIsNone(networkd.bound_supplicant())

  def test_gone_later_counts_once(self):
    ctrl = FakeCtrl()
    nd = make_networkd(FakeCtrl())
    nd.running = False
    self.step(nd, 100., ctrl=ctrl)
    self.assertTrue(nd.running)
    self.step(nd, 150.)
    ctrl.replies["STATUS"] = ConnectionRefusedError(111, "refused")  # it died
    self.step(nd, 200.)
    self.assertEqual(nd.failures, [200.])
    self.assertFalse(nd.running)
    calls = self.step(nd, 200.5, flags=OSError(19, "No such device"))  # something else, before the next start
    self.assertNotIn(("pgrep", "-x", "wpa_supplicant"), calls)
    self.assertEqual(nd.failures, [200.])

  def test_fallback_errors_dont_stop_networkd(self):
    nd = make_networkd(FakeCtrl())
    nd.running = False
    with mock.patch.object(nd, "supplicant_failed", side_effect=OSError(5, "Input/output error")) as failed, \
         mock.patch.object(nd, "publish") as publish, self.assertLogs("networkd", "WARNING") as logs:
      self.step(nd, 100., False, FileNotFoundError(2, "No such file or directory"))
    self.assertTrue(failed.called)
    self.assertTrue(publish.called)
    self.assertIn("wpa_supplicant fallback: OSError(5, 'Input/output error')", "\n".join(logs.output))
    self.assertFalse(nd.running)


if __name__ == "__main__":
  unittest.main()
