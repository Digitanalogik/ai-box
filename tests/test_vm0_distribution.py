"""Approval record against measured manifest. Synthetic records only."""
import unittest

from lab.vm0 import distribution
from lab.vm0.distribution import compare, invocation_allowed
from lab.vm0.fixtures import approval, manifest, sha


def member(m, path):
    return next(x for x in m["members"] if x["path"] == path)


class Distribution(unittest.TestCase):
    def rejects(self, a, m, reason):
        r = compare(a, m)
        self.assertFalse(r["ok"])
        self.assertIn(reason, r["reasons"])
        self.assertIsNone(r["binding"])
        self.assertNotIn("sha256", r)
        for purpose in distribution.PURPOSES + ("cleanup", "kill", "delete"):
            self.assertFalse(invocation_allowed(r, purpose), purpose)
        self.assertFalse(r["runtime_verified"] or r["pin_approved"])
        return r

    def test_exact_match_binds_every_member(self):
        r = compare(approval(), manifest())
        self.assertTrue(r["ok"], r["reasons"])
        self.assertEqual(len(r["binding"]), 64)
        self.assertEqual(r["sha256"]["sentry"], sha("gvisor-bin/gvisor_sentry"))
        self.assertEqual(r["trust_origins"], 1)
        self.assertFalse(r["runtime_verified"] or r["pin_approved"])
        self.assertTrue(invocation_allowed(r, "metadata"))
        for purpose in ("cleanup", "kill", "delete", "exec", ""):
            self.assertFalse(invocation_allowed(r, purpose))
        a2, m2 = approval(), manifest()
        for x in (a2, m2):
            member(x, "gvisor-bin/runsc-fd-parking")["sha256"] = sha("other build")
        r2 = compare(a2, m2)
        self.assertTrue(r2["ok"])
        self.assertNotEqual(r2["binding"], r["binding"])       # every member is in the binding

    def test_only_runsc_is_not_enough(self):
        a, m = approval(), manifest()
        for x in (a, m):
            x["members"] = [y for y in x["members"] if y["path"] == "runsc"]
        self.rejects(a, m, "distribution.role_missing")
        m = manifest()
        m["members"] = [y for y in m["members"] if y["path"] == "runsc"]
        r = self.rejects(approval(), m, "distribution.missing_member")
        self.assertNotIn("distribution.extra_member", r["reasons"])

    def test_missing_extra_and_duplicate_members(self):
        m = manifest()
        m["members"].pop()
        self.rejects(approval(), m, "distribution.missing_member")
        m = manifest()
        m["members"].append(dict(m["members"][0], path="gvisor-bin/runsc-netgofer"))
        self.rejects(approval(), m, "distribution.extra_member")
        m = manifest()
        m["members"].append(dict(m["members"][0]))
        self.rejects(approval(), m, "distribution.duplicate_member")
        a = approval()
        a["members"].append(dict(a["members"][1]))
        self.rejects(a, manifest(), "distribution.duplicate_member")

    def test_links_and_irregular_entries(self):
        for kind in ("symlink", "hardlink", "dir", "fifo", "socket", "char", "block"):
            m = manifest()
            member(m, "gvisor-bin/gvisor_sentry")["type"] = kind
            self.rejects(approval(), m, "distribution.irregular_member")
        m = manifest()
        member(m, "runsc")["nlink"] = 2
        self.rejects(approval(), m, "distribution.linked_member")
        a = approval()
        a["members"][0]["type"] = "symlink"
        self.rejects(a, manifest(), "distribution.irregular_member")

    def test_permissions_size_and_hash(self):
        cases = [("mode", "0750", "distribution.mode_mismatch"),
                 ("mode", "4755", "distribution.unsafe_mode"),
                 ("mode", "0775", "distribution.unsafe_mode"),
                 ("mode", "755", "distribution.missing_evidence"),
                 ("size", 1, "distribution.size_mismatch"),
                 ("size", 0, "distribution.missing_evidence"),
                 ("sha256", sha("other"), "distribution.hash_mismatch"),
                 ("sha256", "A" * 64, "distribution.missing_evidence")]
        for key, value, reason in cases:
            with self.subTest(key=key, value=value):
                m = manifest()
                member(m, "gvisor-bin/gvisor-sentry-prewarmer")[key] = value
                self.rejects(approval(), m, reason)

    def test_release_architecture_and_archive(self):
        for edit, reason in (
                (lambda a, m: m.update(release_ref="release-20261207.5"), "distribution.release_mismatch"),
                (lambda a, m: m.update(source_commit="0" * 40), "distribution.release_mismatch"),
                (lambda a, m: (a.update(arch="aarch64"), m.update(arch="aarch64")),
                 "distribution.unsupported_arch"),
                (lambda a, m: m.update(arch="aarch64"), "distribution.arch_mismatch"),
                (lambda a, m: m["archive"].update(sha512="0" * 128), "distribution.archive_mismatch"),
                (lambda a, m: m["archive"].update(name="gvisor.tar.bz2"), "distribution.archive_mismatch"),
                (lambda a, m: m.update(measured_by="guest"), "distribution.missing_evidence"),
                (lambda a, m: m.update(channel={"publisher": "gvisor", "channel": "random-cdn"}),
                 "distribution.unknown_channel")):
            a, m = approval(), manifest()
            edit(a, m)
            self.rejects(a, m, reason)

    def test_mirror_of_one_publisher_is_one_origin(self):
        r = compare(approval(), manifest())
        self.assertEqual(len(approval()["channels"]), 2)
        self.assertEqual(r["trust_origins"], 1)
        a = approval()
        a["channels"][1]["publisher"] = "github"           # mirror relabelled as a second origin
        a["publishers"] = ["gvisor", "github"]
        self.rejects(a, manifest(), "distribution.mirror_counted_twice")
        a = approval()
        a["publishers"] = ["gvisor", "gvisor"]
        self.rejects(a, manifest(), "distribution.mirror_counted_twice")
        m = manifest()
        m["channel"] = {"publisher": "gvisor", "channel": "github-release-mirror"}
        self.assertTrue(compare(approval(), m)["ok"])      # the mirror is allowed, not extra trust

    def test_paths_and_roles(self):
        for path in ("/runsc", "../runsc", "gvisor-bin/../runsc", "gvisor-bin//x", "./runsc",
                     "gvisor-bin/", "", "a" * 200, "gvisor bin/x", "gvisor-bin/.hidden/../x"):
            m = manifest()
            m["members"][3]["path"] = path
            self.rejects(approval(), m, "distribution.bad_path")
        a = approval()
        member(a, "gvisor-bin/gvisor_sentry")["role"] = "sidecar"
        self.rejects(a, manifest(), "distribution.role_missing")
        a = approval()
        member(a, "runsc")["role"] = ["runsc"]
        self.rejects(a, manifest(), "distribution.missing_evidence")
        a = approval()
        member(a, "gvisor-bin/runsc-fd-parking")["role"] = "prewarmer"
        self.rejects(a, manifest(), "distribution.role_missing")

    def test_malformed_records_fail_closed(self):
        for a, m in ((None, manifest()), (approval(), None), ({}, {}), ([], []),
                     (dict(approval(), extra=1), manifest()), (approval(), dict(manifest(), extra=1))):
            self.rejects(a, m, "distribution.missing_evidence")
        for key in ("members", "channels", "publishers", "archive"):
            for value in (None, [], "x", [None], {"a": 1}):
                a = approval()
                a[key] = value
                r = compare(a, manifest())
                self.assertFalse(r["ok"], (key, value))
                self.assertFalse(invocation_allowed(r, "version"))


if __name__ == "__main__":
    unittest.main()
