#!/usr/bin/env python3
"""Wait until a worker transcript file appears. Usage: wait_transcript.py <transcript> [max_seconds=600]
Prints STARTED and exits 0 when the file exists, or NOT-STARTED and exits 1 after max_seconds.
Replaces a shell sleep loop so the same command works in bash, PowerShell and cmd."""
import sys
import time
from pathlib import Path


def wait(path, max_seconds, step=2.0):
    deadline = time.monotonic() + max_seconds
    while True:
        if path.is_file():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(min(step, max(0.0, deadline - time.monotonic())))


def main(argv):
    if not argv or len(argv) > 2:
        sys.exit(__doc__)
    ok = wait(Path(argv[0]).expanduser(), float(argv[1]) if len(argv) > 1 else 600)
    print("STARTED" if ok else "NOT-STARTED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
