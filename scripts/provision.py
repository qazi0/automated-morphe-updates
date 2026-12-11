"""Verify the exported existing key locally before uploading encrypted Actions secrets."""

import argparse
import base64
import getpass
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

from common import ROOT, read_json, require, run, write_json
from probe_device import target_serial


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--youtube-package", required=True)
    parser.add_argument("--alias", default="Morphe")
    parser.add_argument("--upload-secrets", action="store_true")
    args = parser.parse_args()
    require(not args.key.resolve().is_relative_to(ROOT), "Signing key must live outside the repository")
    inventory = read_json(args.inventory)
    require(inventory["serial"] == target_serial() and inventory["user"] == 0, "Expected device personal profile inventory")
    packages = inventory["packages"]
    youtube = packages[args.youtube_package]
    require(args.youtube_package != "com.google.android.youtube", "Stock YouTube is not the patched package")
    google = packages["com.google.android.youtube"]
    require(google["certificate_sha256"] in {
        "3d7a1223019aa39d9ea0e3436ab7c0896bfb4fb679f4de5fe7c23f326c8f994a",
        "5aad2bee6db95d17e05a08d7d1e64c10a1511879154483916b6ae6c7fd9cb0c6"},
        "Installed stock YouTube signer is outside official patch publisher pins")
    env = dict(os.environ)
    if "SIGNING_STORE_PASSWORD" not in env:
        env["SIGNING_STORE_PASSWORD"] = getpass.getpass("Existing keystore store password (hidden): ")
    if "SIGNING_KEY_PASSWORD" not in env:
        env["SIGNING_KEY_PASSWORD"] = getpass.getpass("Existing key password (hidden): ")
    command = ["keytool", "-exportcert", "-keystore", str(args.key), "-alias", args.alias,
               "-storepass:env", "SIGNING_STORE_PASSWORD"]
    cert = subprocess.run(command, env=env, capture_output=True, timeout=30)
    require(cert.returncode == 0, "Cannot open the exported signing key with the supplied credentials")
    require(hashlib.sha256(cert.stdout).hexdigest() == youtube["certificate_sha256"],
            "STOP: exported key certificate does not match installed YouTube")
    listing = run(["keytool", "-list", "-keystore", args.key, "-alias", args.alias,
                   "-storepass:env", "SIGNING_STORE_PASSWORD"], env=env, secret=True)
    require("PrivateKeyEntry" in listing, "Export has no private key")
    backup = Path.home() / ".local/share/morphe-updates/TEMPLATEOWNER/TEMPLATEREPO/signing/existing-morphe.p12"
    backup.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if backup.exists():
        require(backup.read_bytes() == args.key.read_bytes(), "Refusing to overwrite a different signing backup")
    elif backup.resolve() != args.key.resolve():
        shutil.copyfile(args.key, backup)
    backup.chmod(0o600)
    if args.upload_secrets:
        import json
        identity = json.loads(run(["gh", "api", "user"]))
        require(identity["login"] == "TEMPLATEOWNER" and identity["type"] == "User", "Personal account authentication required")
        repo = json.loads(run(["gh", "repo", "view", "TEMPLATEOWNER/TEMPLATEREPO", "--json", "isPrivate"]))
        require(repo["isPrivate"], "Refusing secrets for a non-private repository")
        values = {"SIGNING_KEY_B64": base64.b64encode(backup.read_bytes()).decode(),
                  "SIGNING_ALIAS": args.alias, "SIGNING_STORE_PASSWORD": env["SIGNING_STORE_PASSWORD"],
                  "SIGNING_KEY_PASSWORD": env["SIGNING_KEY_PASSWORD"]}
        for name, value in values.items():
            result = subprocess.run(["gh", "secret", "set", name, "-R", "TEMPLATEOWNER/TEMPLATEREPO"],
                                    input=value, text=True, capture_output=True, timeout=60)
            require(result.returncode == 0, f"Could not upload encrypted secret {name}")
    hardware = inventory["hardware"]
    require(hardware["ro.product.cpu.abilist"].split(',')[0] == "arm64-v8a", "Expected verified arm64 device")
    write_json(ROOT / "config/device.json", {
        "provisioned": True, "api": int(hardware["ro.build.version.sdk"]), "abi": "arm64-v8a",
        "youtube_package": args.youtube_package,
        "youtube_certificate_sha256": youtube["certificate_sha256"],
        "google_certificate_sha256": google["certificate_sha256"],
        "installed_version_code": youtube["version_code"],
        "initial_device_flow_verified": False, "automatic_publication": False})
    print("Existing installed certificate matched. Local key backup preserved. Bootstrap publication remains prerelease-only.")


if __name__ == "__main__":
    main()
