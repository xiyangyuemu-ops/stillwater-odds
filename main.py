"""Stillwater Odds sandbox entrypoint (predicted-predictions-week-01).

The live strategy runs outside the sandbox (see bot.py); this entrypoint
has exactly one job: hand the committed PREDICTED.json declaration to the
grader unchanged. It reads the raw bytes from the bot directory and writes
them verbatim into the output directory, so the declaration the sandbox
sees is byte-identical to the one in the repository. Any failure is
reported on stderr and exits non-zero rather than emitting a partial or
rewritten file.
"""

import json
import os
import sys
from pathlib import Path

DECLARATION_NAME = "PREDICTED.json"


def _directory_from_env(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable, "").strip()
    return Path(value) if value else Path(fallback)


def publish_declaration() -> int:
    source = _directory_from_env("MAKEFUN_BOT_DIR", "/bot") / DECLARATION_NAME
    target_dir = _directory_from_env("MAKEFUN_OUTPUT_DIR", "/output")
    target = target_dir / DECLARATION_NAME
    if not source.is_file():
        print(f"stillwater-odds: declaration missing: {source}", file=sys.stderr)
        return 1
    try:
        payload = source.read_bytes()
        # Refuse to publish a declaration that is not valid JSON; the raw
        # bytes are still written unchanged once this check passes.
        json.loads(payload.decode("utf-8"))
        target_dir.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        if target.read_bytes() != payload:
            print(f"stillwater-odds: written declaration differs: {target}",
                  file=sys.stderr)
            return 1
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"stillwater-odds: cannot publish {source} -> {target}: {exc}",
              file=sys.stderr)
        return 1
    return 0


def main() -> int:
    return publish_declaration()


if __name__ == "__main__":
    raise SystemExit(main())
