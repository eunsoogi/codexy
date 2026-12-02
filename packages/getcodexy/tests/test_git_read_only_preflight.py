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
    def classify(
        self, cwd, event, command, entries, *, missing_value=False, count=None
    ):
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("GIT_CONFIG_")
        }
        environment.update(
            PLUGIN_ROOT=str(PLUGIN),
            GIT_CONFIG_COUNT=str(len(entries) if count is None else count),
        )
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
            git = ["git", "-C", str(repository)]
            for name in ("first file", "second", "untouched"):
                (repository / name).write_text("initial\n", encoding="utf-8")
            subprocess.run(
                [*git, "add", "--", "first file", "second", "untouched"], check=True
            )
            for message in ("initial fixture", "second fixture commit"):
                subprocess.run(
                    [
                        *git,
                        "-c",
                        "user.name=Fixture",
                        "-c",
                        "user.email=fixture@example.invalid",
                        "commit",
                        "--quiet",
                        "--allow-empty",
                        "-m",
                        message,
                    ],
                    check=True,
                )
            first, second = subprocess.check_output(
                [*git, "rev-list", "--reverse", "HEAD"], text=True
            ).splitlines()
            subprocess.run(
                [*git, "worktree", "add", "--quiet", "--detach", str(linked)],
                check=True,
            )
            for cwd in (repository, linked):
                for event in ("PreToolUse", "PermissionRequest"):
                    self.check_effects(cwd, event, first, second)

    def check_effects(self, cwd, event, first, second):
        reads_and_staging = (
            *PREFLIGHT,
            "git status --porcelain",
            "git --no-pager status --short",
            'git diff -- "first file" second',
            'git diff --name-only -- "first file" second',
            'git add -- "first file" second',
            'git add --verbose -- "first file" second',
            f"git merge-base --is-ancestor {first} {second}",
        )
        for entries in ([], host_config()[:2], host_config()):
            for command in reads_and_staging:
                with self.subTest(
                    cwd=cwd.name, event=event, command=command, count=len(entries)
                ):
                    self.assertEqual(self.classify(cwd, event, command, entries), "")
        entries = host_config()
        for command, reason in (
            ("git add -A", "staging-scope"),
            ("git diff --stat && (git add -A)", "staging-scope"),
            ("git push --force origin HEAD", "git-remote-update"),
            ("git diff --stat && git push --force origin HEAD", "git-remote-update"),
            ('git add -i -- "first file"', "git-config-unresolved"),
            ("gh auth token", "credential-exposure"),
        ):
            with self.subTest(cwd=cwd.name, event=event, command=command):
                self.assertIn(
                    f"rule={reason};", self.classify(cwd, event, command, entries)
                )
        named = 'git add -- "first file" second'
        self.assertIn(
            "rule=git-config-entry;",
            self.classify(cwd, event, named, entries, missing_value=True),
        )
        self.assertIn(
            "rule=git-config-count;",
            self.classify(cwd, event, named, entries, count="invalid"),
        )
        malformed = self.classify(
            cwd, event, named, entries + [("invalid-key", "private-fixture-value")]
        )
        self.assertIn("rule=git-config-malformed;", malformed)
        self.assertNotIn("private-fixture-value", malformed)

        # Git aliases are scalar. The final value determines the effective operation.
        alias = entries + [
            ("alias.fixture-stage", "status"),
            ("alias.fixture-stage", "add"),
        ]
        self.assertIn(
            "rule=staging-scope;",
            self.classify(cwd, event, "git fixture-stage -A", alias),
        )
        self.assertEqual(
            self.classify(
                cwd, event, 'git fixture-stage -- "first file" second', alias
            ),
            "",
        )

    def test_worktree_settings_are_checked_before_exempting_http(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git = ["git", "-C", str(root)]
            subprocess.run([*git, "init", "-q"], check=True)
            (root / "payload").write_text("fixture\n", encoding="utf-8")
            (root / ".gitattributes").write_text(
                "payload filter=fixture\n", encoding="utf-8"
            )
            subprocess.run(
                [*git, "config", "filter.fixture.clean", "fixture-filter"], check=True
            )
            for event in ("PreToolUse", "PermissionRequest"):
                # The hook must deny admission without executing the configured filter.
                result = self.classify(root, event, "git add -- payload", host_config())
                self.assertIn("rule=git-config-unresolved;", result)
                self.assertNotIn("fixture-filter", result)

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
            [("diff.example.command", "fixture-driver")],
            [("filter.fixture.clean", "fixture-filter")],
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
