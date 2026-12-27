import copy
import json
import unittest

from unittest.mock import patch

import policy
import health_report


def make_policy(*names):
    return json.dumps({"services": list(names)})


def observation(name, status, timestamp):
    return {
        "name": name,
        "status": status,
        "timestamp": timestamp,
    }


class AcceptanceTests(unittest.TestCase):

    def test_policy_normalization(self):
        value = make_policy(" nginx ", "api", "API")
        self.assertEqual(
            policy.parse_policy(value),
            ["API", "api", "nginx"],
        )

    def test_policy_empty(self):
        self.assertEqual(policy.parse_policy(make_policy()), [])

    def test_policy_invalid_input(self):
        for value in (None, 42, b"{}", "not JSON", "[]", "null"):
            with self.assertRaises(ValueError):
                policy.parse_policy(value)

    def test_policy_invalid_fields(self):
        for value in (
            "{}",
            '{"services": [], "extra": 1}',
            '{"services": "nginx"}',
            '{"services": [null]}',
            '{"services": [" "]}',
        ):
            with self.assertRaises(ValueError):
                policy.parse_policy(value)

    def test_policy_duplicate_names(self):
        with self.assertRaises(ValueError):
            policy.parse_policy(make_policy("api", " api "))

    def test_empty_report(self):
        self.assertEqual(
            health_report.build_health_report(make_policy(), []),
            {
                "services": [],
                "counts": {"up": 0, "down": 0, "unknown": 0},
            },
        )

    def test_report_sorted_and_unknown(self):
        result = health_report.build_health_report(
            make_policy("nginx", "api", "database"),
            [
                observation("nginx", "up", 10),
                observation("api", "down", 20),
            ],
        )

        self.assertEqual(
            result,
            {
                "services": [
                    observation("api", "down", 20),
                    observation("database", "unknown", None),
                    observation("nginx", "up", 10),
                ],
                "counts": {"up": 1, "down": 1, "unknown": 1},
            },
        )

    def test_latest_timestamp_wins(self):
        result = health_report.build_health_report(
            make_policy("api"),
            [
                observation("api", "up", 20),
                observation("api", "down", 10),
            ],
        )

        self.assertEqual(
            result["services"],
            [observation("api", "up", 20)],
        )

    def test_equal_timestamp_last_wins(self):
        result = health_report.build_health_report(
            make_policy("api"),
            [
                observation("api", "up", 10),
                observation("api", "down", 10),
            ],
        )

        self.assertEqual(
            result["services"],
            [observation("api", "down", 10)],
        )

    def test_invalid_observations(self):
        result = health_report.build_health_report(
            make_policy("api"),
            [
                None,
                {},
                observation("foreign", "up", 100),
                observation(" api ", "up", 10),
                observation("api", "down", -1),
                observation("api", "down", True),
                observation("api", "down", 20.0),
                observation("api", "invalid", 30),
                {"name": "api", "status": "down"},
            ],
        )

        self.assertEqual(
            result["services"],
            [observation("api", "up", 10)],
        )
        self.assertEqual(
            result["counts"],
            {"up": 1, "down": 0, "unknown": 0},
        )

    def test_invalid_collection_and_no_mutation(self):
        for value in (None, {}, "invalid", 42, ()):
            with self.assertRaises(ValueError):
                health_report.build_health_report(
                    make_policy("api"),
                    value,
                )

        observations = [
            observation(" api ", "up", 20),
            {"name": "api"},
        ]
        original = copy.deepcopy(observations)

        health_report.build_health_report(
            make_policy("api"),
            observations,
        )

        self.assertEqual(observations, original)

    def test_cross_module_contract(self):
        with patch.object(
            policy,
            "parse_policy",
            return_value=["injected"],
        ) as parser:
            result = health_report.build_health_report(
                "test-policy",
                [
                    observation("injected", "up", 10),
                    observation("other", "down", 20),
                ],
            )

            parser.assert_called_once_with("test-policy")

        self.assertEqual(
            result,
            {
                "services": [
                    observation("injected", "up", 10)
                ],
                "counts": {"up": 1, "down": 0, "unknown": 0},
            },
        )


if __name__ == "__main__":
    unittest.main()
