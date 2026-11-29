"""Structured logging helpers and credential redaction for the GridGuard data platform."""

from __future__ import annotations

import logging
import re
import sys
import traceback
from pathlib import Path
from typing import Any

_URL_CREDENTIALS_RE = re.compile(
    r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:/\s@]+:)([^\s]+)(@)"
)
_KV_SECRET_RE = re.compile(
    r"(?i)\b(postgres_password|db_password|password|passwd|secret|api_key|token)\s*([=:])\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s'\";\r\n][^\";\r\n]*?(?=\s+[A-Za-z0-9_]+\s*[=:]|[;,\r\n]|$)))"
)
_SENSITIVE_DICT_KEYS = frozenset({
    "password", "postgres_password", "db_password", "passwd", "secret", "api_key", "token",
})


def redact_secrets(text: str) -> str:
    """Mask passwords in database URLs and key-value credential pairs (including quoted values with spaces)."""
    if not text:
        return text
    masked = _URL_CREDENTIALS_RE.sub(r"\1***\3", text)

    def _kv_repl(m: re.Match[str]) -> str:
        key, sep = m.group(1), m.group(2)
        if m.group(3) is not None:
            return f'{key}{sep}"***"'
        if m.group(4) is not None:
            return f"{key}{sep}'***'"
        return f"{key}{sep}***"

    return _KV_SECRET_RE.sub(_kv_repl, masked)


def redact_data(value: Any) -> Any:
    """Recursively redact credential strings inside dicts, lists, and tuples."""
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        redacted: dict[Any, Any] = {}
        for k, v in value.items():
            if isinstance(k, str) and k.lower() in _SENSITIVE_DICT_KEYS and v is not None and v != "":
                redacted[k] = "***"
            else:
                redacted[k] = redact_data(v)
        return redacted
    if isinstance(value, list):
        return [redact_data(v) for v in value]
    if isinstance(value, tuple):
        return tuple(redact_data(v) for v in value)
    return value


def format_sanitized_exception(exc: BaseException) -> str:
    """Return a single-line exception description with any embedded credentials masked."""
    return f"{type(exc).__name__}: {redact_secrets(str(exc))}"


class SecretRedactingFilter(logging.Filter):
    """Logging filter that strips credentials from args and tracebacks before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args:
            if isinstance(record.args, dict):
                record.args = redact_data(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(redact_data(a) for a in record.args)
            else:
                record.args = redact_data(record.args)
        if record.exc_info and isinstance(record.exc_info, tuple) and len(record.exc_info) == 3:
            tb_text = "".join(traceback.format_exception(*record.exc_info)).rstrip("\n")
            record.exc_text = redact_secrets(tb_text)
            record.exc_info = None
        elif isinstance(record.exc_text, str):
            record.exc_text = redact_secrets(record.exc_text)
        return True


class RedactingFormatter(logging.Formatter):
    """Formatter that applies ``redact_secrets`` to the final formatted log line."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record))


def get_logger(name: str, log_file: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    """Create or return a structured logger writing to stdout and optionally ``log_file``."""
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False

    redactor = SecretRedactingFilter()
    formatter = RedactingFormatter(
        fmt="%(asctime)s | level=%(levelname)s | logger=%(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )

    if not logger.handlers:
        logger.addFilter(redactor)
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setLevel(level)
        stream_handler.setFormatter(formatter)
        stream_handler.addFilter(redactor)
        logger.addHandler(stream_handler)

    if log_file is not None:
        target = log_file.resolve()
        existing_files = [h for h in logger.handlers if isinstance(h, logging.FileHandler)]
        same_target = any(Path(h.baseFilename).resolve() == target for h in existing_files)
        if not same_target:
            for old_fh in existing_files:
                logger.removeHandler(old_fh)
                old_fh.close()
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            file_handler.addFilter(redactor)
            logger.addHandler(file_handler)

    return logger
