"""Compatibility entry: v2 protocol supersedes the v1 perfect-score gate."""
from evaluate_v2 import main
if __name__ == "__main__":
    raise SystemExit(main())
