"""Read-only preflight through the native hook with Codex's indexed Git config."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from github_native_hook_support import PLUGIN, native_command


PREFLIGHT = (
    "git status --short --branch",
    "git rev-parse HEAD",
    "git rev-parse --short HEAD",
    "git rev-parse --show-toplevel",
    "git worktree list --porcelain",
)


def host_config() -> list[tuple[str, str]]:
    # Codex resets the helper list with an empty entry before adding its helper.
    return [
        (key, value)
        for endpoint in (
            "https://chatgpt.com/backend-api/codex/sites/git/",
            "https://chatgpt-staging.com/backend-api/codex/sites/git/",
        )
        for key, value in (
            (f"credential.{endpoint}.helper", ""),
            (f"credential.{endpoint}.helper", "!exit 99"),
            (f"credential.{endpoint}.useHttpPath", "true"),
            (f"http.{endpoint}.proactiveAuth", "basic"),
            (f"http.{endpoint}.followRedirects", "false"),
        )
    ]


class GitReadOnlyPreflightTests(unittest.TestCase):
    def classify(self, cwd, event, command, entries, *, missing_value=False):
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("GIT_CONFIG_")
        }
        environment.update(PLUGIN_ROOT=str(PLUGIN), GIT_CONFIG_COUNT=str(len(entries)))
        for index, (key, value) in enumerate(entries):
            environment[f"GIT_CONFIG_KEY_{index}"] = key
            environment[f"GIT_CONFIG_VALUE_{index}"] = value
        if missing_value:
            del environment["GIT_CONFIG_VALUE_0"]
        hook = PLUGIN / "hooks" / "codexy-destructive-command.sh"
        return subprocess.run(
            native_command([str(hook), event]),
            input=json.dumps(
                {
                    "hook_event_name": event,
                    "tool_name": "Bash",
                    "tool_input": {"command": command},
                    "cwd": str(cwd),
                }
            ),
            env=environment,
            text=True,
            capture_output=True,
            check=True,
        ).stdout

    def test_normal_and_linked_worktree_preflight(self):
        with tempfile.TemporaryDirectory() as temporary:
            repository = Path(temporary) / "repository"
            linked = Path(temporary) / "managed"
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repository),
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=fixture@example.invalid",
                    "commit",
                    "--quiet",
                    "--allow-empty",
                    "-m",
                    "fixture",
                ],
                check=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repository),
                    "worktree",
                    "add",
                    "--quiet",
                    "--detach",
                    str(linked),
                ],
                check=True,
            )
            for cwd in (repository, linked):
                for event in ("PreToolUse", "PermissionRequest"):
                    for command in PREFLIGHT:
                        for entries in ([], host_config()):
                            with self.subTest(
                                cwd=cwd.name,
                                event=event,
                                command=command,
                                host_config=bool(entries),
                            ):
                                self.assertEqual(
                                    self.classify(cwd, event, command, entries), ""
                                )

    def test_host_configuration_keeps_safety_checks(self):
        event = "PreToolUse"
        entries = host_config()
        for command, diagnostic in (
            ("git reset --hard HEAD", "DESTRUCTIVE_EFFECT"),
            ("git push --force origin HEAD", "DESTRUCTIVE_EFFECT"),
            ("gh auth token", "CREDENTIAL_EXPOSURE"),
            (
                "git status --short --branch && git reset --hard HEAD",
                "DESTRUCTIVE_EFFECT",
            ),
        ):
            with self.subTest(command=command):
                self.assertIn(
                    f"CODEXY_DESTRUCTIVE_COMMAND_{diagnostic}",
                    self.classify(PLUGIN, event, command, entries),
                )
        for extra in (
            [("core.fsmonitor", "!exit 99")],
            [("alias.status", "status"), ("alias.status", "reset --hard")],
            [("credential.https://example.invalid/.helper", "!exit 99")],
        ):
            with self.subTest(extra=extra):
                self.assertIn(
                    "CODEXY_DESTRUCTIVE_COMMAND_DESTRUCTIVE_EFFECT",
                    self.classify(PLUGIN, event, PREFLIGHT[0], entries + extra),
                )
        self.assertIn(
            "CODEXY_DESTRUCTIVE_COMMAND_DESTRUCTIVE_EFFECT",
            self.classify(PLUGIN, event, PREFLIGHT[0], entries, missing_value=True),
        )
