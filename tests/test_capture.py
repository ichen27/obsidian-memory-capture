import json
import tempfile
import unittest
from pathlib import Path

from capture import extract
from maintenance import ANCHOR, MANAGED, run, write
from status import render


class TestCapture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.state = base / "state"
        self.root = base / "demo"
        self.source = base / "logs/2026/12/20/rollout-a.jsonl"
        self.source.parent.mkdir(parents=True)
        self.hub = "my-knowledge-base/wiki/projects/Example.md"
        self.config = dict(
            vault=str(self.root),
            state=str(self.state),
            inputs={"codex": str(base / "logs")},
            since="2020-01-01",
            topics={"Demo": "widget"},
            hubs={"Demo": self.hub},
            checks=[dict(page=self.hub, expected=["preserve"])],
        )
        self.note(ANCHOR, "[[Example]] [[Capture status]]")
        self.note(self.hub, "Preserve this\n<!-- insert summary -->")
        self.append("The widget passed all sixteen checks.")

    def note(self, name, s):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(s)

    def append(self, msg, stamp="2026-12-20T13:45:00Z"):
        with self.source.open("a") as f:
            if f.tell() == 0:
                print(
                    json.dumps(
                        dict(
                            type="session_meta",
                            payload=dict(id="aabbccdd-01234567", source="cli"),
                        )
                    ),
                    file=f,
                )
            print(
                json.dumps(
                    dict(
                        timestamp=stamp,
                        type="event_msg",
                        payload=dict(type="task_complete", last_agent_message=msg),
                    )
                ),
                file=f,
            )

    def test_repeat_and_append(self):
        one = run(self.config)
        self.assertEqual(one["passed"], 1)
        self.assertEqual(one["errors"], [])
        self.assertEqual(run(self.config)["changed"], 0)
        self.append("New widget tests failed on two examples.", "2026-12-21T11:11:11Z")
        self.assertEqual(run(self.config)["sessions"], 1)
        text = (self.root / self.hub).read_text()
        self.assertIn("Preserve this", text)
        self.assertIn("failed", text)
        self.assertNotIn("passed", text)

    def test_bad_record_keeps_checkpoint(self):
        run(self.config)
        old = (self.state / "sessions.json").read_text()
        self.source.write_text(self.source.read_text() + '{"task_complete"')
        self.assertTrue(run(self.config)["errors"])
        self.assertEqual((self.state / "sessions.json").read_text(), old)

    def test_sensitive_and_tools(self):
        for s in [
            "I saved password: sample in the repository",
            "I merged the code. Reach me at foo@example.org",
            "I completed a vault sweep with no changes",
            "I saved " + ("sk-" + "z" * 30),
            "The deployed branch is https://example.org",
        ]:
            self.assertFalse(extract(s))
        self.source.write_text(
            self.source.read_text().replace('"cli"', '{"subagent": true}')
        )
        self.assertEqual(run(self.config)["sessions"], 0)

    def test_edited_block(self):
        run(self.config)
        file = self.root / self.hub
        new = file.read_text().replace("sixteen", "seven")
        file.write_text(new)
        self.assertTrue(run(self.config)["errors"])
        self.assertEqual(new, file.read_text())

    def test_broken_link_and_missing_input(self):
        self.note(ANCHOR, "[[No longer there]]")
        self.config["inputs"]["claude"] = str(self.root / "unavailable")
        result = run(self.config)
        self.assertEqual(result["missing"], 1)
        self.assertEqual(result["passed"], 0)
        self.assertTrue(result["errors"])

    def test_private_web_view(self):
        run(self.config)
        html = render(self.state)
        self.assertIn(b"Vault activity", html)
        for term in [b"widget", b"Example.md", b"aabbccdd", str(self.root).encode()]:
            self.assertNotIn(term, html)

    def test_refuse_symlink_and_stale_write(self):
        out = self.root / MANAGED
        out.parent.mkdir(exist_ok=True)
        out.symlink_to(self.source.parent, target_is_directory=True)
        self.assertTrue(run(self.config)["errors"])
        self.assertFalse((self.source.parent / "Recent work.md").exists())
        with self.assertRaises(ValueError):
            write(self.source, "replace", "old")

    def test_clip_and_private_opt_out(self):
        self.note("Clippings/One.md", "Example")
        self.note("Clippings/Two.md", "---\ncapture: false\n---\nExample")
        self.assertEqual(run(self.config)["clips"], 1)
        self.assertNotIn(
            "Two", (self.root / MANAGED / "Clippings by purpose.md").read_text()
        )

    def test_claude_final_only(self):
        logs = self.source.parent / "project"
        logs.mkdir()
        f = logs / "demo.jsonl"
        row = dict(
            type="assistant",
            sessionId="ddccbbaa-01234567",
            timestamp="2026-12-21T09:00:00Z",
            message=dict(
                stop_reason="end_turn",
                content=[
                    dict(type="text", text="The widget was updated successfully today.")
                ],
            ),
        )
        f.write_text(json.dumps(row) + "\n")
        self.config["inputs"]["claude"] = str(logs.parent)
        self.assertEqual(run(self.config)["sessions"], 2)
        row["isSidechain"] = True
        f.write_text(json.dumps(row) + "\n")
        self.assertEqual(run(self.config)["sessions"], 1)

    def test_scheduler_interval(self):
        self.config["interval_minutes"] = 60
        report = run(self.config)
        self.assertEqual(report["interval_minutes"], 60)
        self.assertIn(b"every 60 minutes", render(self.state))
        self.assertIn(
            "every 60 minutes", (self.root / MANAGED / "Capture status.md").read_text()
        )
        self.config["interval_minutes"] = 0
        with self.assertRaises(ValueError):
            run(self.config)
