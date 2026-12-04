"""``python -m yubi_safety``."""

import sys

from yubi_safety.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
