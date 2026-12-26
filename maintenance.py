"""Build local review pages and track source versions without editing original notes."""

import datetime as dt
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from capture import KEY, PRIVATE, collect, digest, latest, path, topic
from checks import check_routes

START = "<!-- local-summary "
END = "<!-- /local-summary -->"
MANAGED = "my-knowledge-base/wiki/memory/"
ANCHOR = "my-knowledge-base/wiki/index.md"


def write(file, text, previous):
    if file.is_symlink():
        raise ValueError("symlink refused")
    if previous == text:
        return False
    file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=file.parent, delete=False) as tmp:
        tmp.write(text)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        if previous is None:
            os.link(tmp.name, file)
        else:
            if file.read_text() != previous:
                raise ValueError("concurrent edit")
            os.replace(tmp.name, file)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return True


def publish(root, relative, body, errors, *, hub=False):
    file = root / relative
    try:
        if (
            file.resolve() != file
            or not file.is_relative_to(root)
            or file.suffix != ".md"
        ):
            raise ValueError("unsafe path")
        old = file.read_text() if file.exists() else None
        s = old or ""
        block = START + digest(body) + " -->\n" + body + "\n" + END
        if START in s or END in s:
            match = re.search(
                r"<!-- local-summary ([0-9a-f]{64}) -->\n(.*?)\n<!-- /local-summary -->",
                s,
                re.S,
            )
            if (
                s.count(START) != 1
                or s.count(END) != 1
                or not match
                or digest(match[2]) != match[1]
            ):
                raise ValueError("managed block edited")
            new = s[: match.start()] + block + s[match.end() :]
        elif hub and old and "<!-- insert summary -->" in old:
            new = old.replace("<!-- insert summary -->", block, 1)
        elif old is None and not hub:
            new = block + "\n"
        else:
            raise ValueError("unmanaged file")
        return write(file, new, old)
    except (OSError, ValueError) as exc:
        errors.append("Preserved " + relative + " / " + type(exc).__name__)
        return False


def link(rel, title=None):
    name = rel.removesuffix(".md")
    return "[[" + name + "|" + (title or name.split("/")[-1]) + "]]"


def markdown_files(root):
    def failed(error):
        raise error

    for folder, dirs, files in os.walk(root, onerror=failed):
        dirs[:] = [
            d
            for d in dirs
            if not d.startswith(".") and not (Path(folder) / d).is_symlink()
        ]
        for name in files:
            file = Path(folder) / name
            if (
                not file.is_symlink()
                and not name.startswith(".")
                and name.endswith(".md")
            ):
                yield file


def inventory(root, config):
    notes = []
    clips = defaultdict(list)
    mentions = set()
    review = []
    excluded = 0
    tasks = []
    themes = Counter()
    for file in markdown_files(root):
        rel = file.relative_to(root).as_posix()
        short = rel.removeprefix("my-knowledge-base/")
        if rel.startswith(MANAGED) or rel == ANCHOR:
            continue
        if short.startswith(
            (
                "wiki/sessions/",
                "raw/Archive/",
                "raw/apple-notes/",
                "raw/codex/",
                "raw/claude-code/",
                "raw/router/",
                "wiki/archive/",
            )
        ):
            continue
        text = file.read_text()
        if KEY.search(text) or re.search(
            r"(?im)^(?:private: true|capture: (?:false|private|off))\s*$", text
        ):
            excluded += 1
            continue
        if (
            re.search(r"[\[\]|#<>\r\n]", rel)
            or PRIVATE.search(file.stem)
            or KEY.search(rel)
        ):
            continue
        date = dt.date.fromtimestamp(file.stat().st_mtime).isoformat()
        if short.startswith("Clippings/"):
            kind = (
                "Professional profiles"
                if re.search(r"(?im)^source: .*linkedin\.com/", text)
                else "Reading"
            )
            clips[kind].append((date, rel))
            continue
        clean = re.sub(r"(?s)<!-- local-summary .*?<!-- /local-summary -->", "", text)
        if short.startswith("wiki/"):
            mentions.update(
                t.split("/")[-1].removesuffix(".md").casefold()
                for t in re.findall(r"\[\[([^\]|#\n]+)", clean)
            )
        if rel in config["hubs"].values() or date < config["since"]:
            continue
        if short.startswith("raw/"):
            review.append((date, rel))
            continue
        if short.startswith(("projects/", "wiki/", "concepts/")):
            group = topic(file.stem, config["topics"])
            notes.append((date, rel, group))
            if re.search(r"(?m)^[-*] \[ \] ", clean):
                tasks.append(rel)
            if short.startswith("wiki/projects/"):
                tags = re.search(r"(?m)^topics: *\[([^\]]+)\]", clean[:1600])
                if tags:
                    themes.update(
                        set(
                            k.strip()
                            for k in tags[1].split(",")
                            if re.fullmatch(r"[a-z0-9-]{3,35}", k.strip())
                        )
                    )
    pending = [(d, t) for d, t in review if Path(t).stem.casefold() not in mentions]
    return (
        sorted(notes, reverse=True),
        clips,
        sorted(pending, reverse=True),
        sorted(tasks),
        themes,
        excluded,
    )


def build(config, root, records, errors, health):
    notes, clips, pending, tasks, themes, excluded = inventory(root, config)
    records = latest(records)
    changes = 0
    groups = sorted(set(config["topics"]) | {"Other"})
    feeds = [
        "# Recent work",
        "",
        "These are excerpts from completed sessions. Confirm decisions against the linked project and evidence. Each session shows its latest eligible result. Older results remain in the local source.",
    ]
    index = [
        "# Recent notes",
        "",
        "Newest file edits first. Use the project overview to check what still applies.",
        "",
    ]
    for group in groups:
        if not re.fullmatch(r"[A-Za-z0-9 -]{1,48}", group):
            raise ValueError("unsafe topic")
        items = [r for r in records if r["group"] == group]
        links = [f"- {d} · {link(a)}" for d, a, g in notes if g == group]
        if links:
            index.extend(["## " + group, "", *links, ""])
        feed = []
        seen = set()
        for row in items:
            summary = " ".join(row["lines"])
            if summary in seen:
                continue
            seen.add(summary)
            feed.append(
                f"- {row['stamp'][:10]} · {summary}\n  Source · {row['source']} `{row['session']}`"
            )
        if feed:
            feeds.extend(["", "## " + group, "", *feed[:30]])
        if group in config["hubs"]:
            content = [
                "## Recently edited notes",
                "",
                *(links[:6] or ["No recent edits."]),
                "",
                "## Latest session evidence",
                "",
                "Treat excerpts as leads until checked against the source.",
                "",
                *(feed[:2] or ["No eligible results yet."]),
            ]
            changes += publish(
                root, config["hubs"][group], "\n".join(content), errors, hub=True
            )
    inbox = [
        "# Review queue",
        "",
        "This page is generated. Make decisions in the project overview. File links do not certify that a source has been understood.",
        "",
        "## Recent raw notes without a clear wiki reference",
        "",
    ]
    inbox.extend([f"- {d} · {link(a)}" for d, a in pending] or ["None found."])
    inbox.extend(
        [
            "",
            "## Open checklists in recent summaries",
            "",
            *["- " + link(a) for a in tasks],
        ]
    )
    inbox.extend(
        [
            "",
            "## Recurring topics to review",
            "",
            *[
                "- " + tag + " · " + str(num) + " project notes"
                for tag, num in themes.most_common()
                if num >= 3
            ],
        ]
    )
    clip_page = [
        "# Clippings",
        "",
        "Grouped by purpose. Preserve the original and add a takeaway only when it affects a decision.",
    ]
    for title, rows in sorted(clips.items()):
        clip_page.extend(["", "## " + title + " · " + str(len(rows)), ""])
        clip_page.extend(
            f"- {day} · {link(rel)}" for day, rel in sorted(rows, reverse=True)
        )
    for name, lines in [
        ("Recent work", feeds),
        ("Recent notes", index),
        ("Review queue", inbox),
        ("Clippings by purpose", clip_page),
    ]:
        changes += publish(
            root, MANAGED + name + ".md", "\n".join(lines).strip(), errors
        )
    checks = config.get("checks", [])
    passed = missing = 0
    if checks:
        pages = {f.relative_to(root).as_posix() for f in markdown_files(root)}
        pages.add(MANAGED + "Capture status.md")
        passed, missing = check_routes(root, pages, checks, ANCHOR)
        health.append(
            f"- Recall checks · {passed}/{len(checks)} target pages reachable with expected evidence. {missing} unresolved or ambiguous monitored links."
        )
        if missing or passed != len(checks):
            errors.append("Check current project links and evidence in the index.")
    minutes = int(config.get("interval_minutes", 15))
    stats = dict(
        interval_minutes=minutes,
        notes=len(notes),
        clips=sum(map(len, clips.values())),
        pending=len(pending),
        passed=passed,
        checks=len(checks),
        missing=missing,
    )
    status = [
        "# Capture status",
        "",
        f"Local maintenance is scheduled every {minutes} minutes. This page changes when the results change.",
        "",
        "## Health",
        "",
        *health,
        "",
        f"- {len(records)} sessions with eligible outcomes since {config['since']}.",
        f"- {len(notes)} recent notes · {sum(map(len, clips.values()))} indexed clippings · {len(pending)} raw notes to review.",
        f"- {excluded} additional notes withheld by the private-content filter. Older imports and raw session folders are excluded by default.",
        "",
        "## Exceptions",
        "",
        *(
            ["- " + v for v in errors[:15]]
            or ["No processing errors at the last completed check."]
        ),
    ]
    changes += publish(root, MANAGED + "Capture status.md", "\n".join(status), errors)
    return changes, stats


def digest_file(file):
    import hashlib

    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def backup(cfg, state, now):
    if "backup" not in cfg:
        return ["- No scheduled backup configured."]
    spec = cfg["backup"]
    file = state / "backup.json"
    last = json.loads(file.read_text()) if file.exists() else {}
    if now.timestamp() - last.get("time", 0) >= 86400:
        env = dict(
            os.environ,
            RESTIC_REPOSITORY=spec["repo"],
            RESTIC_PASSWORD_COMMAND=spec["key"],
            RESTIC_CACHE_DIR=str(state / "cache"),
            GOMAXPROCS="2",
        )
        if (
            digest_file(path(spec["binary"])) != spec["sha256"]
            or not (path(spec["repo"]) / "config").is_file()
        ):
            raise ValueError("backup repository missing")

        def run(*args):
            return subprocess.run(
                [spec["binary"], *args],
                env=env,
                capture_output=True,
                check=True,
                timeout=600,
            ).stdout

        result = json.loads(
            run(
                "backup", str(path(cfg["vault"])), "--tag", "daily", "--json"
            ).splitlines()[-1]
        )
        run("check", "--read-data")
        last = dict(
            time=now.timestamp(),
            date=now.date().isoformat(),
            snapshot=result["snapshot_id"][:8],
        )
        write(file, json.dumps(last), file.read_text() if file.exists() else None)
    return [f"- Encrypted backup checked · {last['date']} · `{last['snapshot']}`"]


def run(config):
    if not 1 <= int(config.get("interval_minutes", 15)) <= 1440:
        raise ValueError("invalid interval")
    root = path(config["vault"])
    if not (root / ANCHOR).is_file() or (root / ANCHOR).resolve() != root / ANCHOR:
        raise ValueError("verify vault location")
    state = path(config["state"])
    if state.is_relative_to(root):
        raise ValueError("state must stay outside the vault")
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (state / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        now = dt.datetime.now().astimezone()
        errors = []
        try:
            health = backup(config, state, now)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            errors.append("Backup needs attention / " + type(exc).__name__)
            health = ["- Backup verification failed. Retry pending."]
        file = state / "sessions.json"
        previous = file.read_text() if file.exists() else None
        cache = collect(config, json.loads(previous or "{}"), errors)
        for key in config["inputs"]:
            recent = max(
                (r["stamp"][:10] for r in latest(cache) if r["source"] == key),
                default="none",
            )
            health.append(f"- Latest eligible {key} result · {recent}")
        changes, stats = build(
            config, root, cache, errors, health + config.get("health", [])
        )
        write(file, json.dumps(cache, sort_keys=True), previous)
        report = dict(
            **stats,
            at=now.isoformat(),
            files=len(cache),
            sessions=len(latest(cache)),
            changed=changes,
            errors=errors,
        )
        status = state / "status.json"
        write(
            status, json.dumps(report), status.read_text() if status.exists() else None
        )
        return report


if __name__ == "__main__":
    os.umask(0o077)
    try:
        report = run(json.loads(Path(sys.argv[1]).read_text()))
        print(json.dumps(report))
        sys.exit(bool(report["errors"]))
    except Exception as exc:
        print("Maintenance stopped / " + type(exc).__name__, file=sys.stderr)
        sys.exit(2)
