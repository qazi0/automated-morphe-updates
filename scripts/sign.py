"""Sign with the exported installed identity in a job that does not run Morphe."""

import argparse
import base64
import os
from pathlib import Path
import shutil
import tempfile

from common import (ROOT, apk_info, check_device_config, read_json, require, run,
                    sdk_tool, sha256, write_json)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--device-config", type=Path, default=ROOT / "config/device.json")
    args = parser.parse_args()
    config = read_json(args.device_config)
    check_device_config(config)
    manifest = read_json(args.input / "manifest.json")
    require(manifest["plan"]["device"] == config, "Artifact device identity differs from checkout")
    unsigned = args.input / "unsigned.apk"
    require(sha256(unsigned) == manifest["unsigned"]["sha256"], "Unsigned artifact hash mismatch")
    require(manifest["unsigned"]["package"] == config["youtube_package"], "Artifact package mismatch")
    require(sha256(args.input / "patch-result.json") == manifest["patch_result_sha256"], "Patch report hash mismatch")
    for name in ("SIGNING_KEY_B64", "SIGNING_STORE_PASSWORD", "SIGNING_KEY_PASSWORD", "SIGNING_ALIAS"):
        require(name in os.environ and (bool(os.environ[name]) or name == "SIGNING_STORE_PASSWORD"),
                f"Missing required repository secret: {name}")
    args.out.mkdir(parents=True, exist_ok=True)
    final = args.out / "youtube-morphe-arm64-v8a.apk"
    with tempfile.TemporaryDirectory(prefix="morphe-sign-") as temp:
        temp = Path(temp)
        key = temp / "existing-key.p12"
        key.write_bytes(base64.b64decode(os.environ["SIGNING_KEY_B64"], validate=True))
        key.chmod(0o600)
        aligned = temp / "aligned.apk"
        run([sdk_tool("zipalign"), "-P", "16", "-f", "4", unsigned, aligned])
        run([sdk_tool("apksigner"), "sign", "--ks", key,
             "--ks-key-alias", os.environ["SIGNING_ALIAS"],
             "--ks-pass", "env:SIGNING_STORE_PASSWORD", "--key-pass", "env:SIGNING_KEY_PASSWORD",
             "--out", final, aligned], secret=True)
    info = apk_info(final)
    require(info["certificate_sha256"] == config["youtube_certificate_sha256"],
            "STOP: output signer differs from installed YouTube identity")
    require(info["package"] == config["youtube_package"], "Signed output package mismatch")
    require(info["version_code"] >= config["installed_version_code"], "Signed version downgrade rejected")
    require(info["min_sdk"] <= config["api"] and info["abis"] == [config["abi"]], "Signed output incompatible")
    run([sdk_tool("zipalign"), "-c", "-P", "16", "4", final])
    manifest.update(output=info, status="signed-candidate", device_verified=False)
    write_json(args.out / "manifest.json", manifest)
    (args.out / "SHA256SUMS").write_text(info["sha256"] + "  " + final.name + "\n")
    shutil.copyfile(args.input / "patch-result.json", args.out / "patch-result.json")
    require(sha256(args.input / "original.apk") == manifest["base"]["sha256"], "Original rollback input hash mismatch")
    shutil.copyfile(args.input / "original.apk", args.out / "original.apk")
    print("Signing continuity, package, architecture and APK hash verified. Playback is unverified.")


if __name__ == "__main__":
    main()
