# Android setup prompt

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
