"""One UTF-8 logger writing to debug.log next to the exe/script."""
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from config import BASE_DIR

LOG_FILE = os.path.join(BASE_DIR, "debug.log")

logger = logging.getLogger("automation_pro")
if not logger.handlers:
    try:
        _h = RotatingFileHandler(LOG_FILE, maxBytes=512_000, backupCount=1,
                                 encoding="utf-8", delay=True)
        _h.setFormatter(logging.Formatter(
            "[%(asctime)s] %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
        logger.addHandler(_h)
    except OSError:
        logger.addHandler(logging.NullHandler())
    logger.setLevel(logging.INFO)
    logger.propagate = False


def log(msg, *args):
    logger.info(msg, *args)


def log_error(msg, *args):
    """Log at ERROR level, with the traceback if called inside an except block."""
    logger.error(msg, *args, exc_info=sys.exc_info()[0] is not None)
