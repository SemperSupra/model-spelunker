"""Non-model regression for the public hosted-substrate producer and receipt contract."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from qualification.hosted_substrate import PROFILE_REF, ROOT, git, resolve_binding, validate_receipt


class HostedSubstrateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.head = git("rev-parse", "HEAD").decode().strip()
        cls.profiles = json.loads(git("show", f"{cls.head}:{PROFILE_REF}"))["profile_ids"]

    def test_native_receipts_bind_each_declared_profile(self):
        for profile in self.profiles:
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                binding = resolve_binding(self.head, profile)
                metadata = root / "candidate.json"
                metadata.write_text(json.dumps({
                    "harness": {"name": "contract-test", "version": "1"},
                    "model": {"provider": "none", "id": "contract-test"},
                    "toolset": ["write_file"],
                }), encoding="utf-8")
                output = root / "receipt.json"
                launch = subprocess.run([
                    sys.executable, "-m", "qualification.run_task",
                    "--task-commit", self.head,
                    "--substrate-profile-id", profile,
                    "--substrate-profile-commit", binding["profile_commit"],
                    "--substrate-profile-digest", binding["profile_digest"],
                    "qualification/tasks/text-repair-v0", str(metadata), str(output),
                    "--", sys.executable, str(ROOT / "qualification/test_candidate.py"),
                ], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(launch.returncode, 0, launch.stderr)
                receipt = json.loads(output.read_bytes())
                validate_receipt(receipt, binding)
                for field, value in (
                    ("profile_id", "unbound-profile"),
                    ("profile_commit", "prebuilt-openworker-ollama-v1"),
                    ("profile_commit", "0" * 40),
                    ("profile_digest", "sha256:" + "0" * 64),
                ):
                    invalid = deepcopy(receipt)
                    invalid["substrate"][field] = value
                    with self.assertRaises(ValueError):
                        validate_receipt(invalid, binding)

    def test_binding_requires_declared_profile_and_actual_checkout(self):
        with self.assertRaisesRegex(ValueError, "unknown hosted substrate profile"):
            resolve_binding(self.head, "unbound-profile")
        for commit in ("prebuilt-openworker-ollama-v1", "0" * 40):
            with self.assertRaisesRegex(ValueError, "full checked-out Git HEAD"):
                resolve_binding(commit, self.profiles[0])

    def test_hosted_os_and_arch_must_match_declaration(self):
        environment = {"GITHUB_ACTIONS": "true", "RUNNER_OS": "Linux", "RUNNER_ARCH": "X64"}
        release = {"ID": "ubuntu", "VERSION_ID": "24.04"}
        with patch.dict("os.environ", environment), patch(
            "platform.freedesktop_os_release", return_value=release
        ):
            self.assertEqual(
                resolve_binding(self.head, self.profiles[0], check_runner=True),
                resolve_binding(self.head, self.profiles[0]),
            )
        with patch.dict("os.environ", {**environment, "RUNNER_ARCH": "ARM64"}), patch(
            "platform.freedesktop_os_release", return_value=release
        ):
            with self.assertRaisesRegex(ValueError, "runtime does not match"):
                resolve_binding(self.head, self.profiles[0], check_runner=True)


if __name__ == "__main__":
    unittest.main()
