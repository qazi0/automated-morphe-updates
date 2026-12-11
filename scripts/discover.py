"""Discover official stable inputs and patch-declared YouTube targets."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import urllib.parse
import urllib.error

from common import (ROOT, OFFICIAL_CERT, api, download, public_env, read_json,
                    release, require, run, write_json)


def select_target(metadata, device):
    targets = [t for t in metadata["targets"] if t["version"] and not t["experimental"]
               and (device["api"] is None or (t["min_sdk"] or 1) <= device["api"])]
    require(targets, "No stable mobile YouTube target available for this device")
    versions = {t["version"] for t in targets}
    require(all(re.fullmatch(r"\d+(?:\.\d+)+", v) for v in versions), "Unknown version format")
    version = max(versions, key=lambda v: tuple(map(int, v.split('.'))))
    targets = [t for t in targets if t["version"] == version]
    codes = {t["version_codes"]["ARM64_V8A"] for t in targets
             if t.get("version_codes") and "ARM64_V8A" in t["version_codes"]}
    constrained = [t for t in targets if t.get("version_codes")]
    require(not constrained or codes, "Patch target does not support arm64-v8a")
    require(len(codes) <= 1, "Conflicting build-code requirements")
    signatures = sorted({s.lower().replace(':', '') for t in targets for s in t["signatures"] or []})
    return {"version": version, "version_code": next(iter(codes), None),
            "min_sdk": max(t["min_sdk"] or 1 for t in targets),
            "publisher_signatures": signatures, "abi": "arm64-v8a",
            "device_match_verified": device["provisioned"]}


def verify_cli(jar):
    env = public_env()
    verification = run(["jarsigner", "-verify", jar], env=env)
    require("jar verified." in verification and "unsigned entries" not in verification,
            "Official CLI JAR signature verification failed")
    certificate = run(["keytool", "-printcert", "-jarfile", jar], env=env)
    fingerprints = re.findall(r"SHA256: ([A-F0-9:]+)", certificate)
    require(len(fingerprints) == 1 and fingerprints[0].replace(':', '').lower() == OFFICIAL_CERT,
            "CLI signer changed; review official rotation before use")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--device-config", type=Path, default=ROOT / "config/device.json")
    args = parser.parse_args()
    device = read_json(args.device_config)
    inputs = {
        "cli": release("MorpheApp/morphe-desktop", r"morphe-desktop-[0-9.]+-all\.jar"),
        "patches": release("MorpheApp/morphe-patches", r"patches-[0-9.]+\.mpp"),
        "manager": release("MorpheApp/morphe-manager", r"morphe-manager-[0-9.]+\.apk"),
        "microg": release("MorpheApp/MicroG-RE", r"microg-[0-9.]+-icon-arm64-v8a\.apk"),
    }
    args.cache.mkdir(parents=True, exist_ok=True)
    for name in ("cli", "patches"):
        entry = inputs[name]
        download(entry["url"], args.cache / entry["asset"], entry["sha256"])
    jar = args.cache / inputs["cli"]["asset"]
    bundle = args.cache / inputs["patches"]["asset"]
    verify_cli(jar)
    metadata_path = args.cache / "targets.json"
    run(["java", "--class-path", jar, ROOT / "scripts/Metadata.java", bundle, metadata_path],
        env=public_env())
    metadata = read_json(metadata_path)
    target = select_target(metadata, device)
    query = f"com.google.android.youtube~{target['version']}~arm64-v8a"
    if target["version_code"]:
        query += "~" + str(target["version_code"])
    resolver = "https://api.morphe.software/v2/web-search/" + urllib.parse.quote(query, safe="~.")
    relevant = {k: inputs[k] for k in ("cli", "patches")}
    relevant.update(target=target, device=device, patch_config=read_json(ROOT / "config/patches.json"))
    # A script or workflow change is also a relevant build input.
    code = hashlib.sha256()
    for path in sorted([*(ROOT / "scripts").glob("*"), *(ROOT / ".github/workflows").glob("*.yml")]):
        if path.is_file():
            code.update(path.name.encode() + path.read_bytes())
    relevant["implementation_sha256"] = code.hexdigest()
    fingerprint = hashlib.sha256(json.dumps(relevant, sort_keys=True).encode()).hexdigest()
    plan = {"schema": 1, "inputs": inputs, "target": target, "resolver_url": resolver,
            "fingerprint": fingerprint, "device": device, "patch_config": relevant["patch_config"],
            "implementation_sha256": relevant["implementation_sha256"],
            "default_patches": metadata["default_patches"],
            "available_patches": metadata["available_patches"]}
    write_json(args.out, plan)
    changed = True
    try:
        latest = api("repos/TEMPLATEOWNER/TEMPLATEREPO/releases/tags/build-" + fingerprint[:24])
        changed = latest.get("draft", True) or not any(
            a["name"] == "youtube-morphe-arm64-v8a.apk" for a in latest.get("assets", []))
    except Exception as exc:
        if not isinstance(exc, urllib.error.HTTPError) or exc.code != 404:
            raise
    ready = device["provisioned"] and changed
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a") as stream:
            stream.write(f"build={'true' if ready else 'false'}\n")
    summary = (f"Official CLI {inputs['cli']['tag']}; patches {inputs['patches']['tag']}.\n"
               f"Recommended mobile YouTube: {target['version']}.\n"
               f"Device provisioned: {device['provisioned']}. Changed: {changed}.\n"
               f"Manager {inputs['manager']['tag']}; MicroG-RE {inputs['microg']['tag']}.\n"
               "Discovery is not installed-device or playback verification.\n")
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as stream:
            stream.write(summary)


if __name__ == "__main__":
    main()
