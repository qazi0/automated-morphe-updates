"""Create a token-free Obtainium import from the verified device inventory."""

import argparse
import json
from pathlib import Path
import urllib.parse

from common import ROOT, OFFICIAL_CERT, check_device_config, read_json, require, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--bootstrap", action="store_true", help="Temporarily include YouTube prerelease for first device test")
    parser.add_argument("--device-config", type=Path, default=ROOT / "config/device.json")
    parser.add_argument("--installer", choices=("system", "shizuku"), default="system")
    args = parser.parse_args()
    config = read_json(args.device_config)
    check_device_config(config)
    packages = read_json(args.inventory)["packages"]
    for package in ("app.morphe.manager", "app.revanced.android.gms"):
        require(package in packages and packages[package]["certificate_sha256"] == OFFICIAL_CERT,
                f"Installed {package} is not yet matched to the official feed")
    microg = packages["app.revanced.android.gms"]
    require(type(microg.get("installed_has_launcher")) is bool, "Refresh installed launcher inventory first")
    icon = "icon" if microg["installed_has_launcher"] else "noicon"
    entries = [
        ("app.morphe.manager", "Morphe Manager", "https://github.com/MorpheApp/morphe-manager",
         r"^morphe-manager-[0-9.]+\.apk$", OFFICIAL_CERT, True),
        ("app.revanced.android.gms", "microG", "https://github.com/MorpheApp/MicroG-RE",
         rf"^microg-[0-9.]+-{icon}-arm64-v8a\.apk$", OFFICIAL_CERT, True),
        (config["youtube_package"], "YouTube Morphe", "https://github.com/TEMPLATEOWNER/TEMPLATEREPO",
         r"^youtube-morphe-arm64-v8a\.apk$", config["youtube_certificate_sha256"], False),
    ]
    apps = []
    for package, name, url, pattern, cert, detect in entries:
        settings = {"apkFilterRegEx": pattern, "allowedSigningCertHashes": cert,
                    "versionDetection": detect, "autoApkFilterByArch": False,
                    "includePrereleases": False, "includeDrafts": False, "sortMethodChoice": "date",
                    "installerMode": args.installer, "trackOnly": False, "allowInsecure": False}
        if package == config["youtube_package"]:
            settings["includePrereleases"] = args.bootstrap
        apps.append({"id": package, "url": url, "author": url.split('/')[-2], "name": name,
                     "installedVersion": None, "additionalSettings": json.dumps(settings),
                     "allowIdChange": False})
    require(not args.out.resolve().is_relative_to(ROOT), "Keep local device import outside Git")
    write_json(args.out, {"apps": apps})
    link = "obtainium://apps/" + urllib.parse.quote(json.dumps(apps, separators=(',', ':')), safe="")
    args.out.with_suffix(".link.txt").write_text(link + "\n")
    print(f"Token-free Obtainium import prepared with {args.installer} installer. Background scheduling needs device verification.")


if __name__ == "__main__":
    main()
