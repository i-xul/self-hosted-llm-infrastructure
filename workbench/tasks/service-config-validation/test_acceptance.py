import json
import unittest

from candidate import parse_service_config


def service(**changes):
    result = {
        "name": "nginx",
        "host": "localhost",
        "port": 80,
    }

    result.update(changes)

    return result


def parse(services, **changes):
    config = {"services": services}
    config.update(changes)

    return parse_service_config(
        json.dumps(config)
    )


class ServiceConfigAcceptanceTests(unittest.TestCase):

    def test_minimal_configuration(self):
        self.assertEqual(
            parse([service()]),
            {
                "version": 1,
                "services": [{
                    "name": "nginx",
                    "host": "localhost",
                    "port": 80,
                    "enabled": True,
                    "timeout": 10,
                }],
            },
        )

    def test_empty_services(self):
        self.assertEqual(
            parse([], version=1),
            {"version": 1, "services": []},
        )

    def test_trim_and_sort(self):
        result = parse([
            service(name=" ssh ", host=" server2 "),
            service(name=" nginx ", host=" server1 "),
        ])

        self.assertEqual(
            [item["name"] for item in result["services"]],
            ["nginx", "ssh"],
        )

        self.assertEqual(
            [item["host"] for item in result["services"]],
            ["server1", "server2"],
        )

    def test_explicit_values_and_boundaries(self):
        result = parse([
            service(
                name="first",
                port=1,
                enabled=False,
                timeout=1,
            ),
            service(
                name="last",
                port=65535,
                enabled=True,
                timeout=120,
            ),
        ])

        first, last = result["services"]

        self.assertEqual(first["port"], 1)
        self.assertIs(first["enabled"], False)
        self.assertEqual(first["timeout"], 1)
        self.assertEqual(last["port"], 65535)
        self.assertIs(last["enabled"], True)
        self.assertEqual(last["timeout"], 120)

    def test_invalid_json_and_input_type(self):
        for value in ("{", "", None, 123, b"{}"):
            with self.assertRaises(ValueError):
                parse_service_config(value)

    def test_invalid_root_type(self):
        for value in ([], None, 1, "invalid"):
            with self.assertRaises(ValueError):
                parse_service_config(json.dumps(value))

    def test_required_and_unknown_root_fields(self):
        for value in (
            {},
            {"version": 1},
            {"services": [], "unknown": True},
        ):
            with self.assertRaises(ValueError):
                parse_service_config(json.dumps(value))

    def test_unsupported_version(self):
        for value in (0, 2, True, 1.0, "1", None):
            with self.assertRaises(ValueError):
                parse([], version=value)

    def test_invalid_services_type(self):
        for value in ({}, None, "invalid", 123):
            with self.assertRaises(ValueError):
                parse(value)

    def test_invalid_service_fields(self):
        for value in (
            None,
            "invalid",
            [],
            {},
            {"name": "nginx", "host": "localhost"},
            service(unknown=True),
        ):
            with self.assertRaises(ValueError):
                parse([value])

    def test_invalid_name_and_host(self):
        for key in ("name", "host"):
            for value in ("", "   ", None, 123, True):
                with self.assertRaises(ValueError):
                    parse([service(**{key: value})])

    def test_invalid_ports(self):
        for value in (
            0, -1, 65536, True, 80.0, "80", None
        ):
            with self.assertRaises(ValueError):
                parse([service(port=value)])

    def test_invalid_optional_fields(self):
        for value in ("true", 1, None):
            with self.assertRaises(ValueError):
                parse([service(enabled=value)])

        for value in (0, 121, True, 10.0, "10", None):
            with self.assertRaises(ValueError):
                parse([service(timeout=value)])

    def test_duplicate_names_and_case_sensitivity(self):
        with self.assertRaises(ValueError):
            parse([
                service(name="nginx"),
                service(name=" nginx "),
            ])

        result = parse([
            service(name="nginx"),
            service(name="NGINX"),
        ])

        self.assertEqual(
            [item["name"] for item in result["services"]],
            ["NGINX", "nginx"],
        )

    def test_duplicate_json_keys(self):
        invalid = (
            '{"services":[],"services":[]}',
            '{"version":1,"version":1,"services":[]}',
            '{"services":[{"name":"a","name":"b",'
            '"host":"localhost","port":80}]}',
        )

        for value in invalid:
            with self.assertRaises(ValueError):
                parse_service_config(value)


if __name__ == "__main__":
    unittest.main()
