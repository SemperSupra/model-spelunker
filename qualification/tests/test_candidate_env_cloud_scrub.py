#!/usr/bin/env python3
"""Offline synthetic environment-policy regression. No real credentials or network."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "endpoint_policy.py"
SPEC = importlib.util.spec_from_file_location("candidate_endpoint_policy", SOURCE)
assert SPEC and SPEC.loader
POLICY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(POLICY)


class CloudCredentialScrubTests(unittest.TestCase):
    def setUp(self):
        self.fake_env = {
            "PATH": "/usr/bin",
            "HOME": "/synthetic/home",
            "OPENAI_API_KEY": "SYNTHETIC_OPENAI_NOT_REAL",
            "OPENROUTER_API_KEY": "SYNTHETIC_OPENROUTER_NOT_REAL",
            "ANTHROPIC_API_KEY": "SYNTHETIC_ANTHROPIC_NOT_REAL",
            "HTTPS_PROXY": "http://proxy.invalid:8080",
            "http_proxy": "http://proxy.invalid:8080",
            "MODEL_SPELUNKER_LOCAL_OPENAI_API_KEY": "SYNTHETIC_PRIVATE_LOCAL_ROUTE_NOT_REAL",
            "NONSECRET_MARKER": "PRESERVE_IF_EXPLICIT",
        }
        self.banned = {"OPENAI_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY",
                       "HTTPS_PROXY", "http_proxy"}

    def assert_clean(self, value):
        self.assertTrue(self.banned.isdisjoint(value), sorted(self.banned.intersection(value)))
        self.assertEqual(value.get("PATH"), "/usr/bin")

    def test_minimal_defaults_scrub_ambient_cloud_and_proxy(self):
        result = POLICY.sanitize_candidate_env(self.fake_env, mode="minimal")
        self.assert_clean(result)
        self.assertNotIn("NONSECRET_MARKER", result)
        self.assertNotIn("MODEL_SPELUNKER_LOCAL_OPENAI_API_KEY", result)

    def test_explicit_pass_env_cannot_override_forbidden_keys(self):
        requested = list(self.banned) + ["NONSECRET_MARKER"]
        result = POLICY.sanitize_candidate_env(self.fake_env, mode="minimal", pass_env=requested)
        self.assert_clean(result)
        self.assertEqual(result.get("NONSECRET_MARKER"), "PRESERVE_IF_EXPLICIT")

    def test_inherit_mode_still_scrubs_cloud_and_proxy(self):
        result = POLICY.sanitize_candidate_env(self.fake_env, mode="inherit")
        self.assert_clean(result)
        self.assertEqual(result.get("NONSECRET_MARKER"), "PRESERVE_IF_EXPLICIT")

    def test_private_local_route_credential_remains_explicitly_scoped(self):
        # Reuse the separately named, explicitly configured private-local route
        # interface. It is not a fallback from OPENAI_API_KEY.
        result = POLICY.sanitize_candidate_env(
            self.fake_env, mode="minimal",
            pass_env=["OPENAI_API_KEY", "MODEL_SPELUNKER_LOCAL_OPENAI_API_KEY"]
        )
        self.assert_clean(result)
        self.assertEqual(result.get("MODEL_SPELUNKER_LOCAL_OPENAI_API_KEY"),
                         "SYNTHETIC_PRIVATE_LOCAL_ROUTE_NOT_REAL")


if __name__ == "__main__":
    unittest.main()
