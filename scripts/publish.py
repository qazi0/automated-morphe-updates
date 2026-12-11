"""Publish private candidates; stable publication requires installed-device bootstrap."""

import argparse
import os
from pathlib import Path
import subprocess

from common import ROOT, apk_info, check_device_config, read_json, require, run

REPO = "TEMPLATEOWNER/TEMPLATEREPO"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    args = parser.parse_args()
    repo = read_json_from_gh(["repo", "view", REPO, "--json", "isPrivate,nameWithOwner"])
    require(repo == {"isPrivate": True, "nameWithOwner": REPO}, "Refusing publication outside private repository")
    config = read_json(ROOT / "config/device.json")
    check_device_config(config)
    manifest = read_json(args.input / "manifest.json")
    require(manifest["plan"]["device"] == config, "Release identity differs from checkout")
    apk = args.input / "youtube-morphe-arm64-v8a.apk"
    info = apk_info(apk)
    require(info == manifest["output"], "Release APK differs from verified signed manifest")
    require(info["certificate_sha256"] == config["youtube_certificate_sha256"], "Release certificate mismatch")
    from common import sha256
    require(sha256(args.input / "original.apk") == manifest["base"]["sha256"], "Original APK provenance mismatch")
    tag = "build-" + manifest["plan"]["fingerprint"][:24]
    # Keep untested bootstrap builds out of the stable Obtainium feed.
    stable = config["initial_device_flow_verified"] and config["automatic_publication"]
    title = f"YouTube {info['version']} Morphe {manifest['plan']['inputs']['patches']['tag']} {tag}"
    body = ("Personal patched YouTube build.\n\n"
            f"Input fingerprint: {manifest['plan']['fingerprint']}\n"
            f"APK SHA-256: {info['sha256']}\n"
            f"Certificate SHA-256: {info['certificate_sha256']}\n\n"
            "APK signature, package, ABI and minimum SDK checked. This release has not yet "
            "been verified for playback on the device. Retain the last verified working release.\n")
    notes = args.input / "release-notes.md"
    notes.write_text(body)
    exists = subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode == 0
    if exists:
        require(False, "Release tag already exists; do not overwrite immutable build artifacts")
    command = ["gh", "release", "create", tag, "-R", REPO, "--draft", "--title", title,
               "--notes-file", notes, "--target", os.environ["GITHUB_SHA"]]
    command.extend(args.input / name for name in
                   ("youtube-morphe-arm64-v8a.apk", "original.apk", "manifest.json", "SHA256SUMS", "patch-result.json"))
    run(command)
    # Verify private asset API bytes and redirect before making it available to the updater.
    import tempfile
    from common import sha256
    with tempfile.TemporaryDirectory(prefix="morphe-release-check-") as temp:
        run(["gh", "release", "download", tag, "-R", REPO, "--pattern", apk.name, "--dir", temp])
        require(sha256(Path(temp) / apk.name) == info["sha256"], "Private release download verification failed")
    run(["gh", "release", "edit", tag, "-R", REPO, "--draft=false",
         f"--prerelease={'false' if stable else 'true'}", f"--latest={'true' if stable else 'false'}"])
    print(f"Private {'stable' if stable else 'prerelease candidate'} published: {tag}")


def read_json_from_gh(args):
    import json
    return json.loads(run(["gh", *args]))


if __name__ == "__main__":
    main()
