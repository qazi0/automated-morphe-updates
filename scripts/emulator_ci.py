"""Build an isolated emulator candidate without production keys or release publication."""

import argparse
import base64
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from common import ROOT, public_env, require, run, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    require(not work.is_relative_to(ROOT), "Emulator work must stay outside checkout")
    require(not work.exists() or not any(work.iterdir()), "Emulator work directory must be empty")
    work.mkdir(parents=True, exist_ok=True)
    production = (ROOT / "config/device.json").read_bytes()
    with tempfile.TemporaryDirectory(prefix="morphe-emulator-key-") as temp:
        import secrets
        password = secrets.token_urlsafe(32)
        key = Path(temp) / "emulator-only.p12"
        signing = dict(public_env(), SIGNING_STORE_PASSWORD=password, SIGNING_KEY_PASSWORD=password,
                       SIGNING_ALIAS="emulator-only")
        run(["keytool", "-genkeypair", "-storetype", "PKCS12", "-keystore", key,
             "-storepass:env", "SIGNING_STORE_PASSWORD", "-keypass:env", "SIGNING_KEY_PASSWORD",
             "-alias", "emulator-only", "-keyalg", "RSA", "-keysize", "2048", "-validity", "3650",
             "-dname", "CN=Morphe emulator CI only"], env=signing, secret=True)
        cert = subprocess.run(["keytool", "-exportcert", "-keystore", str(key), "-alias", "emulator-only",
                               "-storepass:env", "SIGNING_STORE_PASSWORD"], env=signing, capture_output=True)
        require(cert.returncode == 0, "Cannot inspect emulator-only key")
        config = work / "emulator-config.json"
        write_json(config, {"provisioned": True, "api": 36, "abi": "arm64-v8a",
                           "youtube_package": "app.morphe.android.youtube",
                           "youtube_certificate_sha256": hashlib.sha256(cert.stdout).hexdigest(),
                           "google_certificate_sha256": "5aad2bee6db95d17e05a08d7d1e64c10a1511879154483916b6ae6c7fd9cb0c6",
                           "installed_version_code": 1, "initial_device_flow_verified": False,
                           "automatic_publication": False})
        plan = work / "plan.json"
        discovery_env = dict(public_env())
        if os.environ.get("GH_TOKEN"):
            discovery_env["GH_TOKEN"] = os.environ["GH_TOKEN"]
        for script, arguments, environment in [
            ("discover.py", ["--device-config", config, "--out", plan, "--cache", work / "cache"], discovery_env),
            ("build.py", ["--device-config", config, "--plan", plan, "--work", work / "patch", "--out", work / "candidate"], public_env()),
        ]:
            print(run([sys.executable, ROOT / "scripts" / script, *arguments], env=environment), flush=True)
        signing["SIGNING_KEY_B64"] = base64.b64encode(key.read_bytes()).decode()
        print(run([sys.executable, ROOT / "scripts/sign.py", "--device-config", config,
                   "--input", work / "candidate", "--out", args.out.resolve()], env=signing), flush=True)
    require((ROOT / "config/device.json").read_bytes() == production, "Production identity was modified")
    (args.out / "EMULATOR_ONLY.txt").write_text(
        "Ephemeral emulator signing key. Never install over the installed app or publish to its feed.\n")
    print("Emulator candidate verified. No production signing secrets or release write access used.")


if __name__ == "__main__":
    main()
