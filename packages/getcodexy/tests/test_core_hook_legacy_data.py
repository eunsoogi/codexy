"""Check installed hook inputs against preserved pre-upgrade state."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from core_hook_test_support import hook_payload as _payload
from core_hook_test_support import temporary_primary_checkout, worker_creation_input

HOOKS = Path(__file__).resolve().parents[3] / "plugins/codexy/hooks"


class CoreHookLegacyDataTests(unittest.TestCase):
    @unittest.skipUnless(os.name != "nt", "POSIX launcher coverage")
    def test_legacy_plugin_data_is_ignored_and_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            database = data / "supervision" / "reservations.sqlite3"
            database.parent.mkdir()
            database.write_bytes(b"legacy state")
            env = {**os.environ, "PLUGIN_DATA": directory}
            for event in ("PreToolUse", "PermissionRequest"):
                tool = "mcp__codex_app__send_message_to_thread"
                route = {
                    "threadId": "parent",
                    "model": "gpt-6.2-sol",
                    "thinking": "low",
                }
                payload = _payload(event, tool, route)
                launch = [str(HOOKS / "codexy-thread-delivery.sh"), event]
                result = subprocess.run(
                    launch, input=payload, env=env, capture_output=True, check=True
                )
                self.assertEqual((result.stdout, result.stderr), (b"", b""))
            self.assertEqual(database.read_bytes(), b"legacy state")
            self.assertCountEqual(data.rglob("*"), [database.parent, database])

    @unittest.skipUnless(os.name != "nt", "POSIX launcher coverage")
    def test_host_subagent_identity_cannot_create_or_message_app_tasks(self):
        routes = (
            ("child-thread-creation", "create_thread", worker_creation_input()),
            (
                "thread-delivery",
                "send_message_to_thread",
                {"threadId": "parent", "model": "gpt-6.2-sol", "thinking": "low"},
            ),
        )
        environment = os.environ.copy()
        _ = environment.pop("PLUGIN_DATA", None)
        with temporary_primary_checkout() as cwd:
            for launcher, tool, route in routes:
                for event in ("PreToolUse", "PermissionRequest"):
                    payload = json.loads(
                        _payload(event, f"mcp__codex_app__{tool}", route, cwd=cwd)
                    )
                    command = [str(HOOKS / f"codexy-{launcher}.sh"), event]
                    for field in ("agent_id", "agent_type"):
                        with self.subTest(tool=tool, event=event, field=field):
                            result = subprocess.run(
                                command,
                                input=json.dumps(
                                    {**payload, field: "native-helper"}
                                ).encode(),
                                env=environment,
                                capture_output=True,
                                check=True,
                            )
                            family = launcher.replace("-", "_").upper()
                            self.assertIn(
                                f"CODEXY_{family}_NATIVE_SUBAGENT".encode(),
                                result.stdout,
                            )
