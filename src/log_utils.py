"""Shared logging helper for VoyageStay modules."""

import logging
from pathlib import Path

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def get_logger(name, log_path):
    """Return a configured file logger without attaching duplicate handlers."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    resolved_log = Path(log_path)
    resolved_log.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(resolved_log, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logger.addHandler(file_handler)
    return logger
