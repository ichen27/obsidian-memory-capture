"""Extract short, attributed outcomes from completed local sessions only."""

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

KEY = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+)?PRIVATE KEY-----|\b(?:sk-[A-Za-z0-9_-]{20,}|AIza[\w-]{35}|gh[pousr]_\w{24,}|github_pat_\w{20,}|AKIA[A-Z0-9]{16}|xox[baprs]-[\w-]{20,})|(?:password|passphrase|token|api[_ -]?key|secret)\s*[:=]\s*\S+|Bearer\s+\S{12,}",
    re.I,
)
PRIVATE = re.compile(
    r"\b(?:insurance|health|billing|account number|postal|delivery addresses?|token|credential|identification|password|passcode|recovery phrase|private key|social security|credit card|checking account|routing number|bank account|prescription|patient|home address|access token|api key|medical|diagnosis|passport|tuition|GPA|student ID|SSN)\b|[\w.+-]+@[\w.-]+\.\w+|\d{3}[-. )]+\d{3}[-. ]\d{4}|\b\d{8,}\b|\b\d+ [A-Za-z ]{2,32} (?:Avenue|Street|Drive|Road|Blvd)\b",
    re.I,
)
BLOCK = re.compile(
    r"\b(?:vault sweep|memory capture|ingest pipeline|memory audit|nightly upkeep|automation context|heartbeat|scheduled run|automatic capture)\b",
    re.I,
)
OUTCOME = re.compile(
    r"\b(?:decided|selected|chose|approved|confirmed|verified|found|installed|released|shipped|passed|failed|measured|merged|resolved|implemented|completed|fixed|deployed|changed|replaced|saved|built|updated|recorded|tested|pushed|blocked|pending|rejected|supersedes|superseded|recommend|next step|still needs|unverified|decision|preferred|use only|on hold|do not)\b",
    re.I,
)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def path(value):
    return Path(value).expanduser().resolve()


def topic(text, rules):
    for name, pattern in rules.items():
        if re.search(pattern, text, re.I):
            return name
    return "Other"


def extract(text):
    """Extract complete lines only. No prompt, tool text, code, link or long ID."""
    text = text.split("<oai-mem-citation>")[0]
    if KEY.search(text) or PRIVATE.search(text) or BLOCK.search(text):
        return []
    lines = []
    for line in re.sub(r"(?s)```.*?(?:```|$)", "", text).splitlines():
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"[\*`]", "", line).strip(" -#•\t")
        if re.search(
            r"[/\\]{2}|/Users/|/Volumes/|[<>\[\]{}|@]|\S{40,}|\b(?:run|execute) (?:this|the following)",
            line,
            re.I,
        ):
            continue
        if (
            not re.search(
                r"(?i)found no security|^what is |^where |^how |^why |^which |^I.ve planned|^I verified the video",
                line,
            )
            and 25 <= len(line) <= 260
            and OUTCOME.search(line)
        ):
            lines.append(" ".join(line.split()))
    return list(dict.fromkeys(lines))[:2]


def read_session(file, source, rules):
    """Read one changed file. Stop on a partial record so the caller retries."""
    session = ""
    answers = []
    with file.open("rb") as handle:
        for i, raw in enumerate(handle):
            if not raw.strip():
                continue
            if source == "codex" and i and b'"task_complete"' not in raw:
                continue
            if source == "claude" and b'"assistant"' not in raw:
                continue
            msg = json.loads(raw)
            if source == "codex":
                d = msg.get("payload", {})
                if i == 0:
                    if msg["type"] != "session_meta":
                        raise ValueError("missing session header")
                    if not isinstance(d.get("source"), str) or d["source"] not in (
                        "vscode",
                        "cli",
                        "desktop",
                    ):
                        return []
                    session = d["id"]
                    continue
                if msg.get("type") != "event_msg" or d.get("type") != "task_complete":
                    continue
                answer = d.get("last_agent_message")
            else:
                d = msg.get("message", {})
                if (
                    msg.get("type") != "assistant"
                    or msg.get("isSidechain")
                    or d.get("stop_reason") != "end_turn"
                ):
                    continue
                session = msg["sessionId"]
                answer = "\n".join(
                    part["text"]
                    for part in d.get("content", [])
                    if part.get("type") == "text"
                )
            if not answer or not session:
                continue
            if not re.fullmatch("[a-fA-F0-9-]{8,64}", session):
                raise ValueError("invalid session id")
            lines = extract(answer)
            if lines:
                stamp = (
                    dt.datetime.fromisoformat(msg["timestamp"])
                    .astimezone()
                    .isoformat(timespec="seconds")
                )
                answers.append(
                    dict(
                        session=session,
                        source=source,
                        stamp=stamp,
                        group=topic(answer[:1800], rules),
                        lines=lines,
                    )
                )
    return answers


def collect(config, old, errors):
    """Cache completed summaries by file version. Never advance after a read error."""
    cache = old.copy()
    for name, directory in config["inputs"].items():
        base = path(directory)
        glob = "*/*/*/rollout-*.jsonl" if name == "codex" else "*/*.jsonl"
        if not base.is_dir():
            errors.append(name + " input unavailable")
            continue
        # Do not silently interpret a denied directory as a successful empty scan.
        list(base.iterdir())
        found = 0
        for file in base.glob(glob):
            if file.is_symlink() or not file.resolve().is_relative_to(base):
                continue
            found += 1
            key = name + ":" + digest(str(file))
            try:
                info = file.stat()
                version = [
                    info.st_size,
                    info.st_mtime_ns,
                    info.st_ino,
                    digest(json.dumps([config["since"], config["topics"], "v1"])),
                ]
                if dt.date.fromtimestamp(info.st_mtime).isoformat() < config["since"]:
                    continue
                if cache.get(key, {}).get("version") == version:
                    continue
                records = read_session(file, name, config["topics"])
                end = file.stat()
                if version[:3] != [end.st_size, end.st_mtime_ns, end.st_ino]:
                    raise ValueError("changed while reading")
                cache[key] = dict(
                    version=version,
                    records=[r for r in records if r["stamp"][:10] >= config["since"]],
                )
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                errors.append(key[:19] + " retry " + type(error).__name__)
        if not found:
            errors.append(name + " input empty")
    return cache


def latest(cache):
    sessions = {}
    for entry in cache.values():
        for record in entry["records"]:
            key = record["source"], record["session"]
            if record["stamp"] >= sessions.get(key, {}).get("stamp", ""):
                sessions[key] = record
    return sorted(
        sessions.values(), key=lambda x: (x["stamp"], x["session"]), reverse=True
    )
