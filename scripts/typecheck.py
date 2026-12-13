"""Type-check the whole package with the strict configuration (or just the fast core with --core)."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKED_MODULES = (
    "routing/converters.py",
    "routing/execution.py",
    "routing/parameters.py",
    "routing/route.py",
    "routing/router.py",
    "dependency_injection/resolver.py",
    "tasks/signals.py",
    "tasks/worker.py",
    "http/body.py",
    "http/serialization.py",
    "security/jwt.py",
    "application/context.py",
    "logging/context.py",
    "tasks/context.py",
    "dependency_injection/scope.py",
    "admin/security.py",
    "integrations/studio/__init__.py",
)


def main() -> int:
    """Type-check the package without suppressing errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--core", action="store_true", help="Check only the core modules listed above (faster)."
    )
    parser.add_argument(
        "--full", action="store_true", help="Deprecated alias: the whole package is the default."
    )
    args = parser.parse_args()
    command = [sys.executable, "-m", "mypy", "--config-file", "mypy.ini", "--no-incremental"]
    if args.core and not args.full:
        command.extend(["--follow-imports=skip", *(f"src/flaxon/{name}" for name in CHECKED_MODULES)])
    else:
        command.append("src/flaxon")
    # All arguments come from the fixed module list or the --core/--full flags.
    return subprocess.run(command, cwd=ROOT, check=False).returncode  # noqa: S603


if __name__ == "__main__":
    raise SystemExit(main())
