"""Allow running the package via `python -m modern_csv`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
