"""Loopback-only status view. No filesystem or transcript browsing routes."""

import json
import os
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def render(state):
    report = json.loads((state / "status.json").read_text())
    completed = datetime.fromisoformat(report["at"]).astimezone()
    age = (time.time() - completed.timestamp()) / 60
    try:
        saved = datetime.fromtimestamp(
            float(json.loads((state / "backup.json").read_text())["time"])
        ).astimezone()
    except FileNotFoundError:
        saved = None
    errors = len(report["errors"])
    minutes = int(report.get("interval_minutes", 15))
    stale = age > 2 * minutes + 5 or age < -1
    late = not saved or (time.time() - saved.timestamp()) > 26 * 3600
    label = (
        "Check the schedule"
        if stale
        else "Review needed"
        if errors or late
        else "Up to date"
    )
    accent = "#a44221" if stale or errors or late else "#166555"

    def num(k):
        return int(report[k])

    fmt = "%b %d · %I:%M %p %Z"
    cards = [
        ("Sessions", num("sessions"), "With eligible outcomes"),
        ("Recent notes", num("notes"), "In the review window"),
        ("Clippings", num("clips"), "Grouped for review"),
        ("Unlinked sources", num("pending"), "Recent raw notes"),
    ]
    tiles = "".join(
        f"<article>{name}<strong>{value}</strong><small>{hint}</small></article>"
        for name, value, hint in cards
    )
    rows = [
        (
            "Encrypted snapshot checked",
            saved.strftime(fmt) if saved else "Not verified",
        ),
        ("Evidence checks", f"{num('passed')} of {num('checks')} passed"),
        ("Missing monitored links", num("missing")),
        ("Processing errors", errors),
    ]
    detail = "".join(f"<div><span>{k}</span><b>{v}</b></div>" for k, v in rows)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Obsidian Memory Capture</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;max-width:950px;padding:7vh 5vw;background:#f5f6f1;color:#183335;font:16px -apple-system,BlinkMacSystemFont,Arial,sans-serif}}
header,div{{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}}
header{{font-weight:600;letter-spacing:.08em;font-size:12px}}em{{color:{accent};font-style:normal;letter-spacing:normal;font-size:15px}}
h1{{font:normal clamp(34px,5vw,58px) Georgia,serif;letter-spacing:-.04em;margin:42px 0 10px}}
p,small{{color:#526764;line-height:1.5}}section{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:35px 0}}
article{{background:#fff;padding:20px 14px;border-radius:12px;font-size:14px}}strong{{display:block;font-size:36px;font-weight:500;margin:12px 0 5px;font-variant-numeric:tabular-nums}}
div{{padding:16px 0;border-top:1px solid #c8d4ce}}b{{font-size:14px}}footer{{margin-top:32px;max-width:65ch}}
@media(max-width:730px){{section{{grid-template-columns:repeat(2,1fr)}}body{{padding-top:32px}}}}
</style><header>OBSIDIAN MEMORY CAPTURE <em>● {label}</em></header>
<h1>Vault activity</h1><p>Last pass · {completed.strftime(fmt)}<br>Scheduled every {minutes} minutes while the scheduler is active</p>
<section>{tiles}</section>{detail}
<footer><small>Open Capture status and Review queue in Obsidian for details. An evidence check confirms a link and expected wording. It cannot confirm that a conclusion still holds.</small></footer></html>""".encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path not in ("/", "/health"):
            self.send_error(404)
            return
        try:
            page = render(self.server.state)
            data = b"ready" if self.path == "/health" else page
            self.send_response(200)
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            self.send_error(503)
            return
        self.send_header(
            "Content-Type",
            "text/plain" if self.path == "/health" else "text/html; charset=utf-8",
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), Handler) as server:
        server.state = Path(os.environ["STATUS_DIR"]).expanduser()
        server.serve_forever()
