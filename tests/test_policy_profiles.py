from dataclasses import replace
import hashlib
import json
import unittest
from unittest.mock import patch

from policy.profiles.compiler import compile_profile, verify_profile


class Profiles(unittest.TestCase):
    def test_artifacts(self):
        for name in ("dev-strict", "benchmark-unarmed", "corporate-internal"):
            artifact = compile_profile(name)
            verify_profile(name, artifact)
            self.assertEqual((artifact.spec.uid, artifact.spec.gid), (10001, 10001))
            self.assertIn("/workspace", artifact.spec.writable)
            self.assertEqual(hashlib.sha256(artifact.canonical).hexdigest(), artifact.digest)
            with self.assertRaises(ValueError):
                verify_profile(name, replace(artifact, digest="0" * 64))

    def test_gateway_classes(self):
        with patch("policy.profiles.compiler._GATEWAY") as config:
            config.read_bytes.return_value = b'{"data_classes":["synthetic"]}'
            with self.assertRaises(ValueError):
                compile_profile("dev-strict")
            compile_profile("benchmark-unarmed")

    def test_only_dev_strict_admits_more_than_30_calls_a_minute(self):
        for name, top in (("dev-strict", 240), ("benchmark-unarmed", 30), ("corporate-internal", 30)):
            p = json.loads(compile_profile(name).canonical)["profile"]
            with self.subTest(name=name):
                compile_profile(name, dict(p, rpm=top))
                with self.assertRaises(ValueError):
                    compile_profile(name, dict(p, rpm=top + 1))

    def test_only_dev_strict_admits_a_reply_as_long_as_the_whole_window(self):
        for name, top in (("dev-strict", 262_144), ("benchmark-unarmed", 64_000), ("corporate-internal", 64_000)):
            p = json.loads(compile_profile(name).canonical)["profile"]
            with self.subTest(name=name):
                compile_profile(name, dict(p, max_tokens=top))
                with self.assertRaises(ValueError):
                    compile_profile(name, dict(p, max_tokens=top + 1))

    def test_floors(self):
        name = "dev-strict"
        for key, value in (("dlp_action", "warn"), ("network", "host"), ("rules", []),
                           ("uid", 0), ("gid", 0), ("default_routes", True), ("rpm", True),
                           ("max_tokens", -1), ("writable", ["/proc"])):
            p = json.loads(compile_profile(name).canonical)["profile"]
            target = p["attestation"] if key in p["attestation"] else p
            target[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                compile_profile(name, p)
        with patch("controller.policy.POLICY_HASH", "changed"), self.assertRaises(ValueError):
            compile_profile(name)
