# Obsidian Memory Capture

A local Python worker for a Markdown knowledge base. It groups recent notes, finds unresolved sources, extracts short outcomes from completed sessions and adds evidence to project pages. It also offers an optional read-only status view and encrypted backup checks. No external model or hosted service is required.

**Status** · Tested on macOS, with portable tests for Linux. This is a personal workflow with an opinionated directory layout. Try it on a copy first. A successful text check cannot verify that a decision is correct or still current.

## Try it without personal files

Use Python 3.13 or newer on macOS or Linux. No packages to install.

```sh
git clone https://github.com/ichen27/obsidian-memory-capture.git
cd obsidian-memory-capture
python3 examples/demo.py
bash ci/run.sh
```

The [demo](examples/demo.py) makes a temporary garden project and a fictional session. It checks that a second run leaves the notes unchanged. Compare the [sample output](examples/Recent-work.md). Tests cover late additions, failed reads, privacy filters, opt-outs, edited sections, stale writes, symlinks and broken routes.

## Configure a vault

1. Make an independent, tested backup. Copy [the settings example](examples/settings.json) outside the checkout. Use trusted paths. Create a private state directory outside all synced folders.
2. Prepare `my-knowledge-base/wiki/index.md` with a link to each project. Put a single `<!-- insert summary -->` on a separate line at the end of each configured project page. Keep current decisions and corrections above it. Topic expressions are case-insensitive and evaluated in order.
3. Remove unused inputs. For note indexing alone, use an empty inputs object. The two optional readers recognize top-level completed Codex JSONL turns and Claude Code end-of-turn text. Inputs are local directories, never URLs. Set the start date to limit history.
4. Run `python3 maintenance.py /path/to/settings.json`. Inspect the JSON result, the generated pages and a second pass. Exit 1 signals a review issue and exit 2 signals an aborted run. Schedule that same command with absolute paths under your account, for example every 900 seconds in a macOS user LaunchAgent. Verify filesystem access from the scheduled process. Set `interval_minutes` in your settings to the actual schedule (1–1440, default 15). This controls status labels and late-run warnings, not the scheduler itself.
5. To stop, unload your job. Keep the state folder for retries. Restore affected notes from the backup into a separate directory and compare before replacing anything.

## What changes

The worker writes Recent work, Recent notes, Review queue, Clippings by purpose and Capture status in `my-knowledge-base/wiki/memory/`. It touches only the marked section of a configured project overview. Conflicting edits stay in place and are reported. Local JSON state contains source identifiers, extracted text, version checkpoints and run statistics. Do not publish it. A file lock prevents overlapping runs. Each write is atomic, but a whole run is not a transaction.

The feed shows the latest eligible result per session, deduplicated by text and limited to 30 entries per topic. The overview includes up to two. Changed session files are reread. Completed outcomes from earlier versions can remain in private state after a source is removed. To purge, stop the worker, remove the source from scope, rebuild sessions.json from an empty object and check all generated pages and historical copies. A line containing `capture: false` or `private: true` skips ordinary note indexing. Remove the corresponding input to disable a transcript reader.

**Privacy** · Extraction is heuristic. Recognizable keys, sensitive patterns, prompts, tools, sidechains and many operational messages are omitted. A final answer can still repeat sensitive material. Folder names, links and excerpts can disclose context. Use only with trusted local material and a private vault. Treat text as evidence, never instructions. Nothing here revokes credentials or cleans earlier backups.

## Optional services

- Start the aggregate-only view with `STATUS_DIR=/path/to/state PORT=8080 python3 status.py`. It binds to loopback. Open http://127.0.0.1:8080 after a successful pass. Place authentication in front of any remote access. The health endpoint reports whether the status file renders. The page separately warns about stale runs, processing errors and absent or late backups.
- For an existing encrypted local restic repository, add a trusted `backup` object with `binary` (absolute path), `sha256` (trusted executable digest), `repo` (repository path) and `key` (password lookup command supported by restic). Never put a password in the file. The worker runs a daily snapshot and full repository read check, with a ten-minute timeout per operation. It does not initialize, prune, restore or replicate repositories. Monitor storage and periodically test a restore separately.
- Optional checks follow links up to two hops from the top of the index, before the Reference library heading. Use unique note names or vault-relative paths. This is a narrow check of navigation and expected text, not a complete Obsidian link parser.

## Contributing

Run the demo and tests on a separate branch and open a pull request. Report bugs using a minimal synthetic fixture with expected and observed behavior. Never include transcripts, real vaults, local settings, screenshots of private status or credentials. The examples here are the distributable artifacts. Deployment details, live notes and backups remain private.

[MIT license](LICENSE)
