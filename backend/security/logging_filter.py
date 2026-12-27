"""Redacted structured logging filter to prevent credential or token leakage."""

from __future__ import annotations

import logging
import re

SECRET_PATTERNS = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r'("?(?:password|refresh_token|access_token|secret|api_key|sig)"?\s*[:=]\s*"?)[^"\s,&]+', re.IGNORECASE), r"\1[REDACTED]"),
]


class RedactingFilter(logging.Filter):
    """Mask bearer tokens, passwords, and signed query strings in logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for pattern, replacement in SECRET_PATTERNS:
            msg = pattern.sub(replacement, msg)
        record.msg = msg
        record.args = ()
        return True


def configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
    redactor = RedactingFilter()
    for handler in root.handlers:
        handler.addFilter(redactor)
