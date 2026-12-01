openpilot + WPA3
======

**This is an unofficial fork for personal use. Automatically built kernels and wpa_supplicant builds are published WITHOUT any device test.** CI checks do not establish that a build boots or works on a device. The device-tested history is limited to one comma four: AGNOS 19.8 (`wpa3.sae=2`), AGNOS 19.9 (`wpa3.sae=3`), AGNOS 20.1 (`wpa3.sae=4`), AGNOS 20.2 and 20.3 (`wpa3.sae=5`), AGNOS 20.6 (`wpa3.sae=7`: on a tree composed from comma's `nightly-chestnut`, updated from 20.3 by the launcher with files from a computer over USB, not through `updated.py`), the 19.8 → 19.9 migration on `nightly-chestnut`, and the 20.2 → 20.3 update through `updated.py` on `nightly`. The modem APN changes (item 5 in [What's changed](#whats-changed)) and the tethering fix (item 6) were device-tested on the same comma four with one SoftBank SIM; SoftBank does not check APN credentials, so a rejected password has not been seen. This does not test future automatic builds or other devices. **No WPA3 kernel has ever booted on a comma 3X.** If an auto-built kernel doesn't boot, the bootloader should switch back to the previous kernel. This was seen on one comma four only. The fork retries at most 3 times and then installs comma's kernel for the new AGNOS. That can mean about 20 restarts, and a boot that hangs needs a power cycle. Recovery may need a computer and [flash.comma.ai](https://flash.comma.ai). comma has not reviewed or tested these builds. **Do not report problems to comma.**

**個人利用向けの非公式 fork です。自動ビルドのカーネルと wpa_supplicant は、実機テストなしで公開します。** CI の確認は、実機で起動・動作することを保証しません。実機で確認した履歴は、comma four 1 台での AGNOS 19.8（`wpa3.sae=2`）、AGNOS 19.9（`wpa3.sae=3`）、AGNOS 20.1（`wpa3.sae=4`）、AGNOS 20.2 と 20.3（`wpa3.sae=5`）、AGNOS 20.6（`wpa3.sae=7`。comma の `nightly-chestnut` から組んだツリーで、20.3 からランチャーで更新。ファイルはパソコンから USB 経由で渡しました。`updated.py` での更新は未確認）、`nightly-chestnut` での 19.8 → 19.9 の移行、`nightly` での `updated.py` による 20.2 → 20.3 の更新だけです。モデムの APN の変更（[What's changed](#whats-changed) の 5）とテザリングの修正（6）は、同じ comma four と SoftBank の SIM 1 枚で実機確認しました。SoftBank は APN の認証情報を確かめないため、パスワードが拒否される場合はまだ見ていません。今後の自動ビルドや、ほかの端末を確認したものではありません。**comma 3X では、WPA3 カーネルを一度も起動していません。** 自動ビルドのカーネルが起動しない場合、ブートローダーは前のカーネルに戻るはずですが、これを確認したのも comma four 1 台だけです。fork は最大 3 回試したあと、新しい AGNOS 用の comma のカーネルを入れます。その間に約 20 回再起動することがあり、起動中に止まった場合は電源を入れ直す必要があります。復旧にはパソコンと [flash.comma.ai](https://flash.comma.ai) が必要になることがあります。これらのビルドは comma のレビューもテストも受けていません。**問題を comma に報告しないでください。**

**`release-mici-staging` and `release-tizi-staging` have NOT been tested on any device. Nobody has run them yet.** They are comma's release-staging branches with the WPA3 boot image pinned for their AGNOS version, which can be older than the one the nightly branches use. Boot images were device-tested only on one comma four with nightly trees (see the history above). The release launcher with them is untested. **No WPA3 kernel has ever booted on a comma 3X.** (On the comma four, the bootloader picked the right device tree from the WPA3 boot image, which suggests it selects by board ID rather than by position; this was not checked on a comma 3X.) If it fails on your device, you may need a computer and [flash.comma.ai](https://flash.comma.ai) to recover it. comma has not reviewed or tested these builds. Do not report problems with them to comma.

**`release-mici-staging` と `release-tizi-staging` は、どの実機でもテストしていません。まだ誰も動かしたことがありません。** これらは comma の release-staging のブランチに、その AGNOS のバージョン用に pin した WPA3 boot イメージを組み合わせたものです。その AGNOS のバージョンは、nightly のブランチより古いことがあります。boot イメージを実機で確認したのは、comma four 1 台と nightly 系のツリーの組み合わせだけです（上の履歴を参照）。release 用のランチャーとの組み合わせは未確認です。**comma 3X では、WPA3 カーネルを一度も起動していません。**（comma four では、ブートローダーが WPA3 boot イメージから正しいデバイスツリーを選んでいたため、並び順ではなくボード ID で選んでいると考えられます。comma 3X では確かめていません。）端末で動かなかった場合、復旧にはパソコンと [flash.comma.ai](https://flash.comma.ai) が必要になることがあります。これらのビルドは comma のレビューもテストも受けていません。問題があっても comma に報告しないでください。

This fork adds WPA3 (SAE) Wi-Fi support to openpilot on the comma four, plus modem APN changes (CHAP/PAP authentication and an APN fix from an open comma PR) and a tethering fix. Every night, it rebuilds four prebuilt branches from comma's branches of the same name: two nightly branches and two UNTESTED release-staging branches. This `wpa3-ci` branch holds the workflows, scripts and patches that build them.

この fork は、comma four の openpilot に WPA3（SAE）の Wi-Fi 対応、モデムの APN の変更（CHAP/PAP の認証と、comma に出している PR の APN の修正）、テザリングの修正を追加します。comma の同名ブランチをもとに、nightly 2 ブランチと、実機では未確認の release-staging 2 ブランチ、計 4 つのビルド済みブランチを毎晩作り直します。この `wpa3-ci` ブランチには、それを作るワークフロー、スクリプト、パッチを置いています。


Branches
------

| branch             | URL                                         | description                                                                     |
|--------------------|---------------------------------------------|---------------------------------------------------------------------------------|
| `nightly`          | installer.comma.ai/shunnag/nightly          | comma's `nightly` with WPA3 support, the modem APN changes and the tethering fix. Use this on a comma four without chestnut. |
| `nightly-chestnut` | installer.comma.ai/shunnag/nightly-chestnut | comma's `nightly-chestnut` with WPA3 support, the modem APN changes and the tethering fix. For [chestnut](https://comma.ai/shop/chestnut). |
| `release-mici-staging` | installer.comma.ai/shunnag/release-mici-staging | **UNTESTED: never run on any device.** comma's release-mici-staging (comma four) with WPA3 support, the modem APN changes and the tethering fix. |
| `release-tizi-staging` | installer.comma.ai/shunnag/release-tizi-staging | **UNTESTED: never run on any device; no WPA3 kernel has ever booted on a comma 3X.** comma's release-tizi-staging (comma 3X) with WPA3 support, the modem APN changes and the tethering fix. The modem changes have not run on the 3X's modem (Quectel EG25-G). |

The two nightly branches have the same source and the same WPA3 and modem changes. `nightly-chestnut` also includes the large driving model for chestnut (about 773 MB, downloaded through Hugging Face LFS) and a debug panda build (`PANDA_DEBUG_BUILD=1`). These are bleeding edge development branches. Do not expect them to be stable.

| ブランチ | URL | 説明 |
|----------|-----|------|
| `nightly` | installer.comma.ai/shunnag/nightly | comma の `nightly` に WPA3 対応、モデムの APN の変更、テザリングの修正を追加。chestnut を使わない comma four 向け。 |
| `nightly-chestnut` | installer.comma.ai/shunnag/nightly-chestnut | comma の `nightly-chestnut` に WPA3 対応、モデムの APN の変更、テザリングの修正を追加。[chestnut](https://comma.ai/shop/chestnut) 向け。 |
| `release-mici-staging` | installer.comma.ai/shunnag/release-mici-staging | **未確認: どの実機でも動かしたことがありません。** comma の release-mici-staging（comma four）に WPA3 対応、モデムの APN の変更、テザリングの修正を追加。 |
| `release-tizi-staging` | installer.comma.ai/shunnag/release-tizi-staging | **未確認: どの実機でも動かしたことがなく、comma 3X では WPA3 カーネルを一度も起動していません。** comma の release-tizi-staging（comma 3X）に WPA3 対応、モデムの APN の変更、テザリングの修正を追加。モデムの変更は、3X のモデム（Quectel EG25-G）ではまだ動かしていません。 |

nightly の 2 つのブランチは、ソースも、WPA3 とモデムの変更も同じです。`nightly-chestnut` には、chestnut 用の大きな運転モデル（約 773 MB、Hugging Face の LFS から取得）と、panda のデバッグビルド（`PANDA_DEBUG_BUILD=1`）が加わります。chestnut を使わない comma four では `nightly` を使ってください。どちらも開発中の最新ブランチなので、安定性は期待しないでください。


What's changed
------

Each build is comma's prebuilt commit with these changes:

1. **Kernel:** the `boot` entry in the AGNOS manifest points to a boot image that enables SAE in the qcacld-3.0 Wi-Fi driver ([commaai/agnos-kernel-sdm845#142](https://github.com/commaai/agnos-kernel-sdm845/pull/142)) and puts the RSNXE in the association request for SAE hash-to-element (H2E, [#143](https://github.com/commaai/agnos-kernel-sdm845/pull/143)). All other AGNOS images, including `system`, are comma's. `AGNOS_VERSION` is unchanged. comma's original manifest is kept next to it as `agnos.stock.json`.
2. **UI:** when the driver supports SAE, WPA3-only networks are listed and connected with a `sae` profile. The form for trees with openpilot #39339, `ui-wpa3-worker.patch`, was run on one comma four on 2026-11-15: the Wi-Fi settings listed networks and connected.
3. **Launcher and updater:** they install the WPA3 kernel if the running kernel doesn't have it. See [Kernel install](#kernel-install).
4. **wpa_supplicant:** a patched `wpa_supplicant` ships in `wpa3/` and runs instead of AGNOS's stock one. It enables H2E and has SAE security fixes. See [wpa_supplicant](#wpa_supplicant).
5. **Modem APN changes:** `modem.py` adds optional APN authentication (CHAP/PAP) and includes [commaai/agnos-builder#704](https://github.com/commaai/agnos-builder/pull/704) (first sent as [commaai/openpilot#39061](https://github.com/commaai/openpilot/pull/39061)). The network settings get rows for the APN user name, password and authentication type, a row to delete them, and a read-only **modem status** screen for troubleshooting (it never shows the IMEI, ICCID, IP address, user name or password). The credentials are stored in `/data/apn_auth/settings.json` (mode 0600), not in params, because the prebuilt trees can't add params keys; they are never uploaded. With no credentials set, `modem.py` sends no authentication command and starts pppd exactly as comma's does. #39061 applies a new APN while registration is denied and re-registers with `AT+COPS=2` / `AT+COPS=0` (at most twice, only while denied) if the modem had already tried to attach with the old APN and was denied. The modem keeps stored credentials across reboots, so turn authentication off and delete the credentials before leaving this fork. This is included in all four branches. It was device-tested only on one comma four (Quectel EG916Q-GL) with one SoftBank SIM; it has not run on the comma 3X's EG25-G. If comma changes these files so the patch no longer applies, the branch is held instead of being published without it. **On AGNOS 20.7 this item is left out for now:** comma's 20.7 `modem.py` (`3d4197b2…`) no longer runs pppd; the modem brings data up by itself on its USB Ethernet (`wwan0`), so the fork's changes have nothing to hook into. On 20.7 the fork ships no modem override, no APN authentication rows and no modem status screen. comma's `modem.py` runs unchanged, and comma's own APN setting still works. Credentials saved by an earlier build stay in `/data/apn_auth/settings.json` and in the modem's own profile, and the fork does not use them on 20.7. Whether comma's 20.7 data call uses credentials stored in the modem is untested. To clear them, turn authentication off and delete the credentials on a 20.6 build before updating.
6. **Tethering:** NetworkManager's shared mode can't add its NAT rule on AGNOS (its `iptables` is the nf_tables variant and the kernel has no nf_tables), so phones joined to the device hotspot got an address but no internet. `wifi_manager.py` adds the rule with `iptables-legacy` when tethering is turned on and removes it when it is turned off, using the same rule as [commaai/openpilot#38968](https://github.com/commaai/openpilot/pull/38968). comma's prime-based rule for turning forwarding off is unchanged. Device-tested on one comma four with `tethering-nat.patch`, and on 2026-11-15 with `tethering-nat-worker.patch`, the form for trees with openpilot #39339 (the same lines on the shared worker thread): a phone with mobile data off joined the hotspot while the device used LTE, a quick off/on left one `openpilot-tethering` rule, and turning the hotspot off removed it.

各ビルドは、comma のビルド済みコミットに次の変更を加えたものです。

1. **カーネル:** AGNOS の manifest の `boot` を、qcacld-3.0 Wi-Fi ドライバの SAE を有効にした boot イメージに差し替えます（[commaai/agnos-kernel-sdm845#142](https://github.com/commaai/agnos-kernel-sdm845/pull/142)）。このイメージは、SAE の hash-to-element（H2E）に必要な RSNXE を接続要求に載せます（[#143](https://github.com/commaai/agnos-kernel-sdm845/pull/143)）。`system` を含むほかの AGNOS イメージは comma のままです。`AGNOS_VERSION` も変えません。comma の元の manifest は、`agnos.stock.json` として隣に残します。
2. **UI:** ドライバが SAE に対応していれば、WPA3 専用のネットワークを一覧に表示し、`sae` のプロファイルで接続します。openpilot #39339 以降のツリー用の `ui-wpa3-worker.patch` は、2026-11-15 に comma four 1 台で動かし、Wi-Fi の設定でネットワークの一覧が出て、接続できました。
3. **ランチャーと updater:** 起動中のカーネルが WPA3 対応でなければ、WPA3 カーネルをインストールします。[Kernel install](#kernel-install) を参照してください。
4. **wpa_supplicant:** 修正版の `wpa_supplicant` を `wpa3/` に同梱し、AGNOS の純正の代わりに動かします。H2E を有効にし、SAE の脆弱性修正も入っています。[wpa_supplicant](#wpa_supplicant) を参照してください。
5. **モデムの APN の変更:** `modem.py` に、APN の認証（CHAP/PAP、任意）を追加し、[commaai/agnos-builder#704](https://github.com/commaai/agnos-builder/pull/704)（最初は [commaai/openpilot#39061](https://github.com/commaai/openpilot/pull/39061) として提出）を適用します。ネットワークの設定に、APN のユーザー名、パスワード、認証方式の行と、それを消す行、困ったときに見る読み取り専用の**モデムの状態**の画面を追加します（IMEI、ICCID、IP アドレス、ユーザー名、パスワードは表示しません）。ビルド済みのツリーには params のキーを追加できないため、認証情報は params ではなく `/data/apn_auth/settings.json`（モード 0600）に保存します。アップロードはしません。認証情報を設定していなければ、`modem.py` は認証のコマンドを送らず、pppd も comma と同じ引数で起動します。#39061 は、登録が拒否されている間も新しい APN を反映し、モデムが古い APN で登録しに行って拒否されていた場合は、`AT+COPS=2` / `AT+COPS=0` で登録し直します（拒否されている間だけ、多くて 2 回）。モデムは保存した認証情報を再起動後も覚えているので、この fork から離れる前に、認証をオフにして認証情報を削除してください。4 つのブランチすべてに含めます。実機確認は comma four（Quectel EG916Q-GL）1 台と SoftBank SIM 1 枚のみで、comma 3X の EG25-G ではまだ動かしていません。comma の変更でパッチが当たらなくなった場合は、パッチなしで公開せず、そのブランチの公開を止めます。 **AGNOS 20.7 では、この項目をいったん外します。** comma の 20.7 の `modem.py`（`3d4197b2…`）は pppd を使わず、モデム自身が USB の Ethernet（`wwan0`）で通信をつなぎます。そのため、fork の変更を入れる場所がありません。20.7 では、modem の差し替え、APN の認証の行、モデムの状態の画面を、どれも入れません。comma の `modem.py` がそのまま動き、comma の APN の設定はそのまま使えます。以前のビルドで保存した認証情報は、`/data/apn_auth/settings.json` とモデム自身の設定に残りますが、20.7 の fork は使いません。モデムに残った認証情報を comma の 20.7 の通信が使うかどうかは、確かめていません。消すには、更新する前に 20.6 のビルドで、認証をオフにして認証情報を削除してください。
6. **テザリング:** AGNOS では、NetworkManager の共有モードが NAT の規則を入れられません（`iptables` が nf_tables 版で、カーネルに nf_tables がないため）。そのため、端末のテザリングにつないだスマホは、アドレスはもらえてもインターネットに出られませんでした。`wifi_manager.py` が、テザリングをオンにしたときに `iptables-legacy` で規則を入れ、オフにしたときに消します。規則は [commaai/openpilot#38968](https://github.com/commaai/openpilot/pull/38968) と同じです。comma prime に応じて転送を止める comma の決まりは変えていません。comma four 1 台で `tethering-nat.patch` を実機確認し、2026-11-15 には openpilot #39339 以降のツリー用の `tethering-nat-worker.patch`（同じ行を共有の作業スレッドで実行）も確認しました。端末が LTE を使っている状態で、モバイル通信を切ったスマホがホットスポットにつながり、すばやく切って入れ直しても `openpilot-tethering` の規則は 1 本のままで、ホットスポットを切ると規則は消えました。


Installing
------

The first install needs a network that isn't WPA3-only: WPA2, WPA2/WPA3 mixed mode, a phone hotspot, or LTE. AGNOS setup and the stock kernel can't join WPA3-only networks. After install, the WPA3 kernel is flashed through the normal A/B AGNOS update, which may download about 1 GB. After the next reboot, WPA3-only networks work.

This fork was tested only on the comma four. The comma 3X uses the same kernel and firmware, but it is untested. comma 3 (tici) is not supported.

初回のインストールには、WPA3 専用ではないネットワーク（WPA2、WPA2/WPA3 混在モード、スマートフォンのテザリング、LTE のいずれか）が必要です。AGNOS のセットアップ画面と純正カーネルは、WPA3 専用のネットワークにつながりません。インストール後、通常の A/B 方式の AGNOS 更新で WPA3 カーネルを書き込みます。このとき約 1 GB をダウンロードすることがあります。再起動後は、WPA3 専用のネットワークも使えます。

動作確認は comma four でのみ行っています。comma 3X はカーネルとファームウェアが同じですが、未確認です。comma 3（tici）はサポートしていません。


Kernel install
------

The WPA3 boot image adds a tag such as `wpa3.sae=2` to the kernel command line (each boot image has its own tag). On every boot, `launch_chffrplus.sh` looks for this tag in `/proc/cmdline`. If it's missing, the launcher runs the same A/B path as an AGNOS update: it swaps to the inactive slot if that slot already has the image, and otherwise flashes the slot first. `updated` stages the image in the background under the same condition.

To prevent boot loops, the launcher tries at most 3 times per boot image hash. Attempts are recorded in `/data/wpa3_boot_attempts` as `<hash_raw> <count>`. After 3 attempts, it stops, and the device keeps running the stock kernel. The count resets when the boot image hash changes, and the file is removed once the tag is present. A malformed count, or a count that can't be saved, also stops the retries. `updated` only reads the count.

AGNOS version updates use the same count. If the running kernel doesn't have the tag, each update attempt counts, and after 3 attempts the launcher and `updated` flash comma's manifest (`agnos.stock.json`) instead. If the running kernel already has the tag, the update uses the WPA3 manifest without counting; the tag proves only that the kernel started.

WPA3 の boot イメージは、カーネルのコマンドラインに `wpa3.sae=2` のようなタグを追加します（タグは boot イメージごとに異なります）。`launch_chffrplus.sh` は起動のたびに、このタグが `/proc/cmdline` にあるかを確認します。なければ、AGNOS 更新と同じ A/B の手順を実行します。待機中のスロットにイメージが用意済みならそのスロットに切り替え、なければ先にそのスロットへ書き込みます。`updated` も同じ条件で、バックグラウンドでイメージを準備します。

起動の繰り返しを防ぐため、ランチャーの試行は boot イメージのハッシュごとに 3 回までです。試行回数は `/data/wpa3_boot_attempts` に `<hash_raw> <count>` の形で記録します。3 回試してもタグがなければ試行をやめ、純正カーネルのまま動き続けます。boot イメージのハッシュが変わると回数はリセットされ、タグを確認できた時点で記録ファイルは削除されます。記録の内容が壊れている場合や、記録を保存できない場合も、試行を止めます。`updated` は回数を読むだけで、増やしません。

AGNOS のバージョン更新でも、同じ回数を使います。起動中のカーネルにタグがなければ、更新のたびに 1 回と数え、3 回を超えたらランチャーと `updated` は comma の manifest（`agnos.stock.json`）で書き込みます。起動中のカーネルにすでにタグがあれば、回数を数えずに WPA3 の manifest で更新します。タグで分かるのは、カーネルが起動したことだけです。


These retry limits help only when the kernel cannot start openpilot. The launcher marks a boot successful immediately (`abctl --set_success`). A kernel that boots but breaks Wi-Fi or crashes later is not undone automatically. A device without another working network cannot receive a revert; recovery may need [flash.comma.ai](https://flash.comma.ai).

この試行回数の制限が役立つのは、カーネルが openpilot の起動まで進めない場合だけです。ランチャーは起動するとすぐに成功を記録します（`abctl --set_success`）。起動しても Wi-Fi が壊れる場合や、あとで落ちる場合は、自動では元に戻りません。ほかに使えるネットワークがない端末は取り下げの更新を受け取れず、復旧に [flash.comma.ai](https://flash.comma.ai) が必要になることがあります。


wpa_supplicant
------

AGNOS ships Ubuntu's wpa_supplicant 2.10, which never uses SAE hash-to-element (H2E) by default and lacks SAE fixes from hostap 2.11/2.12. The fork ships `wpa3/wpa_supplicant`, built from Ubuntu's package with those fixes and with `sae_pwe=2` as the default ([commaai/agnos-builder#629](https://github.com/commaai/agnos-builder/pull/629)). With it, SAE uses H2E when the AP advertises it. NetworkManager's behavior doesn't change: WPA2/WPA3 transition networks and the hotspot stay WPA2-PSK.

On every boot, the launcher bind-mounts it over `/usr/sbin/wpa_supplicant` and restarts the service, but only if:

* the stock binary matches the SHA-256 recorded for that build (the manual builds target Ubuntu's `2:2.10-21ubuntu0.4`),
* the patched binary runs (`wpa_supplicant -v`), and
* it hasn't failed on this device before.

If the service isn't running the patched binary within 15 seconds, the launcher unmounts it and restarts the stock one. A runtime systemd drop-in in `/run` does the same if the patched binary exits abnormally later. Failures are recorded in `/data/wpa3_supplicant_failed` as `<sha256> <reason>` lines. One start failure, or 3 abnormal exits, turns the override off on that device. Nothing is written to the system partition: after leaving the fork and rebooting, the stock binary is back. To turn the override off by hand, add a line `<sha256 of wpa3/wpa_supplicant> start` to that file and reboot.

AGNOS には Ubuntu の wpa_supplicant 2.10 が入っています。この版は、既定では SAE の hash-to-element（H2E）を使わず、hostap 2.11/2.12 の SAE の修正も入っていません。fork は、Ubuntu のパッケージにその修正を入れ、既定値を `sae_pwe=2` にして作り直した `wpa3/wpa_supplicant` を同梱します（[commaai/agnos-builder#629](https://github.com/commaai/agnos-builder/pull/629)）。これで、AP が H2E を広告していれば、SAE で H2E を使います。NetworkManager の動作は変わらず、WPA2/WPA3 混在のネットワークとホットスポットは WPA2-PSK のままです。

ランチャーは起動のたびに、これを `/usr/sbin/wpa_supplicant` に bind mount して、サービスを再起動します。ただし、次の場合に限ります。

* 純正バイナリが、そのビルド用に記録した SHA-256 と一致する（手動ビルドの対象は Ubuntu の `2:2.10-21ubuntu0.4`）。
* 修正版が起動できる（`wpa_supplicant -v`）。
* その端末で、以前に失敗していない。

15 秒以内に修正版がサービスとして動いていなければ、ランチャーは bind mount を外して純正を起動し直します。起動後に修正版が異常終了した場合も、`/run` に置いた systemd の一時設定が同じように戻します。失敗は `/data/wpa3_supplicant_failed` に `<sha256> <理由>` の形で記録し、起動時の失敗 1 回、または異常終了 3 回で、その端末では差し替えをやめます。system パーティションには何も書き込まないので、fork をやめて再起動すれば純正に戻ります。手動で差し替えを止めるには、このファイルに `<wpa3/wpa_supplicant の sha256> start` という行を足して再起動してください。


An auto-built wpa_supplicant is used only if the stock binary matches; on failure the device keeps stock. The system image is probed before selecting an override. A rebuilt binary must pass its source, reproducibility, ABI and CI checks, including the separately enabled hwsim result gate. These checks are not a device test; automatic wpa_supplicant builds are published without device testing.

自動ビルドの wpa_supplicant は、純正バイナリが一致する場合だけ使い、失敗した端末では純正を使います。system イメージを調べてから差し替えを選びます。再ビルドしたバイナリには、ソース、再現性、ABI、CI、および別途有効にする hwsim 結果の確認が必要です。これらは実機テストではなく、自動ビルドの wpa_supplicant は実機テストなしで公開します。


Nightly builds
------

The nightly runs every day from a scheduled job on the owner's own computer (see [Where the nightly runs](#where-the-nightly-runs)), normally twice: a main run and a catch-up run later the same day. The catch-up normally finishes after the cheap per-branch marker checks because the first run left matching evaluation markers. It still publishes when upstream or the follow mode changed between the two runs. One run processes all four branches sequentially in one shared bare repository, reusing common Git objects. Each branch runs independently; a held or failed branch does not stop the others, but makes the run fail. A manual **Nightly WPA3** run on GitHub Actions does the same work.

Before fetching full upstream contents, a run on `refs/heads/wpa3-ci` can skip a branch whose evaluation marker at `refs/wpa3-evaluated/<branch>` matches the checked-out `wpa3-ci` HEAD, follow mode, upstream SHA and current published fork commit. The marker is written only after a full latest-upstream evaluation publishes successfully or confirms identical inputs, and closes resolved issues successfully. Changes to `wpa3-ci`, the follow mode, upstream or the published fork commit trigger a full evaluation and republication when needed. A held branch gets no new marker, and a rollback changes the fork commit so the old marker no longer matches; the next run evaluates fully. Run history and issue state are not skip evidence. Otherwise, `scripts/pins.py` first resolves the pin in a temporary blobless repository; pending branches stop before the full fetch. After the full fetch, the pin must be byte-identical, and the existing exact `WPA3-Inputs` check still skips unchanged inputs. Manual `force` runs bypass both skips; withdrawal uses the published upstream and always fetches the published fork with its parent.

comma's branches are squashed orphan commits, so each build is a new commit on top of theirs, and nothing is merged. Builds are deterministic: the same inputs always produce the same commit SHA. Unchanged branches keep their published commits.

nightly は、所有者のパソコンで定期実行するジョブから毎日実行します（[Where the nightly runs](#where-the-nightly-runs) を参照）。通常は 1 日 2 回で、取りこぼしに備えて同じ日のあとの時間にもう一度実行します。2 回目は通常、最初の実行が残した評価マーカーが一致するため、負荷の小さいブランチごとのマーカー確認だけで終了します。2 回の実行の間に upstream や follow モードが変わっていれば、公開も行います。1 回の実行で、共通の bare リポジトリで Git オブジェクトを使い回しながら、4 ブランチを順に処理します。各ブランチは独立して実行し、保留や失敗があっても残りを続けますが、実行全体は失敗になります。GitHub Actions で **Nightly WPA3** を手動で実行しても、同じ処理をします。

upstream 全体を取得する前に、`refs/heads/wpa3-ci` の実行では、`refs/wpa3-evaluated/<branch>` の評価マーカーが、チェックアウトした `wpa3-ci` の HEAD、follow モード、upstream の SHA、公開中の fork のコミットとすべて一致すれば、そのブランチの処理を省略します。マーカーは、最新 upstream を完全に評価して公開に成功するか、入力が同じだと確認し、解決済み issue を閉じる処理にも成功したあとだけ記録します。`wpa3-ci`、follow モード、upstream、公開中の fork のコミットが変われば、完全に再評価し、必要なら再公開します。保留したブランチには新しいマーカーを記録せず、ロールバックでは fork のコミットが変わって古いマーカーと一致しなくなるため、次の実行で完全に評価します。実行履歴や issue の状態は、省略の根拠にしません。それ以外は、まず一時的な blobless リポジトリで `scripts/pins.py` が pin を決め、pending なら全体の取得前に止めます。全体を取得したあとも pin がバイト単位で一致することを確認し、従来の厳密な `WPA3-Inputs` の比較でも同じ入力なら省略します。手動の `force` は両方の省略を無効にします。取り下げでは公開中の upstream を使い、公開中の fork とその親を必ず取得します。

comma のブランチは履歴を 1 つにまとめた親なしのコミットなので、各ビルドはその上に新しいコミットを 1 つ作るだけで、マージはしません。ビルドは再現可能で、入力が同じなら必ず同じコミット SHA になります。変化のないブランチは公開中のコミットを保ちます。

First, `scripts/pins.py` picks the boot image for the upstream `AGNOS_VERSION`. See [AGNOS updates](#agnos-updates). Then the workflow checks:

最初に `scripts/pins.py` が、upstream の `AGNOS_VERSION` に使う boot イメージを決めます（[AGNOS updates](#agnos-updates) を参照）。そのあと、次の項目を確認します。

| check | English                                                                                     | 日本語                                                                                          |
|-------|---------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------|
| G1    | A boot image was resolved for the upstream `AGNOS_VERSION`.                                 | upstream の `AGNOS_VERSION` に使う boot イメージが決まっている。                               |
| G2    | The upstream stock `boot` and `system` hashes match `derived_from`. If the pin records `other_partitions`, every other partition name and `hash_raw` must match as well. | upstream の純正 `boot` と `system` のハッシュが `derived_from` と一致する。pin に `other_partitions` があれば、それ以外のパーティションの名前と `hash_raw` もすべて一致する。 |
| G3    | The upstream `agnos.py` is a Git blob the pin has reviewed (`derived_from.agnos_py_blob`, or one listed in `derived_from.agnos_py_blobs_reviewed`), and the launcher patch for this upstream launcher applies (exactly one of `launcher-wpa3.patch` / `launcher-wpa3-release.patch` / `launcher-wpa3-v0112.patch` / `launcher-wpa3-release-v0112.patch` / `launcher-wpa3-snd.patch` / `launcher-wpa3-noperm.patch`, for trees after openpilot #39485). | upstream の `agnos.py` が pin で確認済みの Git の blob（`derived_from.agnos_py_blob`、または `derived_from.agnos_py_blobs_reviewed` に挙げたもの）で、この upstream のランチャーに対応するパッチが当たる（`launcher-wpa3.patch` / `launcher-wpa3-release.patch` / `launcher-wpa3-v0112.patch` / `launcher-wpa3-release-v0112.patch` / `launcher-wpa3-snd.patch` / openpilot #39485 以降のツリー用の `launcher-wpa3-noperm.patch` のうち、ちょうど 1 つ）。 |
| G4    | The pinned boot image downloads, and its decompressed SHA-256 and size match.               | pin の boot イメージをダウンロードでき、展開後の SHA-256 とサイズが一致する。                   |
| G5    | Exactly one UI patch applies, or is already applied: `ui-wpa3.patch`, or `ui-wpa3-worker.patch` for trees with openpilot #39339 (Wi-Fi requests on one shared worker thread; same WifiManager changes). Then exactly one tethering patch applies: `tethering-nat.patch`, or `tethering-nat-worker.patch` for #39339 trees (the same NAT rule lines on the shared worker thread; upstream's 5 s timer still turns forwarding off). A tethering patch that is already upstream holds. Then one APN candidate applies. AGNOS < 20 uses `apn-auth-release.patch` / `apn-auth-nightly.patch` / `apn-auth-nightly-v0113.patch`; AGNOS >= 20 requires exactly one applicable patch within the explicit `--apn-family nightly|release`: `apn-auth-nightly-agnos20.patch` / `apn-auth-release-agnos20.patch` (pyray), or their `-agnos20-nb.patch` forms (raylib_nb), or `apn-auth-release-agnos20-nb-expmode.patch` for release trees whose `app_ja.po` ends with the Experimental mode strings of comma's 0.11.3 release (2026-11-20; the same changes, only its `app_ja.po` hunk moves to the new end). A pin whose `modem` is `{"override": "none", …}` (AGNOS 20.7) selects no APN patch: `G5: SKIP`. | UI、テザリング、APN の順で適用。UI は `ui-wpa3.patch`、または openpilot #39339（Wi-Fi の処理を 1 本の作業スレッドで行う）以降のツリー用の `ui-wpa3-worker.patch`（WifiManager の変更は同じ）のうち、ちょうど 1 つが当たるか適用済みである必要がある。テザリングは `tethering-nat.patch`、または #39339 以降のツリー用の `tethering-nat-worker.patch`（NAT の規則を足す行と消す行は同じで、共有の作業スレッドで動く。転送を止めるのは upstream の 5 秒のタイマーのまま）のうち、ちょうど 1 つが当たる必要がある。upstream に取り込み済みなら止める。AGNOS 20 未満は従来の 3 候補、20 以上は `--apn-family nightly|release` で指定した系統内で pyray 用の `-agnos20.patch`、raylib_nb 用の `-agnos20-nb.patch`、release では comma の 0.11.3 のリリース（2026-11-20）で `app_ja.po` の末尾に実験モードの文言が加わったツリー用の `apn-auth-release-agnos20-nb-expmode.patch`（変更は同じで、`app_ja.po` の追加位置だけが新しい末尾に移る）のうち、ちょうど 1 つが当たる必要がある。`modem` が `{"override": "none", …}` の pin（AGNOS 20.7）では APN のパッチを選ばない（`G5: SKIP`）。 |
| G9    | AGNOS >= 20 APN auto requires a valid `modem` pin, matching override SHA-256, fixed stdlib import allowlist, and the APN UI + `launcher-modem-agnos20.patch` + `wpa3/modem.py` in the same tree. Missing or mismatched parts hold publication. A pin whose `modem` is `{"override": "none", …}` (AGNOS 20.7) instead requires that neither the APN UI nor `wpa3/modem.py` ships and that `launcher-modem-agnos20.patch` is applied with its three values empty, so the launcher leaves comma's `modem.py` running and records `inactive unpinned`. A pin with no `modem` object still holds. | AGNOS 20 以上の APN auto は、modem pin、ハッシュ、標準ライブラリの import、UI・ランチャー・モデムの同時適用を確認。不一致や不足で公開を止める。`modem` が `{"override": "none", …}` の pin（AGNOS 20.7）では、APN の UI と `wpa3/modem.py` がないこと、`launcher-modem-agnos20.patch` が 3 つの値を空にして入っていることを確かめる。ランチャーは comma の `modem.py` をそのまま動かし、`inactive unpinned` と記録する。`modem` のない pin は、これまでどおり公開を止める。 |
| G6    | The command line tag and the boot image hash still match one to one, compared with the published build. | 公開中のビルドと比べて、コマンドラインのタグと boot イメージのハッシュが 1 対 1 のままである。 |
| G8    | Probed stock supplicant and selected override agree; advisory in off/dryrun and during withdrawal. | 調査した純正 supplicant と差し替え先が一致する。off/dryrun と取り下げ時は警告のみ。 |
| G7    | The bundled `wpa_supplicant` matches its pinned SHA-256 and is an aarch64 ELF, and its license file exists. | 同梱の `wpa_supplicant` が pin の SHA-256 と一致する aarch64 の ELF で、ライセンスのファイルがある。 |

If a check fails, that branch isn't published and keeps its last build. The workflow opens or updates one issue per branch, labeled `nightly-hold` and `branch:<branch>`, and closes it after the next successful build.

After publishing, the workflow checks that installer.comma.ai serves an installer for the branch. If this fails, it opens a `nightly-smoke` issue but keeps the new build.

確認に失敗したブランチは公開せず、前回のビルドのままにします。ワークフローは、`nightly-hold` と `branch:<branch>` のラベルを付けた issue をブランチごとに 1 件作成または更新し、次に公開できたときに閉じます。

公開後は、installer.comma.ai がそのブランチ用のインストーラーを返すかを確認します。失敗した場合は `nightly-smoke` の issue を作りますが、公開した新しいビルドはそのまま残します。


Where the nightly runs
------

GitHub has twice paused Actions on this fork because of the scale of its Actions usage; GitHub limits Actions on forks. So the nightly now runs from a scheduled job (cron or launchd) on the owner's own computer instead of scheduled GitHub Actions. The job starts a copy of `scripts/local_nightly_launcher.sh` kept outside the repository. Each time, the launcher fetches `wpa3-ci` from GitHub, exports exactly that commit and runs `scripts/local_nightly.sh` from the export, never from a working copy. That script does the same work as **Nightly WPA3**: `scripts/publish_branch.sh` for the four branches in order, with the same checks, issues and evaluation markers, then one follow request if any branch is pending. It reads the `WPA3_FOLLOW_MODE` repository variable and publishes nothing if it can't read it. Only one run goes at a time, and each run stops after 90 minutes. The token comes from a private file and reaches `git` and `gh` only through the environment; the runner does not change any git settings. A failure outside the branch checks, or a token that expires within 14 days, opens a `local-runner` issue. The failure issue closes after the next run without failures. If the computer is off or offline, nothing runs and nothing is reported, and the branches stay as they are.

GitHub Actions still runs **Nightly WPA3** by hand (`upstream`, `force`), **Roll back WPA3 nightly**, **Kernel and wpa_supplicant follow** (started by a pending nightly or by hand) and **WPA3 follow admin**. No workflow has a schedule. A manual **Nightly WPA3** run does not wait for a local run, so don't start one while the other is running.

**To pause** publishing for all four branches, run **Roll back WPA3 nightly**, or run `gh workflow disable nightly.yml --repo shunnag/openpilot`. The local runner reads this state before it starts, and `publish_branch.sh` reads it again once for each branch before that branch publishes or records anything, so a disabled **Nightly WPA3** stops the local runner as well. To resume, run `gh workflow enable nightly.yml --repo shunnag/openpilot`. If the state can't be read, nothing is published. The owner can also turn off the scheduled job. **Do not run Roll back WPA3 nightly while a local run is in progress:** the Actions queue that keeps rollback and nightly apart does not cover the local runner.

**If Actions is unavailable**, roll a branch back by hand. Pause first, so that the next run does not publish the newer build again: disable the two workflows if the API still works, or else turn off the scheduled job. Then restore `<branch>-lastgood` with a lease. If `GOOD` is empty, there is nothing to restore.

```sh
B=nightly   # or nightly-chestnut, release-mici-staging, release-tizi-staging
URL=https://github.com/shunnag/openpilot.git
gh workflow disable follow.yml --repo shunnag/openpilot
gh workflow disable nightly.yml --repo shunnag/openpilot
F=$(git ls-remote "$URL" "refs/heads/$B" | awk '{print $1}')
GOOD=$(git ls-remote "$URL" "refs/heads/$B-lastgood" | awk '{print $1}')
git init --bare rollback.git
git -C rollback.git fetch --depth=1 --no-tags "$URL" "$GOOD"
git -C rollback.git push --force-with-lease="refs/heads/$B:$F" "$URL" "$GOOD:refs/heads/$B"
```

To set up the runner, make a folder of its own outside the repository, owned by the user whose scheduler (crontab or launchd agent) runs the job, with mode 700. Copy `scripts/local_nightly_launcher.sh` into it and put `local_nightly.conf` next to it with mode 600 (the keys are listed at the top of the launcher). `WORK_ROOT` must be a folder inside this folder. Keep the token in a file with mode 600, in a mode 700 folder of the same user, for example this one. The launcher refuses to run if any of these is open to other users, has an ACL or is reached through a symlink. It also refuses when a folder above the launcher or token folder belongs to someone other than root or you, or can be written by other users, and, on macOS, when the volume ignores ownership. Then add a cron entry that runs the copy by its absolute path. The launcher logs its own SHA-256, so an old copy is easy to spot; copy it again when it changes. Logs and exports older than 14 days are removed.

The token is a fine-grained personal access token for this repository only, with these repository permissions. With `WPA3_FOLLOW_MODE` at `off` or `dryrun` no branch becomes pending, so Actions can stay read-only; if a follow request is needed and fails, the run opens a `local-runner` issue that says so.

| Permission | Access | Used for | 用途 |
|---|---|---|---|
| Metadata | read-only | required for every fine-grained token | すべての fine-grained トークンに必要 |
| Contents | read and write | push the four branches, `<branch>-lastgood` and the evaluation markers; read the markers | 4 つのブランチ、`<branch>-lastgood`、評価マーカーの push と、マーカーの読み取り |
| Issues | read and write | the `nightly-hold`, `nightly-pending`, `nightly-smoke`, `revoke-blocked` and `local-runner` issues and their labels | `nightly-hold`、`nightly-pending`、`nightly-smoke`、`revoke-blocked`、`local-runner` の issue とラベル |
| Actions | read-only; read and write only for follow mode `state` or `on` | read whether **Nightly WPA3** is enabled (the pause switch); write: start **Kernel and wpa_supplicant follow** for pending branches | **Nightly WPA3** が有効かどうか（公開の停止）の読み取り。書き込みは pending のブランチに follow を起動するときだけ |
| Variables | read-only | read `WPA3_FOLLOW_MODE` | `WPA3_FOLLOW_MODE` の読み取り |

GitHub は、Actions の利用規模を理由に、この fork の Actions を 2 回止めました。GitHub は fork での Actions の利用を制限しています。そこで nightly は、GitHub Actions の定期実行ではなく、所有者のパソコンで定期実行するジョブ（cron または launchd）から動かすことにしました。このジョブは、リポジトリの外に置いた `scripts/local_nightly_launcher.sh` のコピーを起動します。ランチャーは毎回 GitHub から `wpa3-ci` を取得し、そのコミットだけを書き出して、書き出したものから `scripts/local_nightly.sh` を実行します。作業用のチェックアウトからは実行しません。このスクリプトの処理は **Nightly WPA3** と同じです。4 つのブランチに順に `scripts/publish_branch.sh` を実行し、確認、issue、評価マーカーも同じです。pending のブランチがあれば、最後に follow を 1 回だけ要求します。`WPA3_FOLLOW_MODE` はリポジトリ変数から読み、読めなければ何も公開しません。同時に動くのは 1 回分だけで、各実行は 90 分で止めます。トークンは他人が読めないファイルから読み、環境変数だけで `git` と `gh` に渡します。git の設定は変えません。ブランチの確認以外での失敗や、14 日以内に期限が切れるトークンは、`local-runner` の issue で知らせます。失敗の issue は、次に失敗なく終わった実行で閉じます。パソコンの電源が切れていたり、オフラインだったりすると、何も実行せず、何も報告しません。ブランチはそのまま残ります。

GitHub Actions で今も動くのは、手動の **Nightly WPA3**（`upstream`、`force`）、**Roll back WPA3 nightly**、**Kernel and wpa_supplicant follow**（pending の nightly か手動で起動）、**WPA3 follow admin** です。定期実行するワークフローはありません。手動の **Nightly WPA3** は、パソコンでの実行が終わるのを待たないので、片方が動いている間はもう片方を始めないでください。

**公開を止めるには**、**Roll back WPA3 nightly** を実行するか、`gh workflow disable nightly.yml --repo shunnag/openpilot` を実行します。パソコンでの実行は開始時にこの状態を読み、さらに `publish_branch.sh` がブランチごとに、公開や記録の前に 1 回読み直します。そのため、**Nightly WPA3** を無効にすれば、パソコンでの実行も止まります。再開するには `gh workflow enable nightly.yml --repo shunnag/openpilot` を実行します。状態を読めない場合は、何も公開しません。所有者が定期実行のジョブを止めることもできます。**パソコンでの実行中は、Roll back WPA3 nightly を実行しないでください。** ロールバックと nightly を順番に動かす Actions の仕組みは、パソコンでの実行には効きません。

**Actions が使えない場合**は、手作業でブランチを戻します。次の実行で新しいビルドがまた公開されないよう、先に公開を止めます。API が使えれば 2 つのワークフローを無効にし、使えなければ定期実行のジョブを止めます。そのあと、上のコマンドで `<branch>-lastgood` を lease 付きで戻します。`GOOD` が空なら、戻せるビルドはありません。

実行環境を準備するには、リポジトリの外に専用のフォルダーを作ります。所有者は cron または launchd でジョブを動かすユーザーにし、モードは 700 にします。そこに `scripts/local_nightly_launcher.sh` をコピーし、隣に `local_nightly.conf` をモード 600 で置きます（項目はランチャーの先頭に書いてあります）。`WORK_ROOT` は、このフォルダーの中のフォルダーにします。トークンは、同じユーザーのモード 700 のフォルダー（このフォルダーでもかまいません）に、モード 600 のファイルで置きます。どれかがほかのユーザーに開いていたり、ACL があったり、シンボリックリンク経由だったりすると、ランチャーは実行しません。ランチャーやトークンのフォルダーより上のフォルダーが root か自分以外の持ち物だったり、ほかのユーザーが書き込めたりする場合や、macOS でボリュームが所有者を無視する設定の場合も実行しません。最後に、コピーを絶対パスで実行する cron の項目を登録します。ランチャーは自分の SHA-256 をログに書くので、古いコピーはすぐに分かります。ランチャーが変わったら、コピーし直してください。14 日より古いログと書き出したものは削除します。

トークンは、このリポジトリだけを対象にした fine-grained personal access token にし、上の表の権限を許可します。`WPA3_FOLLOW_MODE` が `off` か `dryrun` なら pending のブランチはできないので、Actions は読み取りだけでかまいません。follow の要求が必要になって失敗した場合は、そのことを `local-runner` の issue で知らせます。


AGNOS updates
------

When comma bumps `AGNOS_VERSION`, `scripts/pins.py` resolves the new version in one of four ways:

| mode      | when                                                                                                           | result                                                                   |
|-----------|----------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| `pinned`  | A manual pin or an enabled automatic pin exists for this version.                                                                  | The pinned WPA3 boot image is used.                                      |
| `derived` | The stock kernels are equivalent, the base pin has reviewed the upstream `agnos.py` blob, and its `other_partitions` matches the new manifest. | That pin's WPA3 boot image is reused. The rest of AGNOS is comma's new version. |
| `native`  | comma's new stock kernel already supports SAE and RSNXE (H2E).                                                 | The boot image isn't replaced. The UI patch and the `wpa_supplicant` override are still applied. |
| hold      | Anything else, e.g. the kernel code changed, or a download failed.                                             | Nothing is published. A `nightly-hold` issue explains why.               |

"Same kernel" is checked on the decompressed boot images. The boot header, command line, device tree and kernel config must be identical. In the kernel image, only build identity may differ: the build date strings, the GNU build ID, the autogenerated module signing certificate and the timestamps in the built-in initramfs. Each allowed difference must be at the same place in both images and within a size limit. comma's stock kernels for AGNOS 19.6, 19.7 and 19.8 all pass the kernel check. Before reusing a kernel, the resolver also compares every partition except `boot` and `system` with the base pin's `derived_from.other_partitions`. A missing review, a changed `hash_raw`, or an added or removed partition holds publication. A `derived` pin inherits that review and reuses a kernel from a different AGNOS system image; that pairing itself is not device-tested, even if the original kernel was tested.

The `native` check looks for four SAE log strings and the RSNXE log string in comma's kernel. A partial match, or SAE without RSNXE, holds the nightly.

With automatic kernel publishing enabled, a changed kernel becomes pending and requests follow. Otherwise it holds for a manual pin. Pending issues become red holds after 48 hours (a rate deferral gets until its deadline plus 48 hours), or immediately when follow records a hold.

A pin's `derived_from.agnos_py_blob` is the Git blob of comma's `agnos.py` the pin was made for. When comma changes `agnos.py` without changing what the launcher relies on (the `--verify` and `--swap` arguments, the exit codes and the flashing flow), the new blob is added to the pin's optional `derived_from.agnos_py_blobs_reviewed` list after the diff is reviewed, and branches on either blob pass G3. A `derived` pin accepts the same blobs, with the upstream's blob as its `agnos_py_blob`, and kernel follow's K0 accepts the newest pin's blobs. The list is left out of `WPA3-Inputs`, so adding a reviewed blob does not rebuild a published commit. The 20.6 pin lists `124f74ef…` (openpilot #39508: a named logger and `sys.exit`; see [publication details](follow/PUBLISHING.md#agnospy-review-and-launcher-forms)).

comma が `AGNOS_VERSION` を上げると、`scripts/pins.py` は新しいバージョンを次の 4 通りのどれかで扱います。

| モード    | 条件                                                                                           | 結果                                                                            |
|-----------|------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| `pinned`  | この版の手動 pin または有効な自動 pin がある。                                             | pin の WPA3 boot イメージを使う。                                               |
| `derived` | 純正カーネルが同等で、`agnos.py` が元の pin で確認済みの blob であり、`other_partitions` が新しい manifest と一致する。 | その pin の WPA3 boot イメージを使い回す。ほかの AGNOS は comma の新しいもの。 |
| `native`  | comma の新しい純正カーネルが、すでに SAE と RSNXE（H2E）に対応している。                     | boot イメージは差し替えない。UI のパッチと `wpa_supplicant` の差し替えは続ける。 |
| 保留      | それ以外（カーネルのコードが変わった、ダウンロードに失敗した、など）。                       | 公開しない。`nightly-hold` の issue で理由を知らせる。                          |

「同じカーネル」かどうかは、展開した boot イメージで判定します。boot のヘッダー、コマンドライン、デバイスツリー、カーネル設定は完全に一致している必要があります。カーネル本体で違ってよいのは、ビルドのたびに変わる情報だけです。具体的には、ビルド日時の文字列、GNU の build ID、自動生成されるモジュール署名用の証明書、組み込みの initramfs に入る時刻です。許容する違いは、どちらのイメージでも同じ位置にあり、決められた大きさに収まっていなければなりません。comma の AGNOS 19.6、19.7、19.8 の純正カーネルは、どれもこの判定を通ります。カーネルを使い回す前に、`boot` と `system` 以外の全パーティションを元の pin の `derived_from.other_partitions` と照合します。この記録がない場合や、`hash_raw` の変更、パーティションの追加・削除があった場合は、公開を保留します。`derived` の pin はその記録を引き継ぎ、別の AGNOS system イメージ用のカーネルを使い回します。元のカーネルが確認済みでも、新しい組み合わせ自体は実機で確認していません。

`native` の判定では、comma のカーネルに SAE のログ文字列 4 つと、RSNXE のログ文字列があるかを調べます。一部だけの場合や、SAE だけで RSNXE がない場合は、公開を止めます。

pin の `derived_from.agnos_py_blob` は、その pin を作ったときの comma の `agnos.py` の Git の blob です。comma が `agnos.py` を変えても、ランチャーが頼っている部分（`--verify` と `--swap` の引数、終了コード、書き込みの手順）が変わっていなければ、差分を確認したうえで、新しい blob を pin の `derived_from.agnos_py_blobs_reviewed`（省略できるリスト）に加えます。こうすると、どちらの blob のブランチも G3 を通ります。`derived` の pin も同じ blob を受け入れ、upstream の blob を自分の `agnos_py_blob` にします。カーネルの追従の K0 も、最新の pin の blob を受け入れます。このリストは `WPA3-Inputs` に含めないので、確認済みの blob を加えても、公開済みのコミットは作り直しになりません。20.6 の pin には `124f74ef…`（openpilot #39508。ロガーの名前と `sys.exit` だけの変更）を挙げています（[公開の詳細](follow/PUBLISHING.md#agnospy-review-and-launcher-forms) を参照）。

カーネルの自動公開が有効なら、カーネル変更時は pending として follow を要求します。それ以外は手動の pin が必要です。pending は 48 時間後（公開間隔による延期は期限の 48 時間後）、または follow が hold を記録した時点で赤い hold の issue になります。


Maintenance
------

* **New boot images:** a replacement boot image needs a new command line tag (e.g. `wpa3.sae=2`), a new release tag and a new pin. The launcher only checks the tag, so a tag must always mean exactly one boot image. `pins.py` rejects pins that break this, and G6 compares against the published build.
* **Orphan commits:** publishing assumes comma's branches are orphan commits. If that changes, the nightly is held.
* **Scheduled runs:** no workflow has a schedule; the nightly runs from the owner's computer (see [Where the nightly runs](#where-the-nightly-runs)). If the nightly stops, look for a `local-runner` issue, check the runner's log and check that **Nightly WPA3** is enabled. A manual **Nightly WPA3** run still works.
* **Setting up a fork:** upload the boot image to the release named in `agnos/pins.json`, make `wpa3-ci` the default branch, enable Actions and Issues, then run **Nightly WPA3** manually. A manual run builds all four branches. `force` rebuilds even if the inputs haven't changed, but it doesn't skip any checks. For daily runs, set up the local runner (see [Where the nightly runs](#where-the-nightly-runs)).

* **boot イメージの差し替え:** 新しい boot イメージには、新しいコマンドラインのタグ（例: `wpa3.sae=2`）、新しいリリースタグ、新しい pin が必要です。ランチャーはタグしか見ないため、1 つのタグは必ず 1 つの boot イメージを指すようにします。これに反する pin は `pins.py` が受け付けず、G6 は公開中のビルドとも照らし合わせます。
* **親なしのコミット:** 公開の仕組みは、comma のブランチが親なしのコミットであることを前提にしています。この前提が崩れた場合は、公開を止めます。
* **定期実行:** 定期実行するワークフローはありません。nightly は所有者のパソコンから実行します（[Where the nightly runs](#where-the-nightly-runs) を参照）。nightly が止まった場合は、`local-runner` の issue、実行環境のログ、**Nightly WPA3** が有効かどうかを確認してください。手動の **Nightly WPA3** は今も使えます。
* **fork の準備:** `agnos/pins.json` に書かれたリリースに boot イメージをアップロードし、`wpa3-ci` を既定のブランチにします。Actions と Issues を有効にしてから、**Nightly WPA3** を手動で実行します。手動実行でも 4 つすべてのブランチを作ります。`force` を付けると入力が変わっていなくても作り直しますが、確認は省略しません。毎日の実行には、パソコンでの実行環境を準備します（[Where the nightly runs](#where-the-nightly-runs) を参照）。


Automatic kernel builds
------

The owner controls `WPA3_FOLLOW_MODE`: `off` → `dryrun` → `state` → `on`. In `on`, all four allowed branches, including `release-tizi-staging`, adopt a new automatic pin in the same run. Automatic releases are prereleases and do not become GitHub's latest release. They are published without any device test. Each release carries its exact pin, gate output, toolchain URL and SHA-256, asset names, baseline device type and supplicant status in `provenance.json`; release notes and the status block are rendered from that evidence.

所有者が `WPA3_FOLLOW_MODE` を `off` → `dryrun` → `state` → `on` の順に切り替えます。`on` では、`release-tizi-staging` を含む許可済みの 4 ブランチすべてが、同じ実行で新しい自動 pin を採用します。自動リリースは prerelease として実機テストなしで公開し、GitHub の latest にはしません。各リリースの `provenance.json` に、正確な pin、確認結果、ツールチェーンの URL と SHA-256、ファイル名、基準とした実機の種類、supplicant の状態を記録し、リリースノートと状態欄をその記録から生成します。

| Checks | English | 日本語 |
|---|---|---|
| K0–K2 | Input shape, source discovery and trusted recipe. | 入力形式、ソースの特定、信頼するビルド手順。 |
| K3–K4, K4(e), K4(f) | Limited changes from a tested baseline, including Wi-Fi dependencies and device trees. | 確認済みの基準からの変更範囲、Wi-Fi の依存ファイルとデバイスツリー。 |
| K5–K8, K7b | Stock rebuild identity, patch proof, configuration and changed objects; Wi-Fi object identity remains advisory until qualified. | 純正再ビルドの一致、パッチ、設定、変更したオブジェクト。Wi-Fi オブジェクトの一致は適格性確認までは参考情報。 |
| K9–K11 | Image integrity and format, unique reserved tags, and a verified stock revert image. | イメージの整合性と形式、重複しない予約済みタグ、確認済みの純正への復帰イメージ。 |
| K12–K13 | Brakes, global publication limit and immutable release verification. | 停止条件、全体の公開間隔、変更不能なリリースの検証。 |

The global limit is one automatic kernel per 7 days and at most 3 untested kernels in a row. Failures open `follow-hold`; risk holds may produce a draft for owner review, while integrity failures cannot be approved. Held inputs retry after 7 days or a gate change (source discovery also retries when relevant refs change). A yellow `nightly-pending` means a branch has requested follow, not that it published. The public signing key verifies integrity, not who built the image. Nightly's G1–G8 checks still apply.

全体の制限は自動カーネルを 7 日に 1 回まで、実機未確認のカーネルを連続 3 回までです。失敗は `follow-hold` で知らせます。リスクによる停止では所有者の確認用 draft を作ることがありますが、整合性の失敗は承認で解除できません。停止した入力は 7 日後か確認コードの変更後に再試行します（ソース特定は関連 ref の変更でも再試行）。黄色の `nightly-pending` は follow を要求した状態で、公開済みという意味ではありません。公開テスト鍵による署名は整合性の確認で、ビルドした人の証明ではありません。nightly の G1〜G8 も適用します。


Rolling back
------

Run **Roll back WPA3 nightly** and pick a branch. It restores `<branch>-lastgood`, the previous build, with a lease, then disables **Nightly WPA3**. This pauses publishing for **all four** branches, including the runs on the owner's computer. If Actions is unavailable, see [Where the nightly runs](#where-the-nightly-runs) for the same steps by hand. A branch, including each release-staging branch, has no `<branch>-lastgood` until its second build; in that case, nothing is changed. To resume, run `gh workflow enable nightly.yml --repo shunnag/openpilot`, or re-enable it from the Actions tab.

Prefer **follow-admin → revoke** with the release tag and a reason for an automatic kernel. It pauses automatic kernels, marks the release WITHDRAWN and dispatches nightly with `upstream=published`. Each affected branch composes its already-published upstream with comma's kernel for the same AGNOS version and the reserved revert tag. This does not downgrade AGNOS. A bad release does not replace `-lastgood`. No issue label triggers withdrawal. Offline devices need another network or [flash.comma.ai](https://flash.comma.ai). **Roll back WPA3 nightly** also disables follow; restoring `-lastgood` may restore another untested kernel or downgrade AGNOS, which has not been tested.

自動カーネルは **follow-admin → revoke** でリリースタグと理由を指定して取り下げる方法を優先してください。自動公開を停止し、リリースを WITHDRAWN にして、`upstream=published` で nightly を実行します。影響する各ブランチは、公開中の upstream に同じ AGNOS 用の comma のカーネルと予約済みの復帰タグを組み合わせます。AGNOS のダウングレードはしません。問題のあるリリースで `-lastgood` を上書きしません。issue のラベルでは取り下げを起動しません。オフラインの端末には別のネットワークか [flash.comma.ai](https://flash.comma.ai) が必要です。**Roll back WPA3 nightly** は follow も無効にします。`-lastgood` への復元では別の未確認カーネルに戻る場合や、未確認の AGNOS ダウングレードになる場合があります。

To go back to comma's openpilot, reinstall it from comma's URL. **The WPA3 kernel stays** until comma's next AGNOS version bump, because openpilot only reflashes AGNOS when the version changes. To remove it right away, reflash AGNOS from [flash.comma.ai](https://flash.comma.ai).

**Roll back WPA3 nightly** を実行し、戻すブランチを選びます。そのブランチの 1 つ前のビルド（`<branch>-lastgood`）を lease 付きで戻したあと、**Nightly WPA3** を無効にします。これで、所有者のパソコンでの実行も含め、**4 つすべてのブランチ** の公開が止まります。Actions が使えない場合に手作業で行う手順は、[Where the nightly runs](#where-the-nightly-runs) を参照してください。release-staging の各ブランチも、2 回目のビルドまでは `<branch>-lastgood` がないため、その場合は何も変更しません。再開するには `gh workflow enable nightly.yml --repo shunnag/openpilot` を実行するか、Actions の画面から有効に戻してください。

comma の openpilot に戻すには、comma の URL から入れ直します。openpilot はバージョンが変わったときにしか AGNOS を書き直さないため、**WPA3 カーネルは** comma が次に AGNOS のバージョンを上げるまで **残ります**。すぐに消したい場合は、[flash.comma.ai](https://flash.comma.ai) で AGNOS を書き直してください。


Development
------

The compose and pin scripts need only Python 3 (standard library), git and bash. Each tree is composed in a bare repository with a temporary index, so nothing is checked out, and LFS objects are never downloaded or pushed. `.github/workflows` is removed from the composed tree. A post-check verifies that only the expected files changed: the launcher, `launch_env.sh`, `updated.py`, the manifest, `agnos.stock.json`, the three UI files and `wpa3/wpa_supplicant` with its license file. The tethering test file may change only when the tethering patch was applied, and the ten APN files (`modem.py`, `apn_auth_store.py`, the two `modem_status.py`, the status dialog, the two network settings files, `keyboard.py` and the translations) only when an APN patch was applied. Every changed `.py` file gets a Python compile check. In `native` mode the manifest and `agnos.stock.json` stay unchanged.

The tests need the reference files in the gitignored `ref/nightly-chestnut/`, `ref/release-staging/` and `ref/apn-auth/`; missing fixtures fail the tests. The upstream SHA each fixture came from is in its `UPSTREAM_SHA`. The existing stock/WPA3 comparison tests run only when `WPA3_REAL_BOOTS_DIR` points to a folder of images named `boot-<sha256>.img`.

`bootimg.py` additionally requires the `openssl` CLI. It parses, repacks and verifies Android v0 images with 4096-byte pages and no external ramdisk or second stage. Its synthetic tests run offline; the repacker and rebuild reference tests also run when `/Volumes/agnos` is mounted. `kernel_equiv.py` defaults to `--mode stock`, which is the comparator used by the pin resolver. `--mode rebuild` additionally permits DTB reordering (preserving duplicates) and bounded changes to `proc_banner`.

compose と pin のスクリプトに必要なのは、Python 3（標準ライブラリのみ）、git、bash だけです。ツリーは bare リポジトリと一時的なインデックスだけで組み立てるので、作業ツリーへの展開も、LFS オブジェクトのダウンロードや push も行いません。組み立てたツリーからは `.github/workflows` を取り除きます。そのうえで、想定したファイル以外が変わっていないことを事後に確認します。想定しているのは、ランチャー、`launch_env.sh`、`updated.py`、manifest、`agnos.stock.json`、UI の 3 ファイル、`wpa3/wpa_supplicant` とそのライセンスのファイルです。テザリングのテストのファイルはテザリングのパッチを当てた場合だけ、APN の 10 ファイル（`modem.py`、`apn_auth_store.py`、2 つの `modem_status.py`、状態の画面、ネットワーク設定の 2 ファイル、`keyboard.py`、翻訳）は APN のパッチを当てた場合だけ、変更を許可します。変更された `.py` ファイルは、すべてコンパイル確認を行います。`native` モードでは、manifest と `agnos.stock.json` は変えません。

テストには、git の管理対象外の `ref/nightly-chestnut/` と `ref/release-staging/` にある参照ファイルが必要です。参照ファイルがなければ、テストは失敗します。参照元の upstream の SHA は、それぞれの `UPSTREAM_SHA` にあります。既存の stock/WPA3 比較テストは、`WPA3_REAL_BOOTS_DIR` に `boot-<sha256>.img` という名前のイメージを置いたフォルダーを指定したときだけ実行されます。

`bootimg.py` には追加で `openssl` CLI が必要です。4096 バイトのページを使い、外部 ramdisk と second stage のない Android v0 イメージを解析・再パック・署名検証します。合成データのテストはオフラインで実行され、`/Volumes/agnos` がマウントされていれば再パックと再ビルド比較の参照テストも実行されます。`kernel_equiv.py` の既定値は pin resolver と同じ `--mode stock` です。`--mode rebuild` は、重複を保持した DTB の並べ替えと、範囲を制限した `proc_banner` の変更も許容します。

```sh
export GIT_LFS_SKIP_SMUDGE=1 GIT_LFS_SKIP_PUSH=1
python3 -m unittest discover -s scripts -p 'test_*.py' -v   # Python 3.11 or later (CI uses 3.12)
python3 scripts/pins.py --repo /path/to/upstream.git --upstream <U> --out pin.json
python3 scripts/gates.py --repo /path/to/upstream.git --upstream <U> --pin-file pin.json --skip-download [--published <F>]
python3 scripts/compose.py --repo /path/to/upstream.git --upstream <U> --pin-file pin.json
python3 scripts/kernel_equiv.py <base boot.img> <new boot.img>
python3 scripts/kernel_equiv.py --mode rebuild <stock boot.img> <rebuilt boot.img>
python3 scripts/bootimg.py selftest <boot.img> --key <private.pem>
python3 scripts/bootimg.py verify <boot.img> --pubkey <public.pem>
python3 scripts/bootimg.py tag <boot.img> --tag wpa3.sae=4 --key <private.pem> --out <tagged.img>
```

For AGNOS >= 20, `--apn auto` uses `apn-auth-*-agnos20.patch` for pyray or `apn-auth-*-agnos20-nb.patch` for raylib_nb (#39193) and ships `launcher-modem-agnos20.patch` with `wpa3/modem.py`. comma's 0.11.3 release (2026-11-20) adds four Experimental mode entries to the end of `app_ja.po`, so release trees from it take `apn-auth-release-agnos20-nb-expmode.patch`: the same change, with only its `app_ja.po` hunk moved after those entries. `publish_branch.sh` passes `--apn-family nightly` for `nightly` and `nightly-chestnut`, and `--apn-family release` for `release-*-staging`. Local master tests default to nightly. Exactly one patch within the family must apply; the `prebuilt` marker is present in both families and is not used. A release-staging tree with the 0.11.2 UI holds at G5 until a matching release form exists. G9 verifies the complete pinned bundle. The old APN family and frozen legacy composer digest retain byte-identical AGNOS < 20 outputs. The optional modem pin fields and runtime fallback are documented in [PUBLISHING](follow/PUBLISHING.md#agnos-20-apn-patch-registry-and-modem-pin); the real `20.1` pin uses `agnos-20.1-wpa3.4` / `wpa3.sae=4`. Its system hash is `7300706856…`. The real `20.2` pin uses `agnos-20.2-wpa3.5` / `wpa3.sae=5`, with system `8faed425…`. AGNOS 20.2's kernel only drops 3 latency tracers (comma #148). The `20.5` pin uses `agnos-20.5-wpa3.6` / `wpa3.sae=6`, built on comma's 20.5 kernel `d3b4243e2`, with system `193e949c…`. **It has not been device-tested yet.** Since AGNOS 20.4 the stock `/usr/comma/modem.py` is `9e35f0d5…` (agnos-builder #711: modem.py now links `/dev/modem_at0|1` itself), and 20.5 keeps it, so this pin ships `userspace/modem/agnos-20.5/modem.py`, the same override merged onto the new stock. Pins 20.1 and 20.2 keep `userspace/modem/agnos-20/modem.py`. The `20.6` pin (openpilot #39314) uses `agnos-20.6-wpa3.7` / `wpa3.sae=7`, built on comma's 20.6 kernel `e88ac80cc` (`d3b4243e2` plus the glink SSR race fix, comma #156; agnos-builder `5b865b6c`), with stock boot `2388598c…` and system `ec939431…`. The pinned image was device-tested on one comma four on 2026-11-15, on a tree composed from comma's `nightly-chestnut` `acbcc9ea` with the fork's changes, including `ui-wpa3-worker.patch` and `tethering-nat-worker.patch`. The launcher updated the device from 20.3, with boot and system from a computer over USB. On each of 3 boots: SAE with PMF and H2E from boot, the modem override with LTE, and no subsystem restarts or glink errors. Also checked: the patched `wpa_supplicant`, the Wi-Fi settings, and the hotspot with a phone (a quick off/on, and the rule removed after off). A power cycle, WPA2-PSK on a mixed WPA2/WPA3 AP and the memory and task limits were checked only on 2026-11-14, with an earlier build of the image (same kernel source and config, different build identity) on a test tree built from comma's master. Not tested: an update through `updated.py` or over Wi-Fi, APN authentication (CHAP/PAP), the eSIM screen and the new AT-lock wait, driving, and the comma 3X. AGNOS 20.6's stock `modem.py` is `71b602d8…` (agnos-builder #761: `_at` waits for the AT lock while initializing), so this pin ships `userspace/modem/agnos-20.6/modem.py` (`9a1f52fc…`): the 20.5 override plus exactly that stock change. Trees that still set AGNOS 20.5 keep resolving to the unchanged `20.5` pin; its release is not uploaded, so they hold at G4. AGNOS 20 (`51d33446…`) was withdrawn upstream because it had no display. Its release asset is not yet published, so offline checks use `--skip-download`; production download validation is unchanged. The `20.7` pin (openpilot #39488, a draft) uses `agnos-20.7-wpa3.8` / `wpa3.sae=8`, with stock boot `7f0efff9…` and system `c41b3d24…` (agnos-builder `c467c5e2`; 20.7 also brings a new XBL and ABL, which pins do not record). **It has not been device-tested.** Its release is not uploaded yet, so a 20.7 tree holds at G4. The stock `wpa_supplicant` and `modem.service` are those of 20.6. comma's 20.7 `modem.py` (`3d4197b2…`) replaced pppd with the modem's own data call on its USB Ethernet (`wwan0`), so this pin's `modem` is `{"override": "none", "stock_sha256": "3d4197b2…", "service_sha256": "371ce234…"}`: the fork ships no override and leaves the APN UI out (`WPA3-APN-Patch: off (AGNOS 20.7 pins no modem override)`), and the launcher records `inactive unpinned`. The noperm launcher uses the composer digest from `3b86d757b`. The no-modem-override selection uses the digest from `0c6660e4f`.

AGNOS 20 以上では、`--apn auto` は pyray 用の `apn-auth-*-agnos20.patch` または raylib_nb 用の `apn-auth-*-agnos20-nb.patch`（#39193）と、専用ランチャー、`wpa3/modem.py` を同時に適用します。comma の 0.11.3 のリリース（2026-11-20）では `app_ja.po` の末尾に実験モードの文言が 4 つ加わったため、その release のツリーには、同じ変更で `app_ja.po` の追加位置だけをその後ろに移した `apn-auth-release-agnos20-nb-expmode.patch` を使います。publisher は nightly 系に `--apn-family nightly`、`release-*-staging` に `--apn-family release` を渡し、その系統内でちょうど 1 つの候補が当たる必要があります。ローカルの master は nightly が既定です。`prebuilt` は両方に存在するため判定には使いません。0.11.2 の UI を持つ release-staging は、対応する release パッチができるまで G5 で HOLD します。G9 が全体を確認します。20 未満では従来の出力と入力ハッシュを維持します。modem pin の項目と純正モデムへの復帰は [PUBLISHING](follow/PUBLISHING.md#agnos-20-apn-patch-registry-and-modem-pin) を参照してください。実際の `20.1` pin（`agnos-20.1-wpa3.4` / `wpa3.sae=4`）と調査済み system（`7300706856…`）の記録を追加しています。実際の `20.2` pin は `agnos-20.2-wpa3.5` / `wpa3.sae=5`、system は `8faed425…` です。20.2 の kernel の変更は遅延トレーサー 3 行の削除のみです（comma #148）。`20.5` の pin は `agnos-20.5-wpa3.6` / `wpa3.sae=6` で、comma の 20.5 の kernel `d3b4243e2` から作り、system は `193e949c…` です。**まだ実機で確認していません。**AGNOS 20.4 から純正の `/usr/comma/modem.py` は `9e35f0d5…` です（agnos-builder #711：`/dev/modem_at0|1` を modem.py 自身が作ります）。20.5 も同じため、この pin は、同じ override を新しい純正ファイルにマージした `userspace/modem/agnos-20.5/modem.py` を使います。20.1 と 20.2 の pin は `userspace/modem/agnos-20/modem.py` のままです。`20.6` の pin（openpilot #39314）は `agnos-20.6-wpa3.7` / `wpa3.sae=7` で、comma の 20.6 の kernel `e88ac80cc`（`d3b4243e2` に glink の SSR 時の競合の修正 comma #156 を加えたもの。agnos-builder `5b865b6c`）から作り、純正 boot は `2388598c…`、system は `ec939431…` です。pin のイメージは、2026-11-15 に comma four 1 台で実機確認しました。ツリーは、comma の `nightly-chestnut` `acbcc9ea` に fork の変更（`ui-wpa3-worker.patch` と `tethering-nat-worker.patch` を含む）を加えて組んだものです。ランチャーが 20.3 から更新し、boot と system はパソコンから USB 経由で渡しました。3 回の起動のそれぞれで、起動直後からの PMF と H2E を使う SAE、modem の override と LTE、サブシステムの再起動と glink のエラーがないことを確かめました。ほかに、修正版の `wpa_supplicant`、Wi-Fi の設定、スマホからのテザリング（すばやい切り替えと、切ったあとに規則が消えること）も確かめました。電源の入れ直し、WPA2/WPA3 両対応の AP への WPA2-PSK、メモリとタスク数の上限は、2026-11-14 に、イメージの以前のビルド（カーネルのソースと設定は同じで、ビルドの識別情報だけが違うもの）と comma の master から作ったテスト用のツリーで確かめただけです。確かめていないもの：`updated.py` や Wi-Fi での更新、APN の認証（CHAP/PAP）、eSIM の画面と新しい AT のロック待ち、走行、comma 3X。20.6 の純正 `modem.py` は `71b602d8…` です（agnos-builder #761：初期化中は `_at` が AT のロックを待ちます）。この pin は、20.5 の override にこの純正の変更だけを加えた `userspace/modem/agnos-20.6/modem.py`（`9a1f52fc…`）を使います。AGNOS 20.5 のままのツリーは、変更していない `20.5` の pin を使い続けます。この pin の release はアップロードしていないため、G4 で止まります。AGNOS 20（`51d33446…`）は画面が表示されないため upstream で取り下げられました。release の boot asset は未公開のため、オフライン確認は `--skip-download` を使います。公開時のダウンロード検証は省略しません。`20.7` の pin（openpilot #39488、draft）は `agnos-20.7-wpa3.8` / `wpa3.sae=8` で、純正 boot は `7f0efff9…`、system は `c41b3d24…` です（agnos-builder `c467c5e2`。20.7 では XBL と ABL も新しくなりますが、pin には記録しません）。**まだ実機で確認していません。** release はまだアップロードしていないため、20.7 のツリーは G4 で止まります。純正の `wpa_supplicant` と `modem.service` は 20.6 と同じです。comma の 20.7 の `modem.py`（`3d4197b2…`）は、pppd の代わりに、モデム自身が USB の Ethernet（`wwan0`）で通信をつなぎます。そのため、この pin の `modem` は `{"override": "none", "stock_sha256": "3d4197b2…", "service_sha256": "371ce234…"}` です。fork は差し替えを入れず、APN の UI も外し（`WPA3-APN-Patch: off (AGNOS 20.7 pins no modem override)`）、ランチャーは `inactive unpinned` と記録します。composer のハッシュは、noperm のランチャーでは `3b86d757b`、modem の差し替えを外す場合は `0c6660e4f` の値を使います。

`--skip-download` skips G4 and is only for offline tests. `--published` is the currently published fork commit, used by G6. Both `gates.py` and `compose.py` accept `--tether apply|off` and `--apn auto|off`, both defaulting to `off`, plus `--apn-family nightly|release` (default `nightly`, hashed only for AGNOS >= 20). With `apply`, the one matching tethering patch is applied after the UI patch. With `auto`, one APN patch is selected on top of them; AGNOS < 20 requires exactly one applicable candidate. If a patch does not apply, or is already upstream, G5 fails and the branch is held. `compose.py` prints the new commit SHA, then the `WPA3-Inputs` hash. This is the SHA-256 of canonical JSON with the upstream commit, the names and hashes of the chosen launcher and UI patches, the resolved pin (excluding `derived_from.agnos_py_blobs_reviewed` and `derived_from.other_partitions`), the hash of the `wpa_supplicant` license file and the composer digest. The digest is frozen for each existing patch selection, so editing `compose.py` does not rebuild those trees: AGNOS < 20 at bc0d561ee; AGNOS >= 20 at 4a387959c, at 8010c379b for the raylib_nb APN forms and at 5d8835bd7 for `launcher-wpa3-snd.patch` with them, at fe9cfa498 for the #39339 forms, `ui-wpa3-worker.patch` and `tethering-nat-worker.patch`, at 47cddaad1 for `apn-auth-release-agnos20-nb-expmode.patch`, and at 3b86d757b for `launcher-wpa3-noperm.patch`. For `--apn auto` with `"override": "none"` (AGNOS 20.7), the composer digest is frozen at 0c6660e4f. With `--tether apply` it also includes the tethering mode and the chosen tethering patch's SHA-256 (`tethering-nat-worker.patch` adds its name; `tethering-nat.patch` keeps the original two keys), and with `--apn auto` the APN mode, the chosen APN patch's name and its SHA-256; AGNOS < 20 retains the existing inputs JSON regardless of the family option. The commit message also records the resolved pin in a `WPA3-Pin` trailer, immediately followed by `WPA3-Launcher-Patch` with the chosen patch's file name, then `WPA3-Tethering-Patch` (`applied` or `off`) and `WPA3-APN-Patch` (`<file name> applied` or `off`). The author and committer are fixed, and both dates are the upstream commit date.

`--skip-download` は G4 を省略するオプションで、オフラインのテスト専用です。`--published` には公開中の fork のコミットを渡し、G6 で使います。`gates.py` と `compose.py` は `--tether apply|off` と `--apn auto|off` を受け取り、どちらも既定値は `off` です。さらに `--apn-family nightly|release`（既定値は `nightly`）を受け取り、AGNOS 20 以上ではその値を入力ハッシュに含めます。`apply` では、UI のパッチのあとに、当てはまるテザリングのパッチ 1 つを当てます。`auto` では、その上に APN のパッチを 1 つ選びます。AGNOS 20 未満は、適用できる候補がちょうど 1 つである必要があります。パッチが当たらない場合や、upstream に取り込み済みの場合は、G5 が失敗し、そのブランチの公開を止めます。`compose.py` は、新しいコミットの SHA と `WPA3-Inputs` のハッシュをこの順に出力します。このハッシュは、upstream のコミット、選ばれたランチャーパッチと UI パッチの名前とハッシュ、決定した pin（`derived_from.agnos_py_blobs_reviewed` と `derived_from.other_partitions` を除く）、`wpa_supplicant` のライセンスのファイルのハッシュ、composer のハッシュを並べた正規化 JSON の SHA-256 です。composer のハッシュは、既存のパッチの組み合わせごとに固定値なので、`compose.py` を編集してもそれらのツリーは作り直しになりません（AGNOS 20 未満は bc0d561ee、20 以上は 4a387959c、raylib_nb 用 APN パッチでは 8010c379b、それと `launcher-wpa3-snd.patch` の組み合わせでは 5d8835bd7、#39339 用の `ui-wpa3-worker.patch` と `tethering-nat-worker.patch` では fe9cfa498、`apn-auth-release-agnos20-nb-expmode.patch` では 47cddaad1、`launcher-wpa3-noperm.patch` では 3b86d757b の値）。`--apn auto` で modem の差し替えのない pin（`"override": "none"`、AGNOS 20.7）を使う場合は、0c6660e4f の composer のハッシュを使います。`--tether apply` ではテザリングのモードと、選ばれたテザリングのパッチの SHA-256 を（`tethering-nat-worker.patch` ではその名前も。`tethering-nat.patch` は従来の 2 つの項目のまま）、`--apn auto` では APN のモード、選ばれた APN のパッチの名前と SHA-256 も JSON に含めます。AGNOS 20 未満は系統の指定にかかわらず従来の入力 JSON を保ちます。コミットメッセージには、決定した pin を `WPA3-Pin` として記録し、その直後に `WPA3-Launcher-Patch` として選ばれたパッチのファイル名、続けて `WPA3-Tethering-Patch`（`applied` または `off`）と `WPA3-APN-Patch`（`<ファイル名> applied` または `off`）を記録します。author と committer は固定で、日時はどちらも upstream のコミットの日時を使います。


Automatic follow state
------

Bot state commits land on `wpa3-ci`. Use `git pull --rebase` before pushing; never force-push this branch. No workflow has a schedule, so GitHub's 60-day pause of scheduled workflows does not apply. Before enabling automatic publication, the owner should post and pin an announcement for all four branches with the start date and the instructions above for returning to comma's openpilot.

The owner can run **follow-admin** with an action, target and note: `revoke` withdraws an automatic release and pauses publishing; `mark-tested` records the release's tested device (`mici` = comma four, `tizi` = comma 3X); `approve` publishes a risk-hold draft after verification, recording `device_tested=yes|no`; `unpause` clears the pause and its issue mirror; `retry` clears a stock-hash attempt and requests follow. Approval cannot bypass integrity failures. Changing the mode is the owner's separate repository-variable operation. Turning automatic follow off is a brake; it does not undo a kernel. Withdrawn pins still resolve to their stock revert in every mode.

bot の状態コミットは `wpa3-ci` に入ります。push 前に `git pull --rebase` を行い、このブランチを force-push しないでください。定期実行するワークフローはないため、GitHub が 60 日で定期実行を止める決まりは関係しません。自動公開を有効にする前に、所有者が開始日と上記の comma への戻し方を含む、4 ブランチ向けの告知 issue を投稿・固定してください。

所有者は **follow-admin** で操作、対象、メモを指定できます。`revoke` は自動リリースを取り下げて公開を停止し、`mark-tested` は確認した実機（`mici` = comma four、`tizi` = comma 3X）を記録します。`approve` はリスクで停止した draft を再検証して公開し、`device_tested=yes|no` を記録します。`unpause` は停止状態と対応する issue を解除し、`retry` は stock ハッシュの試行記録を消して follow を要求します。承認で整合性の失敗を迂回することはできません。モード変更は別途、所有者がリポジトリ変数を操作します。自動 follow の無効化は停止操作で、カーネルを元に戻す操作ではありません。取り下げた pin は、どのモードでも純正への復帰イメージを選びます。

<!-- wpa3-status:begin -->

`WPA3_FOLLOW_MODE` is currently `off`. / 現在の `WPA3_FOLLOW_MODE` は `off` です。

| Automatic release | Status | Tested devices |
|---|---|---|
| none | No automatic kernel pins | none |

<!-- wpa3-status:end -->
