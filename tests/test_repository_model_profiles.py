"""Tests for benchmark-informed repository model profiles."""

import argparse
import io
import json
import unittest
from unittest.mock import patch

from workbench.repository_local import add_local_command

from workbench.repository_model_profiles import (
    GENERATION_TIMEOUT_SECONDS,
    PRIMARY_MODEL,
    ROUTING_PROFILES,
    generate_profile_local,
    select_models,
)


class RepositoryModelProfileTests(unittest.TestCase):

    def test_quality_primary(self):
        self.assertEqual(select_models("quality"), [PRIMARY_MODEL])

    def test_quality_fallback_order(self):
        self.assertEqual(
            select_models("quality-fallback"),
            [
                PRIMARY_MODEL,
                "devstral-small-2:24b",
                "qwen3-coder:30b-a3b-q4_K_M",
            ],
        )

    def test_experimental_model_is_separate(self):
        experimental = select_models("experimental-32b")
        self.assertEqual(len(experimental), 1)
        self.assertNotIn(
            experimental[0],
            select_models("quality-fallback"),
        )

    def test_explicit_models_preserved(self):
        models = ["qwen3:8b", "phi4:14b"]
        self.assertEqual(select_models(explicit=models), models)

    def test_unknown_profile_rejected(self):
        with self.assertRaises(ValueError):
            select_models("unknown")

    def test_conflicting_selection_rejected(self):
        with self.assertRaises(ValueError):
            select_models("quality", ["qwen3:8b"])

    def test_empty_selection_rejected(self):
        with self.assertRaises(ValueError):
            select_models()

    def test_profile_selection_returns_independent_list(self):
        models = select_models("quality")
        models.clear()
        self.assertEqual(select_models("quality"), [PRIMARY_MODEL])

    def test_cli_profiles_registered(self):
        parser = argparse.ArgumentParser()
        commands = parser.add_subparsers(dest="command")
        add_local_command(commands)

        local = commands.choices["local"]

        groups = [
            group
            for group in local._mutually_exclusive_groups
            if {
                option
                for action in group._group_actions
                for option in action.option_strings
            } == {"--model", "--routing-profile"}
        ]

        self.assertEqual(len(groups), 1)
        self.assertTrue(groups[0].required)

        action = next(
            action
            for action in local._actions
            if "--routing-profile" in action.option_strings
        )

        self.assertEqual(
            set(action.choices),
            set(ROUTING_PROFILES),
        )

    @patch("workbench.repository_model_profiles.urllib.request.urlopen")
    def test_primary_generation_settings(self, urlopen):
        urlopen.return_value.__enter__.return_value = io.StringIO(
            json.dumps({"done": True, "response": "test"})
        )

        result = generate_profile_local(
            PRIMARY_MODEL,
            "Example",
            num_ctx=8192,
            num_predict=2048,
        )

        request = urlopen.call_args.args[0]
        payload = json.loads(request.data)

        self.assertTrue(result["done"])
        self.assertEqual(
            request.full_url,
            "http://127.0.0.1:11434/api/generate",
        )
        self.assertFalse(payload["think"])
        self.assertEqual(payload["keep_alive"], 0)
        self.assertEqual(payload["options"]["temperature"], 0)
        self.assertEqual(payload["options"]["seed"], 42)
        self.assertEqual(payload["options"]["num_ctx"], 8192)
        self.assertEqual(payload["options"]["num_predict"], 2048)
        self.assertEqual(
            urlopen.call_args.kwargs["timeout"],
            GENERATION_TIMEOUT_SECONDS,
        )

    @patch("workbench.repository_model_profiles.urllib.request.urlopen")
    def test_devstral_does_not_receive_think_option(self, urlopen):
        urlopen.return_value.__enter__.return_value = io.StringIO(
            json.dumps({"done": True})
        )

        generate_profile_local(
            "devstral-small-2:24b",
            "Example",
        )

        payload = json.loads(urlopen.call_args.args[0].data)
        self.assertNotIn("think", payload)

    @patch("workbench.repository_model_profiles.urllib.request.urlopen")
    def test_unapproved_model_rejected_before_request(self, urlopen):
        with self.assertRaises(ValueError):
            generate_profile_local("unknown-model", "Example")

        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
