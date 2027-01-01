"""Minimal redacted local logger.

Logs only operational metadata (event type, error codes, engine status, timings).
Never logs raw personal metadata values or file contents by default.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from metadata_cleaner.utils.resources import resolve_portable_paths


def setup_logging(log_dir: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger("metadata_cleaner")
    if logger.handlers:
        return logger

    logger.setLevel(level)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if log_dir is None:
        paths = resolve_portable_paths()
        log_dir = paths.data_dir / "logs"

    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(
            log_dir / "app.log",
            maxBytes=1_048_576,
            backupCount=2,
            encoding="utf-8",
        )
        fh.setFormatter(formatter)
        logger.addHandler(fh)
    except OSError:
        sh = logging.StreamHandler()
        sh.setFormatter(formatter)
        logger.addHandler(sh)

    return logger


def get_logger(name: str = "metadata_cleaner") -> logging.Logger:
    return logging.getLogger(name)
