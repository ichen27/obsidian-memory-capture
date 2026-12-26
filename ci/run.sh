#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -W error -m compileall -q capture.py maintenance.py checks.py status.py tests
python3 -m unittest discover -s tests -v
python3 examples/demo.py | grep -q 'second raised bed'
