"""Entry point: run the bundled Native AOT api2skill binary with the same arguments."""

import os
import subprocess
import sys
from pathlib import Path


def _binary() -> Path:
    name = "api2skill.exe" if os.name == "nt" else "api2skill"
    # templates/ sits next to the binary; the tool finds it via AppContext.BaseDirectory.
    return Path(__file__).resolve().parent / "bin" / name


def main() -> None:
    exe = _binary()
    if not exe.is_file():
        sys.exit(f"api2skill: bundled binary not found at {exe}. Reinstall the package.")
    args = [str(exe), *sys.argv[1:]]
    if os.name == "nt":
        # Windows has no exec(); forward the child's exit code instead.
        try:
            sys.exit(subprocess.call(args))
        except KeyboardInterrupt:
            sys.exit(130)
    os.execv(args[0], args)


if __name__ == "__main__":
    main()
