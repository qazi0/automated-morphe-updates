"""Independently test permitted acquisition without asserting device compatibility."""

import argparse
from pathlib import Path

from acquire import acquire
from common import apk_info, read_json, require, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--api", type=int, default=36, help="Probe API only; not an Phone hardware assertion")
    args = parser.parse_args()
    plan = read_json(args.plan)
    args.out.mkdir(parents=True, exist_ok=True)
    base = args.out / "original.apk"
    source = acquire(plan["resolver_url"], base)
    info = apk_info(base, api_level=args.api)
    require(info["package"] == "com.google.android.youtube" and info["version"] == plan["target"]["version"],
            "Source returned an incorrect app/version")
    require(info["certificate_sha256"] in plan["target"]["publisher_signatures"], "Source publisher not accepted by patches")
    require("arm64-v8a" in info["abis"], "Input lacks ARM64 libraries")
    write_json(args.out / "source-probe.json", {"base": info, "source": source,
               "device_match_verified": False, "status": "original-source-only"})
    print("Original compatible ARM64 APK acquired and publisher verified. Phone hardware and installed flow remain unverified.")


if __name__ == "__main__":
    main()
