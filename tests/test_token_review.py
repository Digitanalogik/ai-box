import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from gateway import token_review as tr


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.active = Mock(return_value=True)
        self.args = dict(audience="gateway", sandbox_id="run", attempt=2, pod_uid="pod",
                         service_account="system:serviceaccount:jobs:runner", is_active=self.active)
        self.user = {"username": self.args["service_account"], "extra": {tr.POD_UID: ["pod"]}}
        self.status = {"authenticated": True, "audiences": ["gateway"], "user": self.user}
        self.result = {"apiVersion": tr.VERSION, "kind": "TokenReview", "status": self.status}

    def verify(self):
        return tr.verify_token("test.payload.signature", **self.args)

    @patch.object(tr, "_review")
    def test_fresh_binding(self, review):
        review.return_value = self.result
        self.assertTrue(self.verify())
        review.assert_called_once_with({"token": "test.payload.signature", "audiences": ["gateway"]})
        self.active.assert_called_once_with("run", 2, "pod")
        for value in (False, None, 1):
            self.active.return_value = value
            self.assertFalse(self.verify())
        self.active.side_effect = TimeoutError
        self.assertFalse(self.verify())
        self.assertEqual(review.call_count, 5)

    @patch.object(tr, "_review")
    def test_deny(self, review):
        review.return_value = self.result
        for changes in ({"authenticated": 1}, {"authenticated": False}, {"error": "failed"},
                        {"audiences": []}, {"audiences": ["other"]}, {"audiences": "gateway"},
                        {"user": {}}, {"user": dict(self.user, username="other")}):
            with patch.dict(self.status, changes):
                self.assertFalse(self.verify())
        for uid in ([], ["other"], "pod", ["pod", "other"]):
            with patch.dict(self.user["extra"], {tr.POD_UID: uid}):
                self.assertFalse(self.verify())
        with patch.dict(self.args, attempt=True):
            self.assertFalse(self.verify())
        review.side_effect = TimeoutError
        self.assertFalse(self.verify())
        self.active.assert_not_called()

    @patch.object(tr.ssl, "create_default_context")
    @patch.object(tr, "read_token", return_value="reviewer.test.jwt")
    @patch.object(tr.http.client, "HTTPSConnection")
    def test_transport(self, https, read, context):
        conn = https.return_value
        response = conn.getresponse.return_value.__enter__.return_value
        response.status, response.length = 201, 0
        response.read.return_value = json.dumps(self.result).encode()
        self.assertTrue(self.verify())
        method, path, body, headers = conn.request.call_args.args
        self.assertEqual((method, path), ("POST", "/apis/authentication.k8s.io/v1/tokenreviews"))
        self.assertEqual(headers["Authorization"], "Bearer reviewer.test.jwt")
        self.assertEqual(json.loads(body)["spec"]["audiences"], ["gateway"])
        response.read.return_value = b'{"status":{},' + response.read.return_value[1:]
        self.assertFalse(self.verify())
        for constant in (b"NaN", b"Infinity", b"-Infinity"):
            response.read.return_value = b'{"x":' + constant + b',' + json.dumps(self.result).encode()[1:]
            self.assertFalse(self.verify())
        conn.close.reset_mock()
        response.status = 302
        self.assertFalse(self.verify())
        conn.close.assert_called_once()

    def test_regular_projected_file_only(self):
        with tempfile.TemporaryDirectory() as directory:
            token = Path(directory) / "token"
            os.mkfifo(token)
            with self.assertRaises(ValueError):
                tr.read_token(token)
            token.unlink()
            for version in ("first", "next"):
                target = Path(directory) / version
                target.write_text(version + ".test.jwt")
                link = Path(directory) / "new"
                link.symlink_to(target)
                link.replace(token)
                self.assertEqual(tr.read_token(token), version + ".test.jwt")
