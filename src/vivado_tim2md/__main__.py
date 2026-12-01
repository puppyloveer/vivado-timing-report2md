"""Allow ``python -m vivado_tim2md``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
