# Local vault maintenance

Python 3.13+ and standard library. Work from a feature branch and run bash ci/run.sh with synthetic inputs. Keep data, private paths, backup credentials and active configuration outside this repository. Review changes through a PR and wait for current checks. Never run untrusted code against personal data. Use a separate installed copy for scheduled runs. Keep backup and read-only probes separate from summaries. Preserve all user text outside managed blocks. Fail closed on ambiguous writes.

## Shipping decisions

December 26, 2026. Descriptive name obsidian-memory-capture. Public source under MIT. A private, aggregate-only status page in Limelight Labs OS. No announcements.
