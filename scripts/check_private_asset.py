"""Test a repo-only read token without echoing or persisting it."""

import argparse
import getpass
import hashlib
import json
import os

from common import api, request, require


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    token = getpass.getpass("Obtainium repo-only read token (hidden, not stored): ")
    require(bool(token), "Read token required")
    os.environ["GH_TOKEN"] = token
    repo = api("repos/TEMPLATEOWNER/TEMPLATEREPO")
    require(repo["private"] and repo["full_name"] == "TEMPLATEOWNER/TEMPLATEREPO", "Expected private personal repository")
    release = api("repos/TEMPLATEOWNER/TEMPLATEREPO/releases/tags/" + args.tag)
    assets = release["assets"]
    selected = [x for x in assets if x["name"] == "youtube-morphe-arm64-v8a.apk"]
    manifests = [x for x in assets if x["name"] == "manifest.json"]
    require(len(selected) == len(manifests) == 1, "Expected exactly one APK and manifest")
    with request(manifests[0]["url"], api=True, accept="application/octet-stream") as response:
        manifest = json.load(response)
    digest = hashlib.sha256()
    with request(selected[0]["url"], api=True, accept="application/octet-stream") as response:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
    require(digest.hexdigest() == manifest["output"]["sha256"], "Private release redirect/download hash mismatch")
    os.environ.pop("GH_TOKEN", None)
    print("Private release API and redirected APK bytes verified with the supplied read token.")


if __name__ == "__main__":
    main()
