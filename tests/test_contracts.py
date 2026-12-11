"""Contract checks for the boundaries that could replace or sign the wrong app."""

import copy
from pathlib import Path
import sys
import unittest
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import validate_base, patch_arguments
from common import SafeRedirect, check_device_config, read_json, signer_certificate
from discover import select_target


class Contracts(unittest.TestCase):
    def test_saved_patch_overrides_are_explicit_and_fail_on_drift(self):
        policy = {"policy": "official-defaults", "enabled": ["Alternative thumbnails"],
                  "disabled": [], "options": {}}
        self.assertEqual(patch_arguments(policy, ["Alternative thumbnails"]),
                         ["-e", "Alternative thumbnails"])
        with self.assertRaises(RuntimeError):
            patch_arguments(policy, [])
        with self.assertRaises(RuntimeError):
            patch_arguments(dict(policy, disabled=policy["enabled"]), ["Alternative thumbnails"])

    def test_google_rotation_uses_device_sdk_and_ignores_source_stamp(self):
        text = ("Signer (minSdkVersion=33, maxSdkVersion=2147483647) certificate SHA-256 digest: " + "a" * 64 + "\n"
                "Signer (minSdkVersion=24, maxSdkVersion=32) certificate SHA-256 digest: " + "b" * 64 + "\n"
                "Source Stamp Signer certificate SHA-256 digest: " + "c" * 64 + "\n")
        self.assertEqual(signer_certificate(text, 36), "a" * 64)
        self.assertEqual(signer_certificate(text, 32), "b" * 64)
        for api in (None, 23):
            with self.assertRaises(RuntimeError):
                signer_certificate(text, api)
        with self.assertRaises(RuntimeError):
            signer_certificate(text + text, 36)

    def setUp(self):
        self.device = {"provisioned": True, "api": 35, "abi": "arm64-v8a",
                       "youtube_package": "app.morphe.android.youtube",
                       "youtube_certificate_sha256": "a" * 64,
                       "google_certificate_sha256": "b" * 64, "installed_version_code": 1,
                       "automatic_publication": False, "initial_device_flow_verified": False}
        self.target = {"version": "21.35.448", "version_code": 1530000000, "min_sdk": 29,
                       "publisher_signatures": ["b" * 64]}
        self.base = {"package": "com.google.android.youtube", "version": "21.35.448",
                     "version_code": 1530000000, "min_sdk": 29, "abis": ["arm64-v8a"],
                     "certificate_sha256": "b" * 64}

    def test_wrong_base_identity_or_variant_is_rejected(self):
        plan = {"device": self.device, "target": self.target}
        validate_base(self.base, plan)
        for key, value in [("package", "app.revanced.android.youtube"), ("version", "22.01.01"),
                           ("version_code", 1530000001), ("min_sdk", 36),
                           ("abis", ["armeabi-v7a"]), ("certificate_sha256", "c" * 64)]:
            with self.subTest(key=key):
                changed = dict(self.base, **{key: value})
                with self.assertRaises(RuntimeError):
                    validate_base(changed, plan)

    def test_experimental_and_device_incompatible_targets_are_excluded(self):
        def target(version, minimum=29, experimental=False):
            return {"version": version, "min_sdk": minimum, "experimental": experimental,
                    "version_codes": None, "signatures": []}
        metadata = {"targets": [target("21.35.448"), target("22.01.01", experimental=True),
                                target("21.40.01", minimum=36), target("21.9.01")]}
        self.assertEqual(select_target(metadata, self.device)["version"], "21.35.448")
        metadata["targets"][0]["version_codes"] = {"ARMEABI_V7A": 123}
        with self.assertRaises(RuntimeError):
            select_target(metadata, self.device)

    def test_unprovisioned_identity_cannot_sign(self):
        check_device_config(self.device)
        with self.assertRaises(RuntimeError):
            check_device_config(dict(self.device, provisioned=False))

    def test_redirect_cannot_forward_token_cross_host_or_downgrade_tls(self):
        request = urllib.request.Request("https://api.github.com/repos/private/asset",
                                         headers={"Authorization": "Bearer private-token"})
        redirect = SafeRedirect().redirect_request(request, None, 302, "", {}, "https://release-assets.githubusercontent.com/file")
        self.assertIsNone(redirect.get_header("Authorization"))
        with self.assertRaises(RuntimeError):
            SafeRedirect().redirect_request(request, None, 302, "", {}, "http://example.org/file")


if __name__ == "__main__":
    unittest.main()
