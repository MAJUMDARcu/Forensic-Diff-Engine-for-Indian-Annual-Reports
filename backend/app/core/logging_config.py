"""Logging setup for the Forensic Diff Engine."""

import logging


def configure_logging(debug: bool = False) -> logging.Logger:
    """Configure structured console logging and return app logger."""
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    return logging.getLogger("forensic_diff")


logger = configure_logging()
