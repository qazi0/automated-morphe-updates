"""Shared verification and bounded HTTPS operations. No third-party dependencies."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_CERT = "0b6c9515afb195fac59601696ba0a7907a0b217ccf720b43148427ccf64343e7"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args, *, secret=False, env=None, cwd=None):
    result = subprocess.run([str(x) for x in args], text=True, capture_output=True,
                            env=env, cwd=cwd, timeout=2400)
    if result.returncode:
        if secret:
            raise RuntimeError("Signing command failed; private diagnostics withheld")
        raise RuntimeError(f"Command failed ({Path(str(args[0])).name}):\n"
                           + result.stdout[-3000:] + result.stderr[-3000:])
    return result.stdout + result.stderr


def public_env():
    return {k: v for k, v in os.environ.items()
            if k not in {"GH_TOKEN", "GITHUB_TOKEN"} and not k.startswith("SIGNING_")}


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(urllib.parse.urlparse(newurl).scheme == "https", "HTTPS redirect required")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and urllib.parse.urlparse(req.full_url).netloc != urllib.parse.urlparse(newurl).netloc:
            redirected.remove_header("Authorization")
        return redirected


def request(url, *, api=False, accept=None):
    parsed = urllib.parse.urlparse(url)
    require(parsed.scheme == "https" and not parsed.username, "Only credential-free HTTPS URLs allowed")
    headers = {"User-Agent": "personal-morphe-updates/1", "Accept": accept or "application/json"}
    if api:
        require(parsed.netloc == "api.github.com", "Token only allowed on GitHub API")
        token = os.environ.get("GH_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
    return urllib.request.build_opener(SafeRedirect()).open(
        urllib.request.Request(url, headers=headers), timeout=60)


def api(path):
    with request("https://api.github.com/" + path, api=True) as response:
        return json.load(response)


def download(url, path, expected=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and expected and sha256(path) == expected:
        return
    staging = path.with_suffix(path.suffix + ".partial")
    try:
        with request(url, accept="application/octet-stream") as response, staging.open("wb") as out:
            total = 0
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                require(total <= 600 * 1024 * 1024, "Download exceeds 600 MiB limit")
                out.write(chunk)
        if expected:
            require(sha256(staging) == expected, "Downloaded input SHA-256 mismatch")
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def release(repo, pattern):
    data = api(f"repos/{repo}/releases/latest")
    require(not data["draft"] and not data["prerelease"], "Stable release required")
    assets = [a for a in data["assets"] if re.fullmatch(pattern, a["name"])]
    require(len(assets) == 1, f"Expected exactly one release input for {repo}")
    asset = assets[0]
    digest = asset.get("digest") or ""
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", digest), f"Missing SHA-256 digest for {repo}")
    require(asset["browser_download_url"].startswith(f"https://github.com/{repo}/releases/download/"),
            "Release asset outside official repository")
    return {"repo": repo, "tag": data["tag_name"], "asset": asset["name"],
            "url": asset["browser_download_url"], "sha256": digest[7:], "id": asset["id"]}


def sdk_tool(name):
    root = Path(os.environ.get("ANDROID_HOME", str(Path.home() / "Library/Android/sdk")))
    path = root / "build-tools" / "36.0.0" / name
    require(path.is_file(), f"Install Android SDK build-tools 36.0.0: missing {name}")
    return path


def apk_info(path, *, signed=True, complete=True, api_level=None):
    text = run([sdk_tool("aapt2"), "dump", "badging", path])
    package = re.search(r"package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", text)
    minimum = re.search(r"sdkVersion:'(\d+)'", text, re.I)
    require(package and minimum, "APK missing package/version/minimum SDK metadata")
    with zipfile.ZipFile(path) as archive:
        require("AndroidManifest.xml" in archive.namelist() and "classes.dex" in archive.namelist(),
                "Expected complete APK with manifest and primary DEX")
        abis = sorted({name.split('/')[1] for name in archive.namelist()
                       if name.startswith("lib/") and name.endswith(".so")})
    info = {"package": package[1], "version_code": int(package[2]), "version": package[3],
            "min_sdk": int(minimum[1]), "abis": abis, "sha256": sha256(path),
            "has_launcher": "launchable-activity:" in text}
    manifest = run([sdk_tool("aapt2"), "dump", "xmltree", path, "--file", "AndroidManifest.xml"])
    if complete:
        require("isSplitRequired" not in manifest and "split=" not in text.splitlines()[0],
                "Split-only APK is not a complete installable input")
    if signed:
        verified = run([sdk_tool("apksigner"), "verify", "--print-certs", path])
        info["certificate_sha256"] = signer_certificate(verified, api_level)
    return info


def signer_certificate(verified, api_level=None):
    ordinary = re.findall(r"^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]{64})$", verified, re.M)
    ranged = re.findall(r"^Signer \(minSdkVersion=(\d+), maxSdkVersion=(\d+)\) certificate SHA-256 digest: ([0-9a-f]{64})$", verified, re.M)
    require(not (ordinary and ranged), "Ambiguous APK signer output")
    if ordinary:
        require(len(ordinary) == 1, "Exactly one APK signer required")
        return ordinary[0]
    require(ranged and type(api_level) is int, "SDK-targeted APK signature requires verified device API")
    matches = [cert for low, high, cert in ranged if int(low) <= api_level <= int(high)]
    require(len(matches) == 1, "Exactly one APK signer must cover the device API")
    return matches[0]


def check_device_config(config):
    require(set(config) == {"provisioned", "api", "abi", "youtube_package", "youtube_certificate_sha256",
                           "google_certificate_sha256", "installed_version_code", "initial_device_flow_verified",
                           "automatic_publication"}, "Unknown or missing device configuration fields")
    require(config["provisioned"] is True, "Device signing and hardware provisioning is incomplete")
    require(isinstance(config["api"], int) and config["api"] >= 26, "Verified device API required")
    require(config["abi"] == "arm64-v8a", "This pipeline requires verified arm64-v8a hardware")
    for key in ("youtube_certificate_sha256", "google_certificate_sha256"):
        require(re.fullmatch(r"[0-9a-f]{64}", config[key] or ""), f"Verified {key} required")
    require(re.fullmatch(r"[a-zA-Z][\w]*(?:\.[\w]+)+", config["youtube_package"] or ""),
            "Verified installed YouTube package required")
    require(type(config["installed_version_code"]) is int and config["installed_version_code"] > 0,
            "Verified installed version code required")
    require(type(config["automatic_publication"]) is bool and type(config["initial_device_flow_verified"]) is bool,
            "Publication switches must be booleans")
    require(not config["automatic_publication"] or config["initial_device_flow_verified"],
            "Automatic stable publication requires verified bootstrap device flow")
