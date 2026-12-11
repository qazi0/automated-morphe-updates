"""Apply and verify persistent battery exemptions for the verified task apps only."""

import argparse
from pathlib import Path
import re
import tempfile
import time

from common import ROOT, OFFICIAL_CERT, apk_info, require, run, write_json
from probe_device import target_serial

PINS = {
    "app.revanced.android.gms": OFFICIAL_CERT,
    "dev.imranr.obtainium": "b353601f6a1d5fd6603ae2f50be80cf301367b86b6ab8b1f66243da96cd57362",
    "moe.shizuku.privileged.api": "268b5590e868fb08bae7e0ac413564cd1ff88f5ccff74af9dbd0dc918e30db30",
}


def configure(serial, packages):
    def adb(*args):
        return run(["adb", "-s", serial, *args])
    require(adb("get-state").strip() == "device", "Connect and authorize the target device")
    require(adb("shell", "am", "get-current-user").strip() == "0", "User 0 must be active")
    model = adb("shell", "getprop", "ro.product.model").strip()
    emulator = adb("shell", "getprop", "ro.kernel.qemu").strip() == "1"
    require((not serial.startswith("emulator-") and serial == target_serial() and model == "TEMPLATEMODEL" and not emulator) or
            (serial.startswith("emulator-") and emulator), "Unexpected device")
    api = int(adb("shell", "getprop", "ro.build.version.sdk").strip())
    results = {}
    # Each APK is independently verified before shell permissions are changed.
    for package in packages:
        require(package in PINS, "Only reviewed task packages can receive an exemption")
        paths = adb("shell", "pm", "path", "--user", "0", package)
        base = [p.removeprefix("package:").strip() for p in paths.splitlines() if p.endswith("/base.apk")]
        require(len(base) == 1, f"Install and review {package} before configuring it")
        with tempfile.TemporaryDirectory(prefix="morphe-background-check-") as temp:
            apk = Path(temp) / "base.apk"
            adb("pull", base[0], apk)
            info = apk_info(apk, complete=False, api_level=api)
        require(info["package"] == package and info["certificate_sha256"] == PINS[package],
                f"Installed {package} does not match its reviewed upstream certificate")
        adb("shell", "cmd", "deviceidle", "whitelist", "+" + package)
        for operation in ("RUN_IN_BACKGROUND", "RUN_ANY_IN_BACKGROUND"):
            adb("shell", "cmd", "appops", "set", "--user", "0", package, operation, "allow")
            value = adb("shell", "cmd", "appops", "get", "--user", "0", package, operation)
            require(re.search(rf"{operation}: allow(?:;|\s|$)", value),
                    f"Android did not retain {operation} for {package}")
        whitelist = adb("shell", "cmd", "deviceidle", "whitelist")
        require(any(line.split(',')[1:2] == [package] for line in whitelist.splitlines()),
                f"Android did not exempt {package} from battery optimization")
        results[package] = {"certificate_sha256": info["certificate_sha256"],
                            "battery_optimization_exempt": True, "background_appops": "allow"}
        if package == "dev.imranr.obtainium":
            adb("shell", "cmd", "appops", "set", "--user", "0", package, "REQUEST_INSTALL_PACKAGES", "allow")
            permission = adb("shell", "cmd", "appops", "get", "--user", "0", package, "REQUEST_INSTALL_PACKAGES")
            require(re.search(r"REQUEST_INSTALL_PACKAGES: allow(?:;|\s|$)", permission),
                    "Android did not allow Obtainium to request APK installation")
            results[package]["unknown_source_installation_allowed"] = True
    return {"serial": serial, "user": 0, "emulator": emulator, "packages": results}


def start_shizuku(serial):
    def adb(*args):
        return run(["adb", "-s", serial, *args])
    emulator = serial.startswith("emulator-") and adb("shell", "getprop", "ro.kernel.qemu").strip() == "1"
    require(emulator or adb("shell", "settings", "get", "global", "development_settings_enabled").strip() == "1",
            "Developer master flag is off. Enable developer options before starting Shizuku")
    paths = adb("shell", "pm", "path", "--user", "0", "moe.shizuku.privileged.api")
    bases = [p.removeprefix("package:").strip() for p in paths.splitlines() if p.endswith("/base.apk")]
    require(len(bases) == 1, "Expected verified Shizuku installation")
    require(re.fullmatch(r"/data/app/[A-Za-z0-9_~+=/.-]+/base\.apk", bases[0]), "Unexpected Shizuku APK path")
    executable = bases[0].removesuffix("base.apk") + "lib/arm64/libshizuku.so"
    result = adb("shell", executable)
    require("shizuku_starter exit with 0" in result, "Shizuku starter did not succeed")
    for _ in range(20):
        # pidof has a nonzero exit while the server is starting.
        import subprocess
        check = subprocess.run(["adb", "-s", serial, "shell", "pidof", "shizuku_server"],
                               capture_output=True, text=True, timeout=10)
        if check.returncode == 0 and check.stdout.strip():
            return {"running": True, "startup": "non-root adb", "restart_after_reboot_required": True}
        time.sleep(0.5)
    raise RuntimeError("Shizuku server was not observed running")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--emulator", help="Explicit emulator serial, never used as the phone target")
    parser.add_argument("--with-shizuku", action="store_true")
    parser.add_argument("--microg-only", action="store_true")
    parser.add_argument("--start-shizuku", action="store_true", help="Start verified Shizuku using non-root ADB")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT), "Device receipts must stay outside Git")
    require(not args.emulator or re.fullmatch(r"emulator-\d+", args.emulator), "Expected emulator serial")
    packages = ["app.revanced.android.gms"]
    if not args.microg_only:
        packages.append("dev.imranr.obtainium")
    if args.with_shizuku or args.start_shizuku:
        packages.append("moe.shizuku.privileged.api")
    serial = args.emulator or target_serial()
    receipt = configure(serial, packages)
    if args.start_shizuku:
        receipt["shizuku"] = start_shizuku(serial)
    write_json(args.out, receipt)
    print("Task app certificates, battery exemptions and background permissions verified on Android.")


if __name__ == "__main__":
    main()
