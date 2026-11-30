"""Check installed hook inputs against preserved pre-upgrade state."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from core_hook_test_support import hook_payload as _payload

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
                request = {**json.loads(payload), "agent_id": "native-helper"}
                result = subprocess.run(
                    launch,
                    input=json.dumps(request).encode(),
                    env=env,
                    capture_output=True,
                    check=True,
                )
                self.assertIn(b"CODEXY_THREAD_DELIVERY_NATIVE_SUBAGENT", result.stdout)
            self.assertEqual(database.read_bytes(), b"legacy state")
            self.assertCountEqual(data.rglob("*"), [database.parent, database])
