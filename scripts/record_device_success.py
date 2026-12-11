"""Require observed playback evidence and compare the real installed APK to its release."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import tempfile

from common import ROOT, apk_info, check_device_config, read_json, require, run, write_json
from probe_device import adb


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--owned-temp", type=Path, action="append", default=[])
    args = parser.parse_args()
    require(re.fullmatch(r"build-[0-9a-f]{24}", args.tag), "Expected task-owned build tag")
    require(not args.evidence.resolve().is_relative_to(ROOT) and not args.receipt.resolve().is_relative_to(ROOT),
            "Device evidence must remain outside Git")
    config = read_json(ROOT / "config/device.json")
    check_device_config(config)
    evidence = read_json(args.evidence)
    for field in ("playback", "google_login_preserved", "settings_preserved", "obtainium_private_install"):
        require(evidence.get(field) is True, f"Actual observed {field} evidence required")
    require(evidence.get("observation") and evidence.get("observed_at"), "Record exact actual observation and time")
    require(adb("shell", "am", "get-current-user").strip() == "0", "Expected personal user 0")
    with tempfile.TemporaryDirectory(prefix="morphe-installed-check-") as temp:
        temp = Path(temp)
        run(["gh", "release", "download", args.tag, "-R", "TEMPLATEOWNER/TEMPLATEREPO",
             "--pattern", "manifest.json", "--dir", temp])
        manifest = read_json(temp / "manifest.json")
        require(args.tag == "build-" + manifest["plan"]["fingerprint"][:24], "Manifest tag mismatch")
        require(manifest["output"]["certificate_sha256"] == config["youtube_certificate_sha256"],
                "Release signing identity differs from installed baseline")
        paths = adb("shell", "pm", "path", "--user", "0", config["youtube_package"])
        bases = [line.removeprefix("package:").strip() for line in paths.splitlines() if line.endswith("/base.apk")]
        require(len(bases) == 1, "Expected one installed YouTube base APK")
        installed_path = temp / "installed.apk"
        adb("pull", bases[0], installed_path)
        installed = apk_info(installed_path)
        require(installed == manifest["output"], "Real installed APK differs from the private release")
    require(evidence.get("apk_sha256") == installed["sha256"], "Observation must name the actual tested build hash")
    staging = Path.home() / ".local/share/morphe-updates/TEMPLATEOWNER/TEMPLATEREPO/staging"
    owned = []
    for path in args.owned_temp:
        path = path.resolve()
        require(path.is_relative_to(staging.resolve()) and path != staging.resolve(), "Only task-owned staging can be cleaned")
        require(read_json(path / "morphe-owned.json")["fingerprint"] == manifest["plan"]["fingerprint"],
                "Temporary directory is not owned by this build")
        owned.append(str(path))
    receipt = {"tag": args.tag, "apk_sha256": installed["sha256"],
               "certificate_sha256": installed["certificate_sha256"],
               "fingerprint": manifest["plan"]["fingerprint"], "build": manifest["build"],
               "verified_at": datetime.now(timezone.utc).isoformat(), "owned_temp": owned,
               "evidence": str(args.evidence.resolve())}
    write_json(args.receipt, receipt)
    # This small remote receipt has no phone ID, account names or raw playback traces.
    public_receipt = {key: receipt[key] for key in
                      ("tag", "apk_sha256", "certificate_sha256", "fingerprint", "build", "verified_at")}
    public_receipt["observed_checks"] = ["playback", "google_login_preserved", "settings_preserved", "obtainium_private_install"]
    with tempfile.TemporaryDirectory(prefix="morphe-receipt-") as temp:
        target = Path(temp) / "device-verification.json"
        write_json(target, public_receipt)
        run(["gh", "release", "upload", args.tag, target, "-R", "TEMPLATEOWNER/TEMPLATEREPO"])
    print("Actual installed APK matched; supplied observed device evidence recorded. Cleanup is now eligible.")


if __name__ == "__main__":
    main()
