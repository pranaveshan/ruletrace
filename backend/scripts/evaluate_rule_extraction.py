"""CLI wrapper for the synthetic rule-extraction evaluation dataset."""

from __future__ import annotations

import json
import sys

from evals.harness import evaluate


def main() -> int:
    summary = evaluate()
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
