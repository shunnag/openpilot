# Candidate pins

Pins that are not live. Nothing reads this directory except `follow/rerun_offline.py --pin` and the tests; the
nightly runner, `pins.py` and `follow_publish.py` only read `agnos/pins.json` and the follow state.

## agnos-21-runit.json

The manual pin for AGNOS 21 as comma released it to `nightly` (271fb794f) and `nightly-chestnut` (9b82c6cd6) on
2026-12-31: system `d47194b1…` (agnos-builder `b96a418af`), comma's boot `debb1525…`, `agnos.py` `49dde6cc…`.
It is the WPA3-only first step (owner decision D3): Wi-Fi first, the APN-auth modem work after it.

Status: WPA3 boot built 2027-01-01, not device-tested, release `agnos-21-wpa3.9` not created; not in
`agnos/pins.json`.

- `tag` `wpa3.sae=9`, `release_tag` `agnos-21-wpa3.9` (planned; the release does not exist yet);
- `derived_from`: comma's boot and system above, the five other partitions of the 21 manifest (unchanged since 20.7),
  `agnos_py_blob` `49dde6cc…` and `agnos_py_blobs_reviewed` `[8e6ec119…]` (the blob of open openpilot #39779);
- `init: "runit"` and `service_frame_sha256` `59a9372e…` from the v3 probe
  (`scripts/fixtures/agnos21-system-probe-v3-d47194b1.json`);
- `networkd`: the override of the e78b911a basis, unchanged (`userspace/networkd/agnos-21-c0cc69819/networkd.py`,
  `8b923714…` = reviewed stock `67609fc7…` + `networkd.patch`): d47194b1 has the same stock `networkd.py`, service line
  and frame;
- `modem`: `{"override": "none", …}` with stock `modem.py` `6c999eac…` and its service line: no `wpa3/modem.py`, no
  APN-auth UI, no modem launcher on AGNOS 21 for now;
- `wpa_supplicant`: the 20.8 override (`139be31d…`), built for the stock `b0f1c8ee…` that d47194b1 still ships;
- `boot`: the WPA3 boot built 2027-01-01 for comma's kernel, agnos-kernel-sdm845 `32f54e70` (the gitlink of
  agnos-builder `b96a418af`), with 0001/0002 (`CONFIG_WLAN_FEATURE_SAE=y` is the only config change). It is comma's
  header, DTB chain and cmdline with ` wpa3.sae=9` appended, in the form of the 20.8 pin:
  - `hash` = `hash_raw` = `ce99f5aadc8c8830ee258da5302ef953c6adc4998a0631f8973fb695ffd4ca46`;
  - `size` 41,211,904, the size of comma's boot;
  - `ondevice_hash` `b0da07bafdb9579e0b86ac4419ff0df0f6eeaef8b9e0f51416eab3199577552b` (`bootimg.ondevice_hash`);
  - `url`: the asset `boot-ce99f5aa….img.xz` of the release `agnos-21-wpa3.9`, which does not exist yet. The asset is
    `xz -9 -c` of the image (XZ Utils 5.8.5, the command that made the 20.8 asset): sha256
    `220b463dc649f522c1f637616b138a3c65f9dff9664f07d34912fa8818587e21`, 11,075,860 bytes. The pin does not record it;
    G4 checks the decompressed hash and size;
  - `uname -v` `#2 SMP PREEMPT Thu Dec 31 17:44:17 UTC 2026`, banner `wpa3ci@docker`; the ikconfig (the content of
    `/proc/config.gz`) has sha256 `2b0af1044c961b0136ab71a0356c7ccd6722b2c4b73494c466764560c68abdb5`.

  Before that build the boot was a placeholder (every boot hash `0` × 64, `compose.PLACEHOLDER_SHA256`). `pins.py` and
  `compose.load_pin` still hold such a pin (`the WPA3 boot is a placeholder (not built yet)`), and the tests keep that
  covered with `test_agnos21_final.placeholder_pin()`.

`scripts/fixtures/agnos-21-wpa3.9-fixture-boot.json` is the same pin with a test-only boot (the hash of a fixed
text, not an image; `test_agnos21_final.TestCandidate` checks that only `boot` differs). It lets
`rerun_offline.py` run every other gate; G4 is skipped there, and a real publish would fail G4 on it.

Check it:

    python3 follow/rerun_offline.py --repo <git dir with 271fb794f> \
      --upstream 271fb794ffc04900da0abdc0d11729b0d0642394 \
      --probe scripts/fixtures/agnos21-system-probe-v3-d47194b1.json \
      --branch nightly --pin follow/candidates/agnos-21-runit.json --out <empty scratch dir>

and the same for `9b82c6cd647b1ff501087a221f488f5b83fd2a18` with `--branch nightly-chestnut`. `--repo` must hold the
upstream commit with its blobs: fetch it with `--depth 1` into a repository that has its blobs (a
`--filter=blob:none` partial clone has none, and `GIT_NO_LAZY_FETCH=1` keeps it from fetching them).
`rerun_offline.py` first checks that it can read the commit's `agnos.json` and `wifi_manager.py`, and exits
non-zero with that hint if not. Every mode must end in
`=> would publish`, with `G5: OK: UI patch ui-wpa3-agnos-networkd.patch applies cleanly`,
`G5: OK: tethering patch not needed (AGNOS networkd and its iptables rules add the NAT)`,
`G5: SKIP: APN-auth UI left out: AGNOS 21 pins no modem override` and `G10: OK: AGNOS 21 image runs runit`. The
fixture twin (`--pin scripts/fixtures/agnos-21-wpa3.9-fixture-boot.json`) gives the same verdicts and gate lines; only
the composed commit and its WPA3-Inputs differ, through the boot entry. G4 is skipped offline. Until the release holds the
asset above, a real publish would fail G4 on the candidate too. The tool exits 0 whatever the verdicts, so read the
`=>` lines.

Device checks on a comma four, all required before the `"21"` object may go into `agnos/pins.json` (the full plan is
written separately):

- `id comma` shows `netdev`;
- a WPA3-only network row is enabled and joins, from both the mici UI and the big UI;
- the row goes back to unsupported after `/data/wpa3_networkd_off` or a forced revert;
- killing the override networkd while it is wanted up logs the stock `exited:` line first and the WPA3 lines last,
  and stock networkd runs afterwards;
- hotspot clients reach the internet over LTE (AP mode with a client);
- the 20.8 -> 21 update through `updated.py`;
- the fallback when the boot tag is missing;
- kernel: the cmdline has no `androidboot.selinux` and exactly one `wpa3.sae` tag (`wpa3.sae=9`); `uname -v` is the
  built one above; the SHA-256 of the content of `/proc/config.gz` equals the built boot's ikconfig (`2b0af104…`); SAE
  with H2E; WPA2; a sustained transfer; three boots; LTE sanity.

To promote it, after the WPA3 boot passes the device checks above and the release `agnos-21-wpa3.9` holds exactly the
asset above, in one commit:

- check the released asset against the `boot` entry (G4 without `--skip-download` downloads it and checks the
  decompressed hash and size), and add the `"21"` object to `agnos/pins.json`;
- store the probe record of system `d47194b1…` in the follow state (`agnos/auto/system_probe.json`; the probe job does
  this when it sees the system);
- update the tests that assume no live runit pin (`test_agnos21_hold.TestPinSchema.test_existing_pins_leave_init_implied`,
  and `test_agnos21_final.TestCandidate.test_the_wpa3_boot_is_the_built_one`, which asserts the candidate is not live)
  and the ones that read this file (`scripts/test_agnos21_final.py`, `CANDIDATE`): point them at `agnos/pins.json`
  or keep the file;
- run the full test suite.

Kernel follow's K0 then reads this pin (it has the highest `wpa3.sae` tag), so it accepts `49dde6cc…` and `8e6ec119…`.
`compose.py` hashes itself live for runit trees; freeze that digest as `RUNIT_COMPOSE_SHA256` at the next change to
`compose.py` after the first runit build.

The first AGNOS 21 candidate (agnos-builder `f46029dac`, system `61269e0a…`, the 20.8 boot and tag, the 17-hunk modem
override) is kept as a test fixture, `scripts/fixtures/agnos-21-runit-61269e0a.json`; comma never shipped that image.

## agnos-21-runit-apn.json

The same pin with the fork's APN-auth (PAP/CHAP) modem override: `agnos-21-runit.json` with only its `modem` block
replaced (owner decision D3, the modem step after Wi-Fi). `scripts/test_modem_agnos21_6c999eac.py` checks that nothing
else differs.

Status: not device-tested, not in `agnos/pins.json`. The override's review basis and what it changes are in
`follow/PUBLISHING.md` ("The override on stock `6c999eac…`").

- `modem`: `path` `userspace/modem/agnos-21-c0cc69819/modem.py`, `sha256` `6f995add…`, `stock_sha256` `6c999eac…`
  (the stock `modem.py` of `d47194b1…`, the same as in `agnos-21-runit.json`), `patch`
  `userspace/modem/agnos-21-c0cc69819/modem.patch`, `service_line_sha256` `5ae81058…` (the candidate's). The override
  is exactly `follow/reference/agnos21-c0cc69819/modem.py` + `modem.patch`; `compose.py` refuses it otherwise.

Check it with the commands above and `--pin follow/candidates/agnos-21-runit-apn.json`, on `nightly` and
`nightly-chestnut`. Every mode must end in `=> would publish`, with `PIN: OK: pinned 21` and these lines in place of
the candidate's `G5: SKIP` line and its G10 line:

    G5: OK: APN patch apn-auth-nightly-agnos20-nb.patch applies cleanly
    G9: OK: AGNOS 21 APN UI, stdlib modem override wpa3/modem.py 6f995add8 = reviewed stock 6c999eace + modem.patch, and launcher-modem-runit.patch verified
    G10: OK: AGNOS 21 image runs runit (probe v3); launcher-wpa3-runit.patch, launcher-modem-runit.patch for runit; SAE change in wpa3/networkd.py 8b9237140 = reviewed stock 67609fc71 + networkd.patch, launcher row for it, ui-wpa3-agnos-networkd.patch

The composed tree then has `wpa3/modem.py` (100644) equal to the override, `WPA3_MODEM_STOCK_SHA256`,
`WPA3_MODEM_SERVICE_LINE_SHA256` and `WPA3_MODEM_SHA256` filled in `launch_env.sh`, and
`WPA3-APN-Patch: apn-auth-nightly-agnos20-nb.patch applied` in its message. Both launcher shell tests pass on its
`launch_chffrplus.sh`:

    bash scripts/test_wpa3_networkd_override.sh <composed launch_chffrplus.sh> <empty dir>
    bash scripts/test_wpa3_modem_override_runit.sh <composed launch_chffrplus.sh> <empty dir>

The runs of `agnos-21-runit.json` are not changed by this file (the same composed commits as before it was added).

Device checks on a comma four, on top of the candidate's, before this `modem` block may go into `agnos/pins.json`:

- `/run/wpa3_modem_state` is `active 6f995add…` and `/dev/shm/modem` carries `fork_apn_auth`; the APN-auth rows
  are offered and the status page fills;
- data over LTE with authentication off (stock behaviour), with PAP and with CHAP (a network that checks the
  credentials, if one is available);
- no credential in `/var/log/messages`, `/dev/shm/modem` or any process's command line, after a connect, a
  denied registration and a failed write;
- no `/dev/shm/modem_pppd_auth_*` file once `ppp0` has its address, after pppd exits, and after `sv restart modem`;
- turning authentication off reads back protocol 0 with empty strings;
- `/data/wpa3_modem_off` and a forced revert leave stock `modem.py` running, with the APN-auth rows withdrawn.

To promote it, together with the candidate or later, in one commit: put this file's `modem` block into the `"21"`
object of `agnos/pins.json` (the rest of the object is the candidate's); update the tests that read this file
(`scripts/test_modem_agnos21_6c999eac.py`, `APN_CANDIDATE`, whose `TestApnCandidate` asserts it is not live) and
those that expect `G5: SKIP` for a live 21 pin; update the README's AGNOS 21 status, which says AGNOS 21 builds ship no
APN-auth UI and no modem override; run the full test suite.
