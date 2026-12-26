import copy
import unittest

from candidate import summarize_checks


class ServiceHealthAcceptanceTests(unittest.TestCase):

    def test_empty_input(self):
        self.assertEqual(
            summarize_checks([]),
            {
                "total": 0,
                "healthy": 0,
                "unhealthy": 0,
                "unhealthy_services": [],
            },
        )

    def test_latest_valid_state(self):
        records = [
            {"service": "nginx", "status": "down"},
            {"service": "nginx", "status": "up"},
            {"service": "ssh", "status": "down"},
        ]

        self.assertEqual(
            summarize_checks(records),
            {
                "total": 2,
                "healthy": 1,
                "unhealthy": 1,
                "unhealthy_services": ["ssh"],
            },
        )

    def test_invalid_records(self):
        records = [
            None,
            "invalid",
            {},
            {"service": "", "status": "up"},
            {"service": 123, "status": "up"},
            {"service": "nginx", "status": "UP"},
            {"service": "ssh", "status": "unknown"},
            {"service": "docker", "status": "up"},
        ]

        self.assertEqual(
            summarize_checks(records),
            {
                "total": 1,
                "healthy": 1,
                "unhealthy": 0,
                "unhealthy_services": [],
            },
        )

    def test_trim_and_sort(self):
        records = [
            {"service": " ssh ", "status": "down"},
            {"service": "nginx", "status": "down"},
            {"service": "ssh", "status": "down"},
        ]

        self.assertEqual(
            summarize_checks(records),
            {
                "total": 2,
                "healthy": 0,
                "unhealthy": 2,
                "unhealthy_services": ["nginx", "ssh"],
            },
        )

    def test_invalid_update_preserves_state(self):
        records = [
            {"service": "nginx", "status": "up"},
            {"service": "nginx", "status": "invalid"},
        ]

        self.assertEqual(
            summarize_checks(records),
            {
                "total": 1,
                "healthy": 1,
                "unhealthy": 0,
                "unhealthy_services": [],
            },
        )

    def test_case_sensitivity_and_no_mutation(self):
        records = [
            {"service": "SSH", "status": "up"},
            {"service": " ssh ", "status": "down"},
        ]

        original = copy.deepcopy(records)

        self.assertEqual(
            summarize_checks(records),
            {
                "total": 2,
                "healthy": 1,
                "unhealthy": 1,
                "unhealthy_services": ["ssh"],
            },
        )

        self.assertEqual(records, original)


if __name__ == "__main__":
    unittest.main()
