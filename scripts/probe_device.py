"""Read only. Back up task app APKs and signing certificates outside the checkout."""

import argparse
from pathlib import Path
import re

from common import ROOT, apk_info, read_json, require, run, write_json

PATTERN = re.compile(r"^(?:app\.morphe\.|app\.revanced\.|com\.mgoogle\.|com\.google\.android\.youtube$|dev\.imranr\.obtainium$|moe\.shizuku\.privileged\.api$)")


def target_serial():
    target = read_json(Path.home() / ".local/share/morphe-updates/TEMPLATEOWNER/TEMPLATEREPO/device-target.json")
    require(target["model"] == "TEMPLATEMODEL" and target["user"] == 0, "Expected device user 0 target")
    require(re.fullmatch(r"[A-Za-z0-9]+", target["serial"]), "Invalid explicit device serial")
    return target["serial"]


def adb(*args):
    return run(["adb", "-s", target_serial(), *args])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    require(not output.is_relative_to(ROOT), "Phone inventory and rollback APKs must stay outside Git")
    require(adb("get-state").strip() == "device", "Connect and authorize the target phone")
    require(adb("shell", "am", "get-current-user").strip() == "0", "Personal profile user 0 must be active")
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    props = {}
    for name in ("ro.product.model", "ro.product.cpu.abilist", "ro.build.version.release", "ro.build.version.sdk"):
        props[name] = adb("shell", "getprop", name).strip()
    require(props["ro.product.model"] == "TEMPLATEMODEL", "Connected serial is not the configured model")
    packages = [line.removeprefix("package:").strip() for line in adb("shell", "pm", "list", "packages", "--user", "0").splitlines()]
    packages = sorted(p for p in packages if PATTERN.search(p))
    inventory = {"serial": target_serial(), "user": 0, "hardware": props, "packages": {}}
    for package in packages:
        paths = [x.removeprefix("package:").strip() for x in
                 adb("shell", "pm", "path", "--user", "0", package).splitlines() if x.startswith("package:")]
        require(paths, "Installed package has no accessible APK")
        base = None
        backups = []
        for index, remote in enumerate(paths):
            local = output / package / f"{index}-{Path(remote).name}"
            local.parent.mkdir(parents=True, exist_ok=True)
            adb("pull", remote, local)
            backups.append(str(local))
            if remote.endswith("/base.apk"):
                base = local
        require(base is not None, "No base APK found in package backup")
        info = apk_info(base, complete=False, api_level=int(props["ro.build.version.sdk"]))
        launcher = adb("shell", "cmd", "package", "resolve-activity", "--brief", "--user", "0",
                       "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", package)
        info["installed_has_launcher"] = any(line.strip().startswith(package + "/")
                                              for line in launcher.splitlines())
        installers = adb("shell", "pm", "list", "packages", "--user", "0", "-i", package)
        exact = [line for line in installers.splitlines() if line.startswith("package:" + package + " ")]
        info["installer"] = exact[0].split("installer=", 1)[-1].strip() if exact else None
        info["backups"] = backups
        inventory["packages"][package] = info
    write_json(output / "inventory.json", inventory)
    print(f"Read-only device inventory and APK rollback copies saved outside Git: {output}")
    print("Signing continuity and installed-fork review must precede provisioning.")


if __name__ == "__main__":
    main()
