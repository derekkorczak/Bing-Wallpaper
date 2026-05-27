"""Logging setup for bingwall."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from bingwall import paths

_LOGGER_NAME = "bingwall"
_CONFIGURED = False


def get_logger() -> logging.Logger:
    return logging.getLogger(_LOGGER_NAME)


def setup_logging(verbose: bool = False, log_path: Optional[Path] = None) -> logging.Logger:
    """Configure the bingwall logger.

    Adds a rotating file handler always; adds a stream handler when stdout is
    attached to a TTY or when `verbose` is set.
    """
    global _CONFIGURED
    logger = logging.getLogger(_LOGGER_NAME)
    if _CONFIGURED:
        return logger

    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.propagate = False

    fmt = logging.Formatter(
        fmt="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )

    target = log_path or paths.log_file()
    try:
        paths.ensure_dir(target.parent)
        file_handler = RotatingFileHandler(
            target, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        file_handler.setLevel(logging.DEBUG)
        logger.addHandler(file_handler)
    except OSError:
        # If the log file cannot be opened, continue with stdout only.
        pass

    if verbose or sys.stdout.isatty():
        stream = logging.StreamHandler(sys.stdout)
        stream.setFormatter(fmt)
        stream.setLevel(logging.DEBUG if verbose else logging.INFO)
        logger.addHandler(stream)

    _CONFIGURED = True
    return logger
