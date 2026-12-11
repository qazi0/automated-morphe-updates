"""Build unsigned in an isolated job with no signing or repository write credentials."""

import argparse
import os
from pathlib import Path
import shutil

from acquire import acquire
from common import (ROOT, apk_info, check_device_config, download, public_env,
                    read_json, require, run, sha256, write_json)
from discover import verify_cli


def patch_arguments(policy, available):
    require(set(policy) == {"policy", "enabled", "disabled", "options"}, "Unknown patch policy fields")
    require(policy["policy"] == "official-defaults" and policy["options"] == {},
            "Custom patch option values require a reviewed export adapter")
    for key in ("enabled", "disabled"):
        names = policy[key]
        require(isinstance(names, list) and all(isinstance(n, str) and n in available for n in names),
                f"Unknown or removed patch in {key}")
        require(len(names) == len(set(names)), "Duplicate patch override")
    require(not set(policy["enabled"]) & set(policy["disabled"]), "Conflicting patch overrides")
    return [value for key, flag in (("enabled", "-e"), ("disabled", "-d"))
            for name in policy[key] for value in (flag, name)]


def validate_base(info, plan):
    device, target = plan["device"], plan["target"]
    require(info["package"] == "com.google.android.youtube", "Original Google YouTube input required")
    require(info["version"] == target["version"], "Base version differs from patch recommendation")
    require(info["certificate_sha256"] == device["google_certificate_sha256"], "Google publisher certificate mismatch")
    require(not target["version_code"] or info["version_code"] == target["version_code"],
            "Base build code differs from patch metadata")
    require(info["min_sdk"] <= device["api"] and target["min_sdk"] <= device["api"],
            "Base or patches require a newer device API")
    require(device["abi"] in info["abis"], "Base APK lacks device native architecture")
    if target["publisher_signatures"]:
        # Patch metadata may carry SHA-1 instead; the installed Google SHA-256 pin is authoritative.
        hashes = [s for s in target["publisher_signatures"] if len(s) == 64]
        require(not hashes or info["certificate_sha256"] in hashes, "Patch publisher certificate mismatch")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--base", type=Path, help="Optional original APK supplied locally, all checks still apply")
    parser.add_argument("--device-config", type=Path, default=ROOT / "config/device.json")
    args = parser.parse_args()
    plan = read_json(args.plan)
    check_device_config(plan["device"])
    require(plan["device"] == read_json(args.device_config), "Device config differs from selected profile")
    require(plan["patch_config"] == read_json(ROOT / "config/patches.json"), "Patch config differs from checkout")
    require(not any(os.environ.get(k) for k in os.environ if k.startswith("SIGNING_")),
            "Signing material must not be present in the patching job")
    args.work = args.work.resolve()
    args.out = args.out.resolve()
    args.work.mkdir(parents=True, exist_ok=True)
    marker = args.work / "morphe-owned.json"
    if any(args.work.iterdir()):
        require(marker.is_file() and read_json(marker)["fingerprint"] == plan["fingerprint"],
                "Work directory must be empty or owned by this exact build")
    write_json(marker, {"fingerprint": plan["fingerprint"]})
    args.out.mkdir(parents=True, exist_ok=True)
    for name in ("cli", "patches"):
        entry = plan["inputs"][name]
        download(entry["url"], args.work / entry["asset"], entry["sha256"])
    jar = args.work / plan["inputs"]["cli"]["asset"]
    bundle = args.work / plan["inputs"]["patches"]["asset"]
    verify_cli(jar)
    base = args.work / "original.apk"
    if args.base:
        require(args.base.resolve() != base.resolve(), "Supply original APK outside the work directory")
        shutil.copyfile(args.base, base)
        source = "local-verified-original"
    else:
        source = acquire(plan["resolver_url"], base)
    original = apk_info(base, api_level=plan["device"]["api"])
    validate_base(original, plan)
    policy = plan["patch_config"]
    overrides = patch_arguments(policy, plan["available_patches"])
    unsigned = args.out / "unsigned.apk"
    report = args.out / "patch-result.json"
    log = run(["java", "-Xmx6g", "-jar", jar, "patch", "-p", bundle, *overrides,
               "--striplibs", plan["device"]["abi"], "--unsigned",
               "--save-original=OFF", "-t", args.work / "scratch", "-r", report,
               "-o", unsigned, base], env=public_env(), cwd=args.work)
    (args.work / "patch.log").write_text(log)
    result = apk_info(unsigned, signed=False)
    require(result["package"] == plan["device"]["youtube_package"], "Patched package changed")
    require(result["version"] == original["version"], "Patched version unexpectedly changed")
    require(result["version_code"] >= plan["device"]["installed_version_code"], "Version code downgrade rejected")
    require(result["abis"] == [plan["device"]["abi"]],
            "Patched output architecture mismatch")
    require(report.is_file(), "Patcher did not emit a result report")
    patch_result = read_json(report)
    require(patch_result["success"] is True and not patch_result.get("failedPatches"),
            "Patcher reported incomplete patch execution")
    expected = (set(plan["default_patches"]) | set(policy["enabled"])) - set(policy["disabled"])
    require(expected <= set(patch_result["appliedPatches"]), "Configured patches were skipped")
    shutil.copyfile(base, args.out / "original.apk")
    write_json(args.out / "manifest.json", {"schema": 1, "plan": plan, "base": original,
               "base_source": source, "unsigned": result, "status": "unsigned-candidate",
               "device_verified": False, "patch_result_sha256": sha256(report),
               "build": {"run_id": os.environ.get("GITHUB_RUN_ID"),
                         "commit": os.environ.get("GITHUB_SHA"), "sdk_build_tools": "36.0.0"}})
    print(f"Unsigned candidate verified: {result['package']} {result['version']}. Device test still required.")


if __name__ == "__main__":
    main()
