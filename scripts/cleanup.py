"""Clean only after recorded device success; keep two verified releases and baseline APKs."""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import tempfile

from common import ROOT, read_json, require, run, write_json

REPO = "TEMPLATEOWNER/TEMPLATEREPO"


def asset_json(tag, name):
    with tempfile.TemporaryDirectory(prefix="morphe-retention-") as temp:
        run(["gh", "release", "download", tag, "-R", REPO, "--pattern", name, "--dir", temp])
        return read_json(Path(temp) / name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    require(not args.receipt.resolve().is_relative_to(ROOT), "Local receipt must remain outside Git")
    receipt = read_json(args.receipt)
    require(re.fullmatch(r"build-[0-9a-f]{24}", receipt["tag"]), "Invalid owned build tag")
    repo = json.loads(run(["gh", "repo", "view", REPO, "--json", "isPrivate"]))
    require(repo["isPrivate"], "Expected private repository")
    verified = asset_json(receipt["tag"], "device-verification.json")
    require(all(verified[k] == receipt[k] for k in ("apk_sha256", "fingerprint", "certificate_sha256")),
            "Receipt does not match recorded device success")
    # Recheck the real device before deleting any recovery material.
    from probe_device import adb
    from common import apk_info
    config = read_json(ROOT / "config/device.json")
    with tempfile.TemporaryDirectory(prefix="morphe-cleanup-check-") as temp:
        paths = adb("shell", "pm", "path", "--user", "0", config["youtube_package"])
        base = [p.removeprefix("package:").strip() for p in paths.splitlines() if p.endswith("/base.apk")]
        require(len(base) == 1, "Installed base not found; keep recovery material")
        apk = Path(temp) / "installed.apk"
        adb("pull", base[0], apk)
        require(apk_info(apk)["sha256"] == receipt["apk_sha256"], "Device changed since verification; retain recovery files")
    releases = json.loads(run(["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/releases"]))
    releases = [release for page in releases for release in page]
    owned = [r for r in releases if re.fullmatch(r"build-[0-9a-f]{24}", r["tag_name"]) and not r["draft"]]
    checked = []
    for release in owned:
        if any(a["name"] == "device-verification.json" for a in release["assets"]):
            record = asset_json(release["tag_name"], "device-verification.json")
            require(record["tag"] == release["tag_name"], "Stored verification tag mismatch")
            checked.append((record["verified_at"], release["tag_name"]))
    checked.sort(reverse=True)
    keep = {receipt["tag"], *(tag for _, tag in checked[:2])}
    removed = []
    # Only prune old candidates after two known working releases exist.
    if len(checked) >= 2:
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        for release in owned:
            tag = release["tag_name"]
            if tag in keep or datetime.fromisoformat(release["created_at"].replace('Z', '+00:00')) > cutoff:
                continue
            manifest = asset_json(tag, "manifest.json")
            require(tag == "build-" + manifest["plan"]["fingerprint"][:24], "Refusing unrelated release deletion")
            require(manifest["output"]["certificate_sha256"] == receipt["certificate_sha256"], "Different signing lineage; retain release")
            run(["gh", "release", "delete", tag, "-R", REPO, "--yes", "--cleanup-tag"])
            removed.append("release:" + tag)
    # The signed current release remains a rollback artifact. Its original input
    # and duplicate Actions staging artifacts can go after the real-device gate.
    current = next(r for r in owned if r["tag_name"] == receipt["tag"])
    current_manifest = asset_json(receipt["tag"], "manifest.json")
    for asset in current["assets"]:
        if asset["name"] == "original.apk":
            require(asset.get("digest") == "sha256:" + current_manifest["base"]["sha256"],
                    "Original input asset hash is not confirmed; retain it")
            run(["gh", "api", "-X", "DELETE", f"repos/{REPO}/releases/assets/{asset['id']}"])
            removed.append("release-asset:" + receipt["tag"] + "/original.apk")
    run_id = receipt["build"].get("run_id")
    if run_id:
        require(re.fullmatch(r"\d+", str(run_id)), "Invalid build run ID")
        workflow_run = json.loads(run(["gh", "api", f"repos/{REPO}/actions/runs/{run_id}"]))
        require(workflow_run["head_sha"] == receipt["build"]["commit"] and
                workflow_run["path"] == ".github/workflows/updates.yml",
                "Refusing cleanup of an unrelated workflow run")
        artifacts = json.loads(run(["gh", "api", f"repos/{REPO}/actions/runs/{run_id}/artifacts"]))
        for artifact in artifacts["artifacts"]:
            if artifact["name"] in {"unsigned-candidate", "signed-candidate"}:
                run(["gh", "api", "-X", "DELETE", f"repos/{REPO}/actions/artifacts/{artifact['id']}"])
                removed.append("actions-artifact:" + str(artifact["id"]))
    staging = (Path.home() / ".local/share/morphe-updates/TEMPLATEOWNER/TEMPLATEREPO/staging").resolve()
    for value in receipt["owned_temp"]:
        path = Path(value).resolve()
        require(path.is_relative_to(staging) and path != staging, "Refusing cleanup outside task staging")
        if not path.exists():
            continue
        require(read_json(path / "morphe-owned.json")["fingerprint"] == receipt["fingerprint"], "Ownership marker mismatch")
        shutil.rmtree(path)
        removed.append(str(path))
    write_json(args.receipt.with_name("cleanup-" + args.receipt.name),
               {"verified_tag": receipt["tag"], "retained_tags": sorted(keep), "removed": removed,
                "baseline_and_signing_backups": "preserved"})
    print("Verified task-owned staging cleaned; current and previous verified APK releases preserved.")


if __name__ == "__main__":
    main()
