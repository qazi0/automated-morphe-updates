# YouTube Morphe auto-updater

Keep YouTube Morphe up to date on your Android phone without downloading and patching each new APK yourself. Your private repository builds a signed update when Morphe supports a new YouTube version or releases new patches. Obtainium checks daily and installs available updates in the background. It also updates Morphe Manager and microG from their official releases.

## Installation

Connect and unlock your phone, open this repository in your coding agent, and paste the prompt below. For a manual installation, follow the steps after the prompt.

```text
Set up automatic YouTube Morphe updates on my Android phone. Use the README
in https://github.com/qazi0/automated-morphe-updates and carry out the steps
through a real private-feed installation and playback test.

1. Check prerequisites. Identify my GitHub login and the intended USB device.
   Verify the Android API, primary arm64-v8a ABI and personal profile (user 0).
   If several phones are connected, ask which to use. Check that stock YouTube,
   YouTube Morphe, Manager and compatible microG are installed. If this is a
   new phone, help me establish a working Manager installation and login first.

2. Prepare my own private build repository with tools/prepare_checkout.py.
   If I already have a private deployment, verify its remote and resume it.
   Keep device inventories and rollback APKs outside Git. Verify the destination
   owner and private visibility before uploading signing secrets.

3. Use Manager's supported UI to export the existing key and YouTube patch
   selection. Match the key's certificate to the installed app and back it up
   privately. Preserve my package name, settings and account. Stop on a signing
   mismatch or unsupported required option. Never uninstall to force an update.

4. Run the tests, provision the private repo and dispatch the first build.
   Inspect the prerelease manifest and actual signed APK. Verify the original
   publisher, patch result, package, version, minimum SDK, ABI, hash and signer.

5. Configure Obtainium for daily checks and silent installation through the
   standard Android installer. Track the private YouTube feed and the official
   stable Manager and microG feeds. Use the matching microG variant. Create a
   separate token scoped to this single repo with read-only Contents and Metadata.
   Let me authenticate personally and choose the expiry. Keep credentials out
   of chat, logs, URLs and Git. Apply the targeted background permissions.

6. Install the prerelease through Obtainium. Confirm Android lists Obtainium
   as installer. Verify the installed hash, advancing video playback, retained
   login and a setting I recognize. Only then record success, promote the
   release and enable stable automatic publication. Apply the stable-only
   Obtainium configuration. Exercise a subsequent background install and check
   Android's timestamp and APK hash. If no update is available, report exactly
   which check still needs one.

7. Keep the signing backup and a working rollback release. Clean only verified
   build-owned staging. Write a local, Git-ignored handoff with the private repo,
   schedule, recovery steps and test results. Give me the build and release links.
```

### Requirements

- An ARM64 Android phone using the primary profile (user 0). Silent updates with the standard installer require Android 12 or later and compatible app target SDKs.
- A working YouTube Morphe installation, stock Google YouTube, official Morphe Manager and MicroG-RE. On a new phone, use Manager to patch and install YouTube once. Check that playback and sign-in work before exporting the key.
- A personal GitHub account with private repository, Actions and Releases access.
- On macOS or Linux, install Git, GitHub CLI, Python 3.11 or later, JDK 21, Android platform-tools and SDK build-tools 36.0.0. Set `ANDROID_HOME` to the SDK directory. Put `adb`, `java`, `keytool` and `jarsigner` on your PATH.

### 1. Prepare your repository

Enable USB debugging and accept the authorization prompt on the phone. Run `adb devices -l` to find its serial and `gh api user --jq .login` to check your GitHub account. Clone the public source with `git clone https://github.com/qazi0/automated-morphe-updates.git` and enter its directory. Run the commands below with your serial and preferred repository name.

```sh
export SERIAL='YOUR_ADB_SERIAL'
export DEST="$(gh api user --jq .login)/my-morphe-builds"
MODEL="$(adb -s "$SERIAL" shell getprop ro.product.model | tr -d '\r')"
adb -s "$SERIAL" shell getprop ro.product.cpu.abilist
adb -s "$SERIAL" shell am get-current-user
python3 tools/prepare_checkout.py --repo "$DEST" --model "$MODEL" --out ../my-morphe-builds
cd ../my-morphe-builds
export RUNTIME="$HOME/.local/share/morphe-updates/$DEST"
umask 077
mkdir -p "$RUNTIME/signing"
```

Check that the first ABI is `arm64-v8a` and the active Android user is `0`. The helper creates a clean starter directory for your phone and account. If you already have a prepared starter, set `SERIAL`, `DEST` and `RUNTIME` to its matching values and continue there.

### 2. Back up the installed apps

The device inventory saves the installed APKs and their signing fingerprints under `$RUNTIME`. Keep this directory on your computer. In the starter directory, create the local device record and inspect the staged files before pushing.

```sh
python3 - <<'PY'
import json, os, subprocess
from pathlib import Path
serial = os.environ["SERIAL"]
model = subprocess.check_output(
    ["adb", "-s", serial, "shell", "getprop", "ro.product.model"], text=True
).strip()
target = Path(os.environ["RUNTIME"]) / "device-target.json"
with target.open("x") as f:
    json.dump({"serial": serial, "model": model, "user": 0}, f)
PY
python3 scripts/probe_device.py --out "$RUNTIME/baseline"
python3 -m unittest discover -s tests -v
git init -b main
git add .
git diff --cached --stat
git commit -m 'Initialize personal Morphe update pipeline'
gh repo create "$DEST" --private --source=. --remote=origin --push
gh repo view "$DEST" --json nameWithOwner,isPrivate
```

If you already created an empty private repository, add it as `origin` and push the initial commit in place of the `gh repo create` command.

### 3. Build your first update

In Manager settings, search for **Signing key**, choose **Export**, and save the key on your computer as `$RUNTIME/signing/Morphe.p12`. Keep an encrypted backup. Android requires the original signing identity to update your installed app in place.

Check the installed package names and certificates in `baseline/inventory.json` under `$RUNTIME`. Compare Manager’s saved YouTube patch selections with the current official bundle. Put any supported overrides in `config/patches.json`. If you use custom patch option values, verify the builder supports them before continuing.

```sh
python3 scripts/provision.py --inventory "$RUNTIME/baseline/inventory.json" \
  --key "$RUNTIME/signing/Morphe.p12" --youtube-package app.morphe.android.youtube \
  --upload-secrets
git add config/device.json config/patches.json
git diff --cached
git commit -m 'Provision verified phone identity and patch selection'
git push -u origin main
gh workflow run updates.yml -R "$DEST"
gh run list -R "$DEST" --workflow updates.yml --limit 3
```

Use your installed package name and pass `--alias` if your key alias differs from `Morphe`. Provisioning checks the exported key against the installed app before uploading the signing secrets. Open the workflow run in GitHub Actions. A successful first build appears under **Releases** as a private prerelease.

### 4. Set up Obtainium

Install the official [Obtainium release](https://github.com/ImranR98/Obtainium/releases) on your phone. In GitHub’s developer settings, create a fine-grained token for **only your build repository**. Give it read-only **Contents** and **Metadata** access. Enter it in Obtainium under **Settings > Source-specific > GitHub access token**.

```sh
python3 scripts/configure_background.py --out "$RUNTIME/background.json"
python3 scripts/obtainium_config.py --inventory "$RUNTIME/baseline/inventory.json" \
  --out "$RUNTIME/bootstrap.json" --bootstrap
adb -s "$SERIAL" push "$RUNTIME/bootstrap.json" /sdcard/Download/morphe-bootstrap.json
```

In Obtainium, open **Settings > Import/export** and import `morphe-bootstrap.json` from Downloads. Choose **System** as the installer. Under **Updates**, set the interval to **1 day** and enable **background silent installs**. Allow notifications. Approve the first Android install prompt for each managed app. Subsequent silent updates depend on Android recognizing Obtainium as its installer.

### 5. Verify and enable automatic releases

Install the YouTube prerelease through Obtainium. Play a video and check a familiar setting and your existing Google account. In `$RUNTIME/observations.json`, record the tested `apk_sha256`, `observed_at`, and an `observation` describing what you saw. The verifier also requires four successful checks: `playback`, `google_login_preserved`, `settings_preserved`, and `obtainium_private_install`. Set each to `true` only after checking it on the phone.

```sh
export TAG='build-REPLACE_WITH_ACTUAL_RELEASE_TAG_SUFFIX'
python3 scripts/record_device_success.py --tag "$TAG" \
  --evidence "$RUNTIME/observations.json" --receipt "$RUNTIME/receipt.json"
gh release edit "$TAG" -R "$DEST" --prerelease=false --latest
```

The verification script pulls the installed APK and compares it with the release manifest. Once verification succeeds, set `initial_device_flow_verified` and `automatic_publication` to `true` in `config/device.json`. Commit and push that change. Regenerate the Obtainium import without `--bootstrap`, transfer it to the phone and apply the stable-release settings. On the next update, check the installed APK hash and Android’s installation timestamp to confirm background installation.

## Update schedule

The default build check runs daily at 04:23 UTC. Change the cron entry in `.github/workflows/updates.yml` to use another time. GitHub skips the build when the inputs match the existing release. Obtainium follows its own daily schedule, which Android can defer while idle. After the first unlock following a reboot, updates can run with the screen locked and USB disconnected.

Obtainium reports update and install results on the phone. The repository’s **Actions** tab shows builds in progress and explains failures.

## Troubleshooting

- **Signing mismatch.** Check the exported Manager key against the installed certificate. Keep the existing app installed while you recover the correct key.
- **Original APK download failed.** Open the failed Actions job and check which base version Morphe recommended. If the provider blocked the download, keep the last working release until a verified original becomes available.
- **Obtainium reports `ERR_CONNECTION_RESET`.** For repeated resets with Cronet, turn off **Settings > Updates > Android certificate store** to try Obtainium’s alternate HTTPS client. This affects all feeds. TLS validation and APK signer checks still apply, but Android-specific certificate and proxy overrides no longer apply.
- **Install confirmation timed out.** Check Android’s installation timestamp and version. The installer can finish after Obtainium stops polling.

For recovery, keep the previous verified release and the signing backup. Pause the YouTube entry if a release fails on your phone. Android may reject a rollback with a lower version code. After a verified installation, `python3 scripts/cleanup.py --receipt "$RUNTIME/receipt.json"` removes eligible build artifacts.
