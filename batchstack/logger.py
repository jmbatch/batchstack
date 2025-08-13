import logging
from logging.handlers import RotatingFileHandler
import sys
import os
from typing import Optional

def setup_logger(
    name: str = "batchstack",
    log_file: Optional[str] = None,
    level: int = logging.INFO,
    to_console: bool = True,
    max_bytes: int = 5 * 1024 * 1024,  # 5MB
    backup_count: int = 3,
    reset: bool = False,
) -> logging.Logger:
    """
    Create or retrieve a named logger with optional rotating file and console handlers.
    Prevents duplicate handlers unless reset=True.
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False

    if reset:
        for h in list(logger.handlers):
            logger.removeHandler(h)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # File handler (avoid duplicates)
    if log_file:
        abs_file = os.path.abspath(log_file)
        has_file = any(
            isinstance(h, RotatingFileHandler) and getattr(h, "baseFilename", None) == abs_file
            for h in logger.handlers
        )
        if not has_file:
            file_handler = RotatingFileHandler(abs_file, maxBytes=max_bytes, backupCount=backup_count)
            file_handler.setFormatter(formatter)
            file_handler.setLevel(level)
            logger.addHandler(file_handler)

    # Console handler (avoid duplicates)
    if to_console:
        has_console = any(
            isinstance(h, logging.StreamHandler) and getattr(h, "stream", None) is sys.stdout
            for h in logger.handlers
        )
        if not has_console:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setFormatter(formatter)
            console_handler.setLevel(level)
            logger.addHandler(console_handler)

    return logger
