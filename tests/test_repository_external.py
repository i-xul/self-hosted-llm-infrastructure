import unittest

from workbench.repository_external import (
    receive_external_repair,
    sha256,
)


class RepositoryExternalTests(unittest.TestCase):

    def setUp(self):
        self.package = b"Controlled escalation package"

        self.parent = (
            b"class Example:\n"
            b"    def test_target(self):\n"
            b"        self.assertEqual(1, 2)\n"
            b"\n"
            b"    def test_protected(self):\n"
            b"        self.assertTrue(True)\n"
        )

        self.response = (
            b"    def test_target(self):\n"
            b"        self.assertEqual(1, 1)\n"
        )

        self.manifest = {
            "repository": "example",
            "revision": "test-revision",
            "status": "awaiting_external_repair",
            "repair_scope": "single_method",
            "target_method": "test_target",
            "package_sha256": sha256(self.package),
            "candidate_sha256": sha256(self.parent),
        }

    def receive(self, **overrides):
        arguments = {
            "package": self.package,
            "manifest": self.manifest,
            "parent_source": self.parent,
            "response": self.response,
            "expected_package_sha256": sha256(self.package),
            "expected_parent_sha256": sha256(self.parent),
            "expected_response_sha256": sha256(self.response),
            "provider": "External test provider",
        }

        arguments.update(overrides)

        return receive_external_repair(**arguments)

    def test_valid_single_method_repair(self):
        result = self.receive()

        expected = self.parent.replace(
            b"assertEqual(1, 2)",
            b"assertEqual(1, 1)",
        )

        self.assertEqual(result["source"], expected)

        self.assertEqual(
            result["metadata"]["candidate_sha256"],
            sha256(expected),
        )

    def test_fenced_response_supported(self):
        fence = bytes([96]) * 3

        response = (
            fence + b"python\n"
            + self.response
            + fence + b"\n"
        )

        result = self.receive(
            response=response,
            expected_response_sha256=sha256(response),
        )

        self.assertEqual(
            result["source"],
            self.receive()["source"],
        )

    def test_package_integrity_failure(self):
        with self.assertRaises(ValueError):
            self.receive(package=b"Changed package")

    def test_parent_integrity_failure(self):
        with self.assertRaises(ValueError):
            self.receive(parent_source=b"Changed parent")

    def test_response_integrity_failure(self):
        with self.assertRaises(ValueError):
            self.receive(response=b"Changed response")

    def test_wrong_method_rejected(self):
        response = self.response.replace(
            b"test_target",
            b"test_protected",
        )

        with self.assertRaises(ValueError):
            self.receive(
                response=response,
                expected_response_sha256=sha256(response),
            )

    def test_multiple_methods_rejected(self):
        response = (
            self.response
            + b"\n    def test_other(self):\n"
            + b"        pass\n"
        )

        with self.assertRaises(ValueError):
            self.receive(
                response=response,
                expected_response_sha256=sha256(response),
            )

    def test_extra_top_level_code_rejected(self):
        response = (
            self.response
            + b"\n    print('unexpected')\n"
        )

        with self.assertRaises(ValueError):
            self.receive(
                response=response,
                expected_response_sha256=sha256(response),
            )

    def test_changed_signature_rejected(self):
        response = self.response.replace(
            b"(self)",
            b"(self, value)",
        )

        with self.assertRaises(ValueError):
            self.receive(
                response=response,
                expected_response_sha256=sha256(response),
            )

    def test_identical_repair_rejected(self):
        response = self.response.replace(
            b"assertEqual(1, 1)",
            b"assertEqual(1, 2)",
        )

        with self.assertRaises(ValueError):
            self.receive(
                response=response,
                expected_response_sha256=sha256(response),
            )

    def test_unsupported_scope_rejected(self):
        manifest = dict(self.manifest)
        manifest["repair_scope"] = "whole_repository"

        with self.assertRaises(ValueError):
            self.receive(manifest=manifest)

    def test_crlf_source_preserved(self):
        parent = self.parent.replace(b"\n", b"\r\n")

        manifest = dict(self.manifest)
        manifest["candidate_sha256"] = sha256(parent)

        result = self.receive(
            manifest=manifest,
            parent_source=parent,
            expected_parent_sha256=sha256(parent),
        )

        self.assertEqual(
            result["source"],
            parent.replace(
                b"assertEqual(1, 2)",
                b"assertEqual(1, 1)",
            ),
        )

    def test_review_gate_preserved(self):
        result = self.receive()["metadata"]

        self.assertEqual(result["status"], "review_required")
        self.assertTrue(result["manual_approval_required"])
        self.assertTrue(result["protected_source_unchanged"])
        self.assertFalse(result["candidate_executed"])
        self.assertFalse(result["automatic_merge_authorized"])
        self.assertEqual(result["automated_cloud_requests"], 0)


if __name__ == "__main__":
    unittest.main()
