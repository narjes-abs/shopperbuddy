"""Take the static offer snapshot: `uv run python scripts/snapshot_deals.py [--dry-run]`."""
import sys

from shopperbuddy.snapshot import main

if __name__ == "__main__":
    sys.exit(main())
