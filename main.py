"""Wrapper entrypoint root yang meneruskan eksekusi ke ``src/main.py``."""

from src.main import main

if __name__ == "__main__":
    raise SystemExit(main())
