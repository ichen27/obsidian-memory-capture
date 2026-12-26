"""Build a disposable synthetic vault and verify a repeat pass."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from maintenance import ANCHOR, MANAGED, run

with TemporaryDirectory() as folder:
    root = Path(folder) / "vault"
    index = root / ANCHOR
    index.parent.mkdir(parents=True)
    index.write_text("[[Garden]] · [[Capture status]]")
    hub = index.parent / "Garden.md"
    hub.write_text("# Garden\n\n<!-- insert summary -->")
    logs = root.parent / "logs"
    log = logs / "2026/03/01/rollout-demo.jsonl"
    log.parent.mkdir(parents=True)
    events = [
        {
            "type": "session_meta",
            "payload": {"source": "cli", "id": "12345678-aaaa-bbbb-cccc-123456789abc"},
        },
        {
            "type": "event_msg",
            "timestamp": "2026-03-01T12:00:00Z",
            "payload": {
                "type": "task_complete",
                "last_agent_message": "We selected a second raised bed for the garden.",
            },
        },
    ]
    log.write_text("".join(json.dumps(e) + "\n" for e in events))
    settings = dict(
        vault=str(root),
        state=str(root.parent / "state"),
        inputs={"codex": str(logs)},
        since="2020-01-01",
        topics={"Garden": "garden"},
        hubs={"Garden": str(hub.relative_to(root))},
    )
    assert not run(settings)["errors"]
    assert run(settings)["changed"] == 0
    print((root / MANAGED / "Recent work.md").read_text())
