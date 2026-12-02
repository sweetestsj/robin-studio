"""Allow running the vault worker via `python -m worker`."""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
