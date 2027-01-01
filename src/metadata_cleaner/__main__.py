"""Application entry point: launches GUI by default or CLI when flags are passed."""

from __future__ import annotations

import sys

from metadata_cleaner.core.paths import cleanup_orphan_staging_dirs
from metadata_cleaner.utils.logging import setup_logging


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    setup_logging()
    cleanup_orphan_staging_dirs()

    cli_flags = {"--self-test", "--scan", "--clean", "--version", "-h", "--help"}
    if any(a in cli_flags for a in args):
        from metadata_cleaner.cli import main_cli

        return main_cli(args)

    from metadata_cleaner.ui.main_window import launch_gui

    return launch_gui()


if __name__ == "__main__":
    raise SystemExit(main())
