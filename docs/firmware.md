# Firmware updates

## OTA

Connect the board and open **Firmware**. Select **Check for updates**, then
**Update firmware** when a newer version is available. NodeLink downloads the
signed package from GitHub and handles upload, test boot, reconnect, health
checks, and confirmation. Cancel is shown only while it can safely stop work.

**Update log** expands the detailed log and its export button. Installed and
available versions are shown without source paths or implementation details.

## J-Link Firmware

Use **J-Link Firmware** in the sidebar to install or restore a board through
the DK's onboard debugger. It uses Nordic nrfutil through SEGGER J-Link.

1. Connect the J-Link USB port and select **Find board**.
2. Select the intended probe and **Check for updates**.
3. Acknowledge **Erase board settings**, disconnect BLE, and select **Flash firmware**.

Probe discovery is read-only and can run while BLE is connected. Programming
requires disconnected boards and no active hardware tests or firmware updates.
The tool verifies the chip is nRF54LM20B, writes bootloader and application,
verifies readback, and resets the board.

**Advanced** contains tool location and local firmware selection for offline
recovery. Local files are not part of the normal OTA flow.

## GitHub source

The default source is the private repository **wags058/lumaseq**. It can be
changed under Settings > Firmware updates. The updater checks the latest stable
GitHub Release for a compatible lumaseq-VERSION.nlfw asset. Drafts, prereleases,
source ZIPs, and releases without a compatible package are not installable.

NodeLink reuses GitHub CLI, Git Credential Manager, or GH_TOKEN/GITHUB_TOKEN.
It never opens a sign-in prompt during a background check, stores a token in
application preferences, or includes one in a log. Private repository access
requires an existing GitHub sign-in with repository read permission.

Changing C source alone is not an installable firmware update. Build and publish
a newer signed firmware release after committing and pushing that source.
Before the first release is published, the app reports that no firmware releases
are available; it does not silently use a local build.

## Build and publish

From the LumaSeq repository, after committing/pushing the new VERSION and code:

    python tools/build_release.py --sdk C:\Nordic\v3.4.1 --toolchain C:\ncs\toolchains\4f5b6ad6dd --publish

Use the installed SDK/toolchain paths. --version X.Y.Z+BUILD can prepare the
VERSION change before committing. Run the build again from the committed source
when publishing. The local signing key stays on the PC outside Git.

To review an existing release package without publishing:

    python tools/publish_release.py releases/lumaseq-1.0.2+0.nlfw

Add --publish only to publish it. Publishing requires a clean working tree,
a package built from that exact commit, and the commit pushed to origin/main.
The helper creates a draft, uploads only the signed package, then publishes
the release. It never uploads the private signing key. A failed upload leaves
an unpublished draft. This helper does not install a GitHub Actions runner or
automatically publish every repository commit.

## Update integrity and recovery

Packages contain manifest.json, app.signed.bin, and initial.hex. Downloads are
bounded and checked against GitHub asset size/digest when available, package
checksums, expected version, application and exact board target. Authorization
is removed when following an asset redirect to another host. Verified packages
are cached by repository and asset identity; incomplete files are never selected.

NodeLink checks MCUboot image digest/signature metadata. MCUboot verifies the
cryptographic ECDSA signature before booting. A normal update must have a newer
version and use the signing key trusted by the installed bootloader.

The encrypted SMP transport uses development Just Works pairing. MCUboot uses
swap-with-revert and the application does not auto-confirm itself. Failed health
checks leave the image unconfirmed; a reset can revert. A hung application may
need a manual reset or wired recovery. Wired programming erases settings/bonds;
a stale Windows pairing may need removal afterward.

Development signing keys are created once under
%LOCALAPPDATA%\NodeLink\firmware-keys\lumaseq-ecdsa-p256.pem.
Retain that key for future updates. Production key/access management is separate.

## Validation

Run uv run --extra ai pytest tests. Checks include GitHub version selection,
missing releases/private access, size/digest/version validation, download cache
and cleanup, credential removal on redirects, two-button routing, disconnected
board protection, sidebar-only test navigation, and collapsed advanced controls.

The underlying wired install, BLE update from 1.0.0 to 1.0.1, post-boot checks,
confirmation, and reset rollback were verified on the nRF54LM20B DK. The cleaned
UI was checked in both themes and at minimum window size. Its real private
GitHub check and J-Link probe detection were exercised without reflashing.
