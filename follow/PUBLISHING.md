# Follow publication and administration

The owner controls the repository variables `WPA3_FOLLOW_MODE` and
`WPA3_FOLLOW_BRANCHES`. Workflows never set them. Modes are `off`, `dryrun`,
`state`, and `on`; there is no canary or soak. All four policy branches,
including `release-tizi-staging`, are eligible. A nonempty `replay` input,
including `latest`, always forces dryrun. The optional `wpa_reference` run
also remains an artifact-only qualification run.

`state` can commit system probes, tag reservations and attempts and upload
drafts. Only `on` can publish a kernel release or commit its pin. The
`policy.wpa.auto_publish` switch remains false: WPA candidates/test requests
stay in drafts, no rebuilt supplicant is installed or publicly released.
The independent T3 gate accepts only a matching result and log read without
credentials from `shunnag/wpa3-test-results`. A private draft is not visible
to an anonymous poller; this part does not bypass the publication gate to
bootstrap that channel.

`follow_publish.py` verifies artifacts as data; it never executes a build,
an artifact, or an upstream launcher. `follow_git.py` performs the shared
fast-forward transaction: fetch, detached worktree, fresh brakes, pure
`follow_state.apply`, validation, commit, fresh brakes again, committed-diff
allowlist, normal push. A concurrent update is reapplied on a new head, with
three total attempts. Bot identity and run/key/mode trailers identify each
commit. No-op/status-only commits dispatch no nightly run.

The short follow publish job and the admin job share job-level `wpa3-state`
concurrency with `queue: max` and `cancel-in-progress: false`. Builds and probes
are outside that group. Correctness also uses fast-forward pushes and fresh
state, rather than relying on the group alone.

Release publication reserves both tag numbers in a state commit first.
Uploads target drafts exclusively, with `prerelease: true` and
`make_latest: false`. Every asset is downloaded through the API and compared
with `SHA256SUMS` before publication. The runtime immutable-releases endpoint
must report enabled; the published release must report immutable. The image
and revert are then checked through their public URLs before committing the
pin. Both release publication and every state push re-read the current head,
gate version, pause/withdrawal mirrors and follow workflow state; kernel
transitions also enforce K12. Administrative brake operations can still run
while automatic following is paused or disabled.

Published immutable releases are the recovery source. Mutable releases are
never trusted. A previous draft is abandoned, never deleted; retained Actions
build artifacts are downloaded and reverified before reserving fresh numbers.
If those artifacts have expired, the draft is abandoned and the next detection
rebuilds. Held attempts wait seven days unless forced or the gates change;
only K1 holds retry on relevant ref changes. A force request never bypasses
a brake or rate deferral. Consecutive infrastructure errors escalate on the
third attempt for the same stock/gate/ref identity.

The immutable `provenance.json` contains the complete pin template. Two fields
are null in that asset: its own SHA-256 and GitHub's future `published_at`.
`pin_from_provenance` fills exactly those fields from the asset bytes and the
immutable release response. This avoids a self-referential hash and records
the actual server publication time. Recovery produces exactly the same pin.
The release also retains stock bytes and the public signing key so K9/K11
checks do not depend on a still-live commadist stock URL.

Owner-only `follow-admin` actions:

- `mark-tested`: automatic release tag, device (`mici` or `tizi`), note. Source
  identity comes from immutable provenance; tested devices live in the status
  sidecar. This does not republish composed branches.
- `approve`: stock boot hash, `device_tested=yes|no`, note, and device if tested.
  Only an existing risk-hold draft qualifies; integrity holds and missing
  qualification references cannot be waived. It reruns K9/K13 and never builds.
- `revoke`: automatic release tag and reason. It installs the pause issue,
  commits withdrawal and pause, prefixes the release title with `WITHDRAWN`,
  and dispatches nightly with `upstream=published`. If nightly was disabled,
  it is temporarily enabled, the exact returned dispatch run is monitored,
  and the disabled state is restored in `finally` and an `always()` cleanup.
  Dispatch/run/restore failures produce a `revoke-blocked` issue.
- `unpause`: clears git pause and closes pause mirrors; withdrawals remain.
- `retry`: clears the target attempt and dispatches follow. It does not change
  either owner variable or bypass K12, withdrawal or pause.

Part 4b still supplies nightly's `upstream=published` consumer and broader
nightly integration/notices. Until then a real revoke dispatch will fail
loudly after persisting withdrawal/pause, and restore a previously disabled
nightly. The reviewed K4(e)/K7b reference files are also required before an
automatic kernel can be published. Live queueing, GitHub write semantics,
workflow dispatch and draft-to-immutable behavior still require the sandbox
qualification; local tests mock gh/git and make no network requests.

## agnos.py review and launcher forms

G3 requires comma's `openpilot/common/hardware/comma/agnos.py` to be a Git blob
that the pin names: `derived_from.agnos_py_blob`, or one in the optional
`derived_from.agnos_py_blobs_reviewed` list (distinct blob ids, never
`agnos_py_blob` itself; `validate_pin` rejects anything else). The launcher
patches run `agnos.py --verify <manifest>` and only test its exit status, and
the fork's `updated.py` change keeps calling `flash_agnos_update` with the same
arguments. A blob is added only after the complete upstream diff shows that
what the launcher and `updated.py` rely on is unchanged: the
`--verify`/`--swap` arguments, the exit codes, the functions `updated.py`
imports and their arguments, and that `--verify` and `--swap` swap only
to a slot that passes the manifest check. `pins.py` accepts the same blobs
for a `derived` pin and carries them over, with the upstream's blob as
`agnos_py_blob`. Kernel follow's K0 accepts the newest pin's blobs; an
automatic pin records only the blob it was built for. WPA3-Inputs hashes the pin
without this list, so adding a reviewed blob never rebuilds a published commit.
G3's failure message for any other blob is unchanged.

The 20.6 pin lists `124f74efdc465fbd8d2a3a72fe4868ffb7d354e1` from openpilot
620e0d698 (#39508, ruff 0.17.6). Compared with `de0fb24551b3…`, only the
`__main__` block changes: it adds `import sys`, passes
`logging.getLogger("agnos")` instead of the `logging` module as the logger,
and calls `sys.exit` instead of `exit`. The arguments, the exit codes 0 and 1
of `--verify`, the progress lines on stdout and the functions `updated.py`
imports stay the same; log lines on stderr now name `agnos` instead of `root`.
comma's `release-*-staging` at `52b2b6265` still had the old blob, so the 20.6
pin accepts both. Since the 0.11.3 respin (`fedbadc50`, 2026-12-10 JST), comma's
release trees, including openpilot 1.0 (`4cbaf87`), have carried `124f74ef…`.
It matches the 20.8 pin's `derived_from.agnos_py_blob`, so G3's blob check
passes without the reviewed list.

The 20.8 pin lists `129a98e7720309896567101523077cb0fcdb7c23` from openpilot
#39779 ("installer: update AGNOS during install"), reviewed on 2026-12-29
while the PR was still open at head `009509204`. Compared with `124f74ef…`,
`verify_agnos_update` takes a new optional `force_full_check` argument and
passes it to `verify_partition`, which already accepted it. The `--swap` loop
moves from `__main__` into a new function, `flash_and_swap`, which comma's new
Python installer also calls. `flash_and_swap` first hashes every partition of
the target slot in full. If all hashes match the manifest, it swaps without
flashing. Otherwise it runs the original verify, flash and swap loop unchanged.

The command-line arguments, `--verify` and its exit codes 0 and 1, the progress
lines on stdout and the functions `flash_agnos_update`, `get_target_slot_number`
and `swap` are unchanged. #39779 leaves `launch_chffrplus.sh`, `launch_env.sh`,
`updated.py` and the manifest untouched.

With the fork's manifest, the new path applies only when the inactive slot
already holds the WPA3 boot image and comma's other partitions bit for bit
but lacks the system hash marker. An earlier swap cleared the marker and the
bootloader fell back. The retry then swaps again without downloading system.
The launcher still counts each attempt before running `agnos.py`, so the limit
of 3 holds. This adds a path to the flashing flow but keeps what the launcher
and `updated.py` rely on. The review used the diff and a file-backed simulation
of both blobs. It did not include a device test.

openpilot #39485 (2026-11-28) removed the device permission lines (`chgrp` and
`chmod` of the GPU and `/dev/snd` nodes) from `agnos_init`, so no launcher
form applied to nightly. `launcher-wpa3-noperm.patch` is
`launcher-wpa3-snd.patch` with only the three context lines before
`# Check if AGNOS update is required` and two hunk headers changed; the added
and removed lines and the `launch_env.sh` and `updated.py` sections are
byte-identical. Exactly one launcher form must apply. The selections that
existed before keep their frozen composer digests, so the published
release-*-staging commit `be538ea5b` keeps its identity. The noperm form itself
is frozen at 3b86d757b's `7b090469…` (`NOPERM_COMPOSE_SHA256`), so the published
`nightly` and `nightly-chestnut` (`8ca13de41`, `93e23e97a`) keep theirs.

## UI patch forms

`compose.py` registers two NetworkManager forms of the WPA3 UI change in `UI_PATCHES`:
`ui-wpa3.patch`, and `ui-wpa3-worker.patch` for trees with openpilot #39339
(`057e21249f`), where WifiManager runs its requests on one shared worker thread.
Both make the same `wifi_manager.py` and `networkmanager.py` changes (identical
+/- lines). The worker form only puts `import os` and `import socket` around the
new `import queue`, and its connection test runs the queued request instead of
patching `threading.Thread`. Exactly one form must apply or already be applied;
none or several hold at G5, and `--inputs-only` selects the form as well, also
with tethering and APN off. WPA3-Inputs hashes the selected form's name and bytes.
Trees that take `ui-wpa3.patch` keep their frozen composer digest (snd launcher
with a raylib_nb APN form: 5d8835bd7's `007dd695…`), so their commits and
WPA3-Inputs are unchanged. The #39339 forms (this one and
`tethering-nat-worker.patch`) are frozen at fe9cfa498's `e65e8bed…`,
`apn-auth-release-agnos20-nb-expmode.patch` at 47cddaad1's `a5816cef…` and
`launcher-wpa3-noperm.patch` at 3b86d757b's `7b090469…`. With `--apn auto` and no modem
override, the pin uses 0c6660e4f's `ea45c17d…`.
The worker form was run on one comma four on 2026-11-15: the Wi-Fi settings listed networks
and connected.

A third form, `ui-wpa3-networkd.patch`, is registered last, for trees with openpilot #39719
(`9d2c41b2f`), where comma's `networkd.py` replaced NetworkManager and `networkmanager.py` is gone.
It changes `wifi_manager.py` (SAE-only scan results are WPA3 when `GET_CAPABILITY auth_alg` on
`/run/wpa_supplicant/wlan0` lists SAE; only a real reply is cached, for 60 s), `networkd.py` and adds
`openpilot/system/tests/test_networkd_wpa3.py`; these two are in `UI_ALLOWED`. networkd sets
`key_mgmt SAE`, `ieee80211w 2` and the passphrase as a hex `sae_password` for a network that is
SAE-only in the last scan, or saved with `key-mgmt=sae`; hidden and mixed WPA2/WPA3 networks keep
upstream's WPA-PSK settings. New SAE networks are saved with `key-mgmt=sae`. An SAE confirm the
access point refuses (`CTRL-EVENT-AUTH-REJECT … auth_type=3 auth_transaction=2`) is a wrong
password; for a new network that never associated so are `reason=CONN_FAILED` and the 30 s
timeout. When the launcher's bind of `/usr/sbin/wpa_supplicant` (found in `/proc/self/mountinfo`)
fails in `wpa_supplicant -B` or the daemon dies three times within 60 s, networkd unmounts it
lazily and goes on with the stock binary. Once the bind is gone and the stock binary has answered
for 30 s, networkd appends `<sha256> networkd` to `/data/wpa3_supplicant_failed`; three such
records stop the launcher's override. If Wi-Fi fails with the stock binary too before that (an
outage, say), nothing is recorded and the bind stays off until the next boot. No networkd tree is
published, so this form hashes `compose.py` live; the next commit that changes `compose.py` must
freeze that digest first. The same change froze the APN-auth helper selection at f3267bea8's
`d39f5c11…` (`HELPER_COMPOSE_SHA256`).

## Tethering patch forms

With `--tether apply`, `compose.py` picks the tethering form the same way:
`tethering-nat.patch`, or `tethering-nat-worker.patch` for trees with #39339.
Exactly one form must apply on top of the UI patch. If none applies, G5 holds
with a `git apply` error that lists both forms. If both apply, it holds too. A
form that is already upstream holds for review, even when the other form would
apply. WPA3-Inputs keeps `tether` and `tether_patch` (the SHA-256 of the chosen
form). `tethering-nat.patch` trees keep exactly these two keys and their frozen
composer digest, so their commits and WPA3-Inputs are unchanged. The worker form
adds `tether_patch_name` and keeps fe9cfa498's composer digest (`e65e8bed…`). The commit trailer
stays `WPA3-Tethering-Patch: applied`, and G5 prints the chosen form's name.

A networkd tree (openpilot #39719) takes no tethering form: networkd adds the MASQUERADE rule
itself with plain `iptables`, which AGNOS >= 20 points at `iptables-legacy` (agnos-builder #639,
`Dockerfile.agnos`). `select_tether_patch` returns no form only when `openpilot/system/networkd.py`
has the reviewed lines in `NETWORKD_NAT_LINES` and `launch_env.sh` sets AGNOS >= 20. A networkd tree
without those lines, on an older AGNOS, or with a tethering form that also applies, holds at G5.
WPA3-Inputs then records `"tether": "apply", "tether_patch": "networkd"`, G5 prints
`tethering patch not needed (networkd adds the NAT rule)`, the trailer is
`WPA3-Tethering-Patch: not needed (networkd adds the NAT rule)`, and `TETHER_ALLOWED` is not added.

#39339 runs `set_tethering_active` on WifiManager's one request thread. It also
replaced the `time.sleep(5)` before `sysctl net.ipv4.ip_forward=0` with
`threading.Timer(5, disable_forward)`, so the shared thread is not blocked for
5 s. NetworkManager's shared mode turns forwarding on while the hotspot comes
up. The 5 s wait lets that finish before comma turns forwarding off again when
`set_ipv4_forward(False)` (the network settings pass `False` with full prime).
The worker form adds the same `wifi_manager.py` lines as
`tethering-nat.patch` (identical +/- lines, nothing removed), in the same places:

1. `TETHERING_SUBNET` and `TETHERING_NAT_RULE` after `TETHERING_IP_ADDRESS`.
2. The `_sudo` helper before `normalize_ssid`.
3. In the queued request, the `iptables-legacy -C`/`-A` of the MASQUERADE rule
   right after `activate_connection(block=True)` and before upstream's
   `if not self._ipv4_forward:` timer block, and the `-D` right after
   `_deactivate_connection`. Upstream's timer block is unchanged context.

The timer callback stays upstream's and only turns forwarding off; no
iptables call runs in it. All requests run in order on one thread, so on, off
and on again add and remove the rule in that order and leave at most one rule.
With `tethering-nat.patch`, each toggle had its own thread, and the iptables
calls of quick toggles could run in either order. A timer from an earlier
activation that fires after tethering was turned on again only repeats
`ip_forward=0`. The new activation's timer does the same when forwarding is not
allowed. As before #39339, the timer does not recheck `set_ipv4_forward`, so a
prime change during those 5 s behaves as in comma's code. If an iptables call
fails, the error is logged and the timer still starts. The worker form's test
uses upstream's `OpenpilotTestCase`, runs the queued requests and mocks
`threading.Timer`. `scripts/test_tether_worker.py` runs both composed
`wifi_manager.py` forms against a fake nat table. For toggles that each finish
before the next one, it checks that both forms give the same NetworkManager,
iptables, wait and sysctl sequence. The worker form was device-tested on one
comma four on 2026-11-15 (`agnos20_follow/device_test_206_log_ja.md`): a phone
with mobile data off joined the hotspot while the device used LTE, a quick
off/on (on again 2–3 s after off) left one `openpilot-tethering` rule, and
turning the hotspot off removed it. `ip_forward` stayed 1 after off, as in
upstream's code.

## AGNOS 20 APN patch registry and modem pin

Selection uses the upstream `launch_env.sh` AGNOS_VERSION. Below 20, the existing
APN patches, composed bytes and input identities are preserved. The legacy
`compose.py` input digest is frozen at
`01da873d5ba539bbbeec1ecaccc6208f5c80ae41cc0f7f290bf6b92bcca7a156`;
AGNOS 20 selections also use frozen composer digests (see [UI patch forms](#ui-patch-forms)). With `--apn auto`, AGNOS >= 20 uses
`apn-auth-nightly-agnos20.patch` or `apn-auth-release-agnos20.patch`. These retain
the v0113 APN store, UI, diagnostics and translations, without the deleted
openpilot modem path. In comma's 0.11.3 release (2026-11-20, `52b2b6265`),
`app_ja.po` ended with four Experimental mode entries (toggles.py). Its trees took
`apn-auth-release-agnos20-nb-expmode.patch`, which is
`apn-auth-release-agnos20-nb.patch` with only the `app_ja.po` blob index, hunk
header and three context lines changed (the 51 added lines are the same). The
fork's entries then follow upstream's last entry after one blank line, not two.
comma dropped the four Experimental mode entries in the 0.11.3 respin
(`fedbadc50`, 2026-12-10 JST).
In release-staging trees from that build onward, including openpilot 1.0
(`4cbaf87`), `app_ja.po` ends at `✓ SUBSCRIBED` and
`apn-auth-release-agnos20-nb.patch` applies again.
`publish_branch.sh` explicitly passes `--apn-family nightly` for `nightly` and
`nightly-chestnut`, and `--apn-family release` for `release-*-staging`, to gates,
inputs-only and compose. Local master tests default to nightly. Exactly one
patch in the chosen family must apply; zero or multiple matches hold at G5.
Both families carry `prebuilt`, so it is not used for selection. Release-staging
trees with the 0.11.2 UI were held at G5 because no release patch matched.
This was an accepted hold. No current comma release tree uses that UI.
The old release v0113 candidate is superseded for AGNOS >= 20.

After the selected launcher patch, compose applies the separate
`launcher-modem-agnos20.patch` and copies the stdlib-only modem override to
`wpa3/modem.py` (mode 100644, with the upstream MIT license in its header).
G9 and compose's post-check require the UI, complete launcher addition, pinned
launch values and exact override bytes together. Only this exact new path is
added to the output allowlist; AGNOS 20 cannot change the old openpilot modem.
`--apn off` adds neither the modem launcher patch nor the override and rejects
an already-present unbundled APN UI.

The real `20.1` entry in `agnos/pins.json` uses `agnos-20.1-wpa3.4` / `wpa3.sae=4`,
boot `cc3ce53477e58056309a0cab1ddcbd052ba69f9d8eb38e131a375db2c8cb9744`
and the draft's stock provenance. Tag 4 is seeded in allocated_tags and the
`7300706856…` system has the supplied supplicant probe. The `agnos-20.1-wpa3.4`
boot asset was published on 2026-10-23; the release was deleted on 2026-12-09,
so a 20.1 tree holds at G4 until a new release is published and the pin is updated to it.
Offline checks use `--skip-download`;
production URL/download checks are unchanged and must pass before publication.
The real `20.2` entry uses `agnos-20.2-wpa3.5` / `wpa3.sae=5`,
boot `8781946a19efae45a007c7de683f59a9964f57d603cf75a0fa4339a80090359e`
and stock system `8faed425…`, with its supplied supplicant probe and tag 5 seeded in allocated_tags.
AGNOS 20.2's kernel only drops 3 latency tracers (comma #148).
The `agnos-20.2-wpa3.5` boot asset was published on 2026-11-02; the release was deleted on 2026-12-09,
so a 20.2 tree holds at G4 until a new release is published and the pin is updated to it;
the same offline and production checks apply.
The `agnos-19.8-wpa3.1`, `agnos-19.8-wpa3.2` and `agnos-19.9-wpa3.3` releases were deleted the same day.
The 19.8 and 19.9 pins stay, so 19.8 and 19.9 trees hold at G4 too.
The `20.5` entry uses `agnos-20.5-wpa3.6` / `wpa3.sae=6`,
boot `1e06f202cb8fb12c20017660476978ed1b75aa8b74b5bcb384e645093c24bfc3` (built on comma's kernel `d3b4243e2`),
stock boot `b457040d…` and stock system `193e949c…`, with its supplicant probe and tag 6 in allocated_tags.
It is NOT device-tested yet, so `device_tested` has no `agnos-20.5-wpa3.6` entry; add one after the device test.
Its release asset is not uploaded, so a tree that sets AGNOS 20.5 holds at G4; the same offline and production checks apply.
The `20.6` entry (openpilot #39314) uses `agnos-20.6-wpa3.7` / `wpa3.sae=7`,
boot `4fc5071b0c9050bed960f2e20438d3ada827f8f0ba907171b7dbeabfeda9978b`
(built on comma's kernel `e88ac80cc` = `d3b4243e2` + the glink SSR race fix, comma #156),
stock boot `2388598c…` and stock system `ec939431…` (agnos-builder `5b865b6c`), with its supplicant probe and tag 7 in allocated_tags.
The pinned image was device-tested on one comma four on 2026-11-15 (`agnos20_follow/device_test_206_log_ja.md`),
on a tree composed from comma's `nightly-chestnut` `acbcc9ea` (AGNOS 20.6, with #39339) with `ui-wpa3-worker.patch`,
`tethering-nat-worker.patch`, `apn-auth-nightly-agnos20-nb.patch` and `launcher-wpa3-snd.patch`.
From the fork's 20.3, the launcher's AGNOS update wrote the other slot after "Download & install" was tapped,
with boot and system from a computer over USB.
On each of 3 boots: SAE with PMF and H2E from boot, the modem override with LTE, and no subsystem restarts or glink errors.
Also checked: the patched wpa_supplicant, the Wi-Fi settings, and the hotspot (quick off/on, rule removed after off).
A power cycle, WPA2-PSK on a mixed WPA2/WPA3 AP and the memory and task limits were checked only on 2026-11-14,
with an earlier build of this image (same kernel source and config, different build identity) on a test tree
built on the device from comma's master.
Not tested: `updated.py` or a Wi-Fi download, APN authentication (CHAP/PAP),
the eSIM screen and the AT-lock wait, driving, and the comma 3X.
`device_tested` has the `agnos-20.6-wpa3.7` entry (2026-11-15, `mici`).
The `agnos-20.6-wpa3.7` boot asset was published on 2026-11-15.
Trees that still set AGNOS 20.5 keep resolving to the unchanged `20.5` pin; only AGNOS 20.6 trees resolve to `20.6`.
AGNOS 20 (`51d33446…`) was withdrawn upstream because it had no display.
For a new AGNOS version, the first kernel-equivalent base must have reviewed the upstream `agnos.py` blob
and recorded every partition except `boot` and `system` in `derived_from.other_partitions`.
Each partition name maps to its `hash_raw`, the SHA-256 of the raw image bytes, independent of download URL or compression.
The resolver holds publication if this map is absent, a partition is added or removed, or any `hash_raw` changes.
A derived pin inherits the map. G2 checks it on exact and derived pins that carry it. New automatic pins record
the map from the build's upstream manifest. This review metadata is excluded from `WPA3-Inputs`.
For a base without a `modem` block, an unprobed system still only warns at G8 in follow mode `off`.
A stock boot kernel change holds publication until a new WPA3 kernel is built and pinned.
The `20.7` entry (openpilot #39488, a draft, respun at head `d15187655`) uses `agnos-20.7-wpa3.8` / `wpa3.sae=8`,
boot `54fb368f781ba5ebb6dabf1e799eae0676c0f152a630cd59e447157e1d18b309` (built on comma's kernel `17cbf506c`),
stock boot `fcf2f84d…` and stock system `9ddbd5e1…` (`/BUILD` agnos-builder `80a7ead02`, with #770, #775 and #776),
with its v2 system probe and tag 8 in allocated_tags.
The 20.7 pin records the new XBL (`f289f018…`) and ABL (`c8270604…`). Its `xbl_config`, `aop` and `devcfg` hashes match 20.6.
Its `agnos_py_blob` is `124f74ef…`, the blob the 20.6 pin lists as reviewed.
The fork has never published a 20.7 tree and will not create the `agnos-20.7-wpa3.8` release.
If comma puts a branch back on 20.7, it holds at G4.
The 20.7 pin is NOT device-tested, so `device_tested` has no `agnos-20.7-wpa3.8` entry.
Its `modem` object selects the APN-auth helper ([below](#agnos-207-apn-auth-helper)).
The first 20.7 build (stock boot `7f0efff9…`, system `c41b3d24…`) was replaced by the respin and is kept only as
the test fixture `scripts/fixtures/pin-20.7-first-build.json`, which freezes its `{"override": "none"}` identity.
The `20.8` entry (openpilot #39580, agnos-builder #777 "revert the 20.7 modem.py changes") uses `agnos-20.8-wpa3.8` /
`wpa3.sae=8` and the same WPA3 boot `54fb368f…` as 20.7: comma changed only the system image (stock system `51242fd7…`,
`/BUILD` `8977c774`); the stock boot `fcf2f84d…`, the five other partitions and `agnos.py` `124f74ef…` are those of 20.7.
Two pins may share one tag/hash identity: `validate_union` and G6 only refuse a tag that names two boot hashes, or a hash with two tags.
20.8's stock `modem.py` (`71b602d8…`) and `modem.service` (`371ce234…`) are 20.6's again (pppd, `lte.service` and `lte.sh` are back),
as its v2 system probe records, so its `modem` object is exactly the 20.6 override block:
20.8 trees ship `userspace/modem/agnos-20.6/modem.py`, `launcher-modem-agnos20.patch` and the `-nb` APN UI forms, not the helper.
The noperm launcher keeps these trees on the frozen composer digest.
The pinned image was device-tested with 20.8 on one comma four on 2026-12-07 (`agnos20_follow/device_test_208_log_ja.md`),
on a tree composed from comma's `nightly-chestnut` `ffe1a5ea0` (AGNOS 20.8) with `ui-wpa3-worker.patch`,
`tethering-nat-worker.patch`, `apn-auth-nightly-agnos20-nb.patch`, `launcher-wpa3-noperm.patch`, `launcher-modem-agnos20.patch`
and the 20.6 `modem.py` override (`9a1f52fc…`).
From the fork's 20.6, the launcher's AGNOS update wrote the other slot after "Download & install" was tapped,
with xbl, abl, boot and system from a computer over USB (`xbl_config`, `aop` and `devcfg` were already the same).
The new XBL (`f289f018…`) and ABL (`c8270604…`) booted the signed WPA3 boot `54fb368f…`.
On each of 3 boots (the first after the update, a reboot and a power cycle): `wpa3.sae=8`, SAE with PMF and H2E from boot,
the modem override with LTE over PPP, no subsystem restarts or glink errors, and the owner saw the display come up
with no red glow on black (#160).
Also checked: the patched wpa_supplicant, the hotspot with LTE (a quick off/on kept one `openpilot-tethering` rule;
off removed it and Wi-Fi went back to SAE by itself), and the return to 20.6 with `abctl --set_active` while the two
slots had different XBL and ABL (GPT flags as before the test).
APN authentication was checked only for its plumbing, with dummy credentials on a SIM that does not check them:
CHAP, PAP, then off and delete each reconnected in 11–12 s with `ppp0` up; off also cleared CID 1's `CGAUTH` profile
(readback ok); the credentials appeared in no journal, process argument, `/run`, `/tmp`, `/data/log` or `/dev/shm` file
except pppd's 0600 auth file while authentication was on; the modem status screen showed the authentication type and
no user name, password, IMEI, ICCID or IP address.
On the first boot after the update the kernel log had `sde_rotator` "fail dqbuf … r:-512" lines (growing over time),
not seen in the readings of the two later boots; the display worked on every boot.
Not tested: `updated.py`, a Wi-Fi download or the release URL, a SIM that requires
CHAP/PAP, WPA2-PSK on a mixed AP, driving, the comma 3X, AGNOS 20.7 and its helper, and long runs.
`device_tested` has the `agnos-20.8-wpa3.8` entry (2026-12-07, `mici`).
The fork published the `agnos-20.8-wpa3.8` boot asset on 2026-12-07, so 20.8 trees pass G4.
comma moved every branch the fork follows from AGNOS 20.6 or 20.7 to 20.8.
After comma moved its `nightly-chestnut` to 20.8, the fork's `nightly-chestnut` moved to 20.8
in the run that started at 20:07 JST on 2026-12-16.
All four fork branches and their `-lastgood` branches now use `agnos-20.8-wpa3.8` (`wpa3.sae=8`).
No fork branch uses `agnos-20.6-wpa3.7` now. The fork keeps that release and the `20.6` pin
in case a comma branch goes back to 20.6, as comma's `nightly-chestnut` did in early December 2026.
The `20.7` pin and its helper stay in case comma puts a branch back on 20.7.
For a later version with the same stock kernel, `pins.py` checks the 20.8 base first. It carries the override forward
only if the new system's probe matches both stock file hashes. The modem launcher also checks both files on the device.

Its optional `modem` object sits alongside `wpa_supplicant`:

```json
"modem": {
  "path": "userspace/modem/agnos-20.6/modem.py",
  "sha256": "<SHA-256 of the shipped override file>",
  "stock_sha256": "71b602d872b978781add8d50894f4904fbca757058f9cfeb505f7a9000add5b4",
  "service_sha256": "371ce23460b7d13a365fb78e27202fbf43c95762a6d9d6b1003f0edd26924dc4"
}
```

Each override matches one stock `modem.py`. Pins 20.1 and 20.2 use
`userspace/modem/agnos-20/modem.py` for stock `c4ceaa996ede974fee9ce4c23dfdf8f5f37345d357c8c0ca0144b9539beea2bf`
(AGNOS 20.1–20.3). Pin 20.5 uses `userspace/modem/agnos-20.5/modem.py` for stock `9e35f0d5…`
(AGNOS 20.4/20.5, agnos-builder #711: udev is gone and modem.py links `/dev/modem_at0|1` itself in `_sync_ports`).
The 20.5 file is the 20.1 override merged onto the new stock with `git merge-file`, with no other edit;
`scripts/test_modem_agnos20.py` checks this against the reviewed stock copies in `follow/reference/agnos20/`
and `follow/reference/agnos20.5/`.
Pin 20.6 uses `userspace/modem/agnos-20.6/modem.py` (`9a1f52fc…`) for stock `71b602d8…`
(AGNOS 20.6, agnos-builder #761: `_at` waits for the AT lock while `_initializing` is set, and `_do_initializing`
became a wrapper that sets the flag, calls the new `_initialize` and resets the flag in `finally`).
The 20.6 file is the 20.5 override plus exactly this stock change. `git merge-file` leaves two conflicts here,
because #761 edits lines next to two fork hunks, so the tests check content identities instead of replaying a merge:
the fork's +/- lines against stock 20.6 equal those against stock 20.5, the override's 20.5 → 20.6 +/- lines equal
stock's, every fork hunk of the old `_do_initializing` is unchanged in `_initialize`, and the wrapper and
`_sync_ports` (non-blocking lock) are byte-identical to stock. The stock copy is in `follow/reference/agnos20.6/`.
Never edit an override file in place: pins hash it.
If a same-boot AGNOS changes either stock `modem.py` or `modem.service`, `pins.py` holds the derived pin for review.
On the device, the launcher reports `inactive stock-hash` for a `modem.py` mismatch or `inactive service-hash` for a unit mismatch.

A pin can instead record that its AGNOS ships no override:

```json
"modem": {
  "override": "none",
  "stock_sha256": "3d4197b2dc70c485c66c17ba99a1754a08b7380487a9b29d5d6dcd67883379c1",
  "service_sha256": "371ce23460b7d13a365fb78e27202fbf43c95762a6d9d6b1003f0edd26924dc4"
}
```

The first 20.7 build used it. Its `modem.py` (`3d4197b2…`, agnos-builder #769) has no pppd: the modem brings
data up by itself on its USB Ethernet (`usbnet` and `qcautoconnect`, `wwan0`) and `modem.py` only configures
it, with no APN authentication. Until the fork's APN authentication is redesigned for that, `--apn auto` with
such a pin applies `launcher-modem-agnos20.patch` with `WPA3_MODEM_SHA256`, `WPA3_MODEM_STOCK_SHA256` and
`WPA3_MODEM_SERVICE_SHA256` empty, and no APN patch and no `wpa3/modem.py`. The launcher leaves comma's
`modem.py` running and writes `inactive unpinned` to `/run/wpa3_modem_state`. G5 reports
`SKIP: APN-auth UI left out`, G9 checks that neither the APN UI nor `wpa3/modem.py` is in the tree and that the
launcher addition is complete with the three values empty, and the commit says
`WPA3-APN-Patch: off (AGNOS <version> pins no modem override)`. The two hashes are the reviewed stock files
of the first 20.7 build (`3d4197b2…` is no longer in `follow/reference/`); nothing compares them with the device. The object must have exactly these three keys. A pin without any `modem` object still holds
at G9. The no-override selection keeps the composer digest from `0c6660e4f` (`MODEM_NONE_COMPOSE_SHA256`).

All three digests must be 64 lowercase hex characters and the path must resolve
to a file inside this repository. The override digest also covers its inline
license. Compose fills `WPA3_MODEM_SHA256`, `WPA3_MODEM_STOCK_SHA256` and
`WPA3_MODEM_SERVICE_SHA256` from this object. The modem launcher patch digest
is included in AGNOS >= 20 APN auto inputs, and the explicit APN family is
included in all AGNOS >= 20 inputs. AGNOS < 20 ignores the family for selection
and hashing. Native resolved pins can carry the same object at the top level.

At launch, both stock files and the shipped override must match their pins.
The launcher installs a runtime service drop-in, binds the override onto
`/usr/comma/modem.py`, and restarts `modem.service`. Before the restart it reads
InvocationID and TimeoutStopUSec. It first waits for a new running invocation,
bounded by the unit's stop timeout plus ten seconds (120 seconds for an
infinite/unreadable duration). Only then does the 20-second success window
start, requiring an active service, a MainPID running that path, and a valid
`/dev/shm/modem` JSON marker `fork_apn_auth` (`none`, `pap` or `chap`). A new
invocation that fails this health check restores stock and records
`<override sha> start`; no new invocation produces `inactive restart-timeout`
without a start record. A reload/bind failure removes the drop-in and reports
`inactive bind`, without recording a start or restarting stock. A re-run with
the override bound waits up to ten seconds through RestartSec for it to become
active. If the crash hook already restored stock and recorded a failure, the
launcher neither counts it twice nor restarts again. Subsequent launches skip
after one start failure or three service failures for that digest. The root
ExecStopPost hook detaches the bind and records the service result on crashes.
It removes `/dev/shm/modem_pppd_auth_*` on every stop, including success; the
launcher also removes those files before restarting stock on rollback.
`/run/wpa3_modem_state` reports every result. The APN settings on mici and tizi
show “APN auth off: stock modem service” only for an `inactive` state, with a
Japanese translation. Missing state or `active` shows no note.

The UI creates `/data/apn_auth` as comma (0700) and writes settings.json atomically
with mode 0600; the stock modem unit also uses `User=comma`, so the override's
read-only equivalent of `apn_auth_store.read()` can read it. Credentials go only
to AT commands and a private 0600 temporary PPP options file; they are absent
from argv, logs, status JSON and `/run`. Stock SIGTERM handling and startup
`sudo killall -9 pppd` are retained. Local stub tests do not establish device
behaviour.

## AGNOS 20.7 APN-auth helper

The helper is for AGNOS 20.7 only. AGNOS 20.8 reverted these stock changes, and its pin ships the 20.6 override instead.

AGNOS 20.7's stock `/usr/comma/modem.py` (`edfc95da…`, agnos-builder master blob `dbb470ff`) brings data up over
the modem's USB Ethernet and powers the modem with its GPIOs. #776 sets its default-route metric to 2000.
`modem.service` (`4d39beb6…`) runs it as `comma`. The fork does not replace it. A helper pin ships a small standard-library program beside it:

```json
"modem": {
  "helper": "apn-auth",
  "path": "userspace/modem/apn-auth-helper/apn_auth.py",
  "sha256": "<SHA-256 of the helper>",
  "stock_sha256": "edfc95da4e261e387b274b8b576642ee9f56923b9b640e5e2e69b8939c723617",
  "service_sha256": "4d39beb62e8932ddbbd682cd5fab5ba70f4689037678a37f679b019ecbd795af"
}
```

The object must have exactly these five keys and `helper` must be `apn-auth`. With `--apn auto`, compose:

- applies `launcher-apn-helper-agnos20.patch` instead of `launcher-modem-agnos20.patch` and fills
  `WPA3_APN_HELPER_SHA256` and `WPA3_APN_HELPER_STOCK_SHA256` in `launch_env.sh`;
- copies the helper to `wpa3/apn_auth.py` (mode 100644);
- selects the APN UI only among `apn-auth-nightly-agnos20-helper.patch`, `apn-auth-release-agnos20-helper.patch`
  and `apn-auth-release-agnos20-helper-expmode.patch`. Each is its `-nb` form with only the two new files
  `apn_auth_store.py` and `lib/modem_status.py` changed (`scripts/test_modem_agnos20.py` checks every other hunk
  byte for byte), so no translation changes. Both registries are reverse-checked for "already upstream";
- writes the trailer `WPA3-APN-Patch: <helper form> applied`.

Before that, `helper_source` checks the helper's SHA-256 against the pin, its imports against a fixed list (csv,
errno, fcntl, hashlib, json, os, select, sys, termios, time), every string constant and f-string on its syntax tree
against an AT allowlist (`AT`, `AT+CGAUTH?`, `AT+CGAUTH=1,…`, `AT+CGAUTH=1,0,"",""`, `AT+QICSGP=1`,
`AT+QICSGP=1,1,"…`, `AT+QNETDEVSTATUS?`, `AT+QCCID`, `AT+CFUN=1,1`) and forbidden words (`modem_at1`, `sudo`, `CFUN=0`,
`COPS`, `QNETDEVCTL`, `QCFG`, `CGDCONT`), and the four paths it must use. `stock_contract` finds the reviewed
copy in `follow/reference/*/modem.py` whose SHA-256 is `stock_sha256` and requires its AT port, state file, lock,
`DIAL_CID = 1`, `LOCK_NB` and `self._silent_since = None`, and no `CGAUTH` or `QICSGP`. G9 and compose's post-check
require the helper, the helper UI form, the helper launcher with both values and the contract together, and no
`wpa3/modem.py` or modem launcher. `--apn off` ships none of it. Trees of other pins must not contain
`wpa3/apn_auth.py`.

`system_probe.py` v2 records `stock_modem_sha256` and `modem_service_sha256` (null when the image has no such file).
To inherit a `modem` block, the new system's probe must match the base's `stock_sha256` and `service_sha256`.
This applies to the helper, a file override and `"override": "none"`. An unprobed system holds in `off` and `dryrun`
and requests a `probe` in `state` and `on`. A missing or mismatched hash holds publication for review in every mode. The probe
values are not in `WPA3-Inputs`, so no published identity changes.

Identity: `inputs_hash` uses `HELPER_COMPOSE_SHA256` = `git show f3267bea8:scripts/compose.py | shasum -a 256`
(`d39f5c11…`, frozen when the networkd form changed `compose.py`) for this selection and adds
`launcher-apn-helper-agnos20.patch`'s SHA-256; the helper's bytes enter through `pin.modem.sha256`. Every existing
selection keeps its frozen digest.

At launch, `wpa3_apn_helper` (after `wpa3_supplicant_override`) writes one state to `/run/wpa3_apn_helper_state`:
`active <sha9> stock-reviewed|stock-unreviewed`, or `inactive` with `unpinned`, `disabled`
(`/data/wpa3_apn_helper_disabled` exists), `missing-file`, `unit-path`, `hash-error`, `helper-hash`,
`stock-manages-auth`, `stock-changed`, `directory`, `unit-write` or `start`. It checks the device's own
`/usr/comma/modem.py` against the same contract: every literal of `APN_HELPER_STOCK_LITERALS` (`grep -F`; a test
keeps the two lists equal), the line `DIAL_CID = 1` (`grep -Fx`) and no `CGAUTH` or `QICSGP` (`grep -E`). It then creates `/data/apn_auth` and `/data/wpa3_apn_helper` (0700, comma)
if missing, and installs two runtime units in `/run/systemd/system`: `wpa3-apn-auth.service` (oneshot, `User=comma`,
`NoNewPrivileges=yes`, `ConditionPathExists` on the store, `TimeoutStartSec=600`, `RestartForceExitStatus=75`,
`RestartSec=10`) and `wpa3-apn-auth.path` (`PathChanged` on the store). The service starts whenever the store exists,
that is from the first save of any APN-auth row on; the kill switch file takes effect at the next reboot, because
installed units stay until then. Identical units are not rewritten or restarted. It never touches `modem.service`: on
#775 images, starting or stopping it powers the modem. Only paths reach sudo's command lines.

The helper takes stock's `/dev/shm/modem.lock` (never creating it) for every AT exchange, writes CID 1's profile
only when it differs, clears it with `AT+CGAUTH=1,0,"",""` for `auth: none`, and refuses empty CHAP/PAP credentials
(`incomplete`). After its own effective write with the call down, it waits 30 s for data, then restarts the modem
once with `AT+CFUN=1,1`, holding the lock until the port is gone: one restart per settings generation, two per
boot, 10 minutes apart, never while the call is up or unknown and never while the doorbell is open. The comma SIM
and unknown modems get no AT command: the gate runs on the state the run starts from and again on the fresh state
after every port change; every lock hold compares the state file's ICCID with the one the run checked; and right
before a write or a reset, under the lock, the helper reads `AT+QCCID` itself (stock's state can lag an eSIM switch).
Another SIM starts the run over, at most twice (`error sim-changed`). The first run of a boot creates the run record
whatever its outcome and records the store generation it finds; for firmware that hides the password, only that
generation is trusted without a write. A store change after the run's last check of it ends the run with exit
status 75, and the unit restarts it after 10 s: the `.path` unit does not fire for changes made while the service
runs. With authentication off the helper clears the profile once if needed and then only reads it at each boot. On the comma 3X (EG25-G, UNVERIFIED) it uses `AT+QICSGP=1,1,"<GsmApn>",…`
only when `AT+QICSGP=1` reads back context type 1 and exactly the APN stock wrote for CID 1, so stock's CID-1
check never sees a change. Its status is `/dev/shm/wpa3_apn_auth` (enums, booleans and numbers); credentials
never reach argv, logs, `/run`, `/dev/shm` or `/data` outside the store. `scripts/test_apn_helper.py` (fake
modem on a pty, fake clock and lock) and `scripts/test_wpa3_apn_helper.sh` (launcher with stubs) are offline only;
they do not establish device behaviour.
