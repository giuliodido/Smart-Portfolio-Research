"""Keeps API keys out of exception messages, tracebacks and log records."""
import logging
import re
import sys
import traceback

MASK = "[REDACTED]"
_HEADER = re.compile(r"(?i)((?:x-api-key|x-user-key|ETORO_API_KEY|ETORO_USER_KEY)['\"]?\s*[:=]\s*b?['\"]?)[^'\"\s,;}]+")
_secrets = set()


def register_secret(value):
    # Very short strings would mask unrelated text.
    """Register a value that must be masked in any output."""
    if value and len(value) >= 4:
        _secrets.add(value)


def redact(text):
    """Mask registered secrets and authentication headers in text."""
    text = str(text)
    for secret in sorted(_secrets, key=len, reverse=True):
        text = text.replace(secret, MASK)
    return _HEADER.sub(lambda m: m.group(1) + MASK, text)


class SecretHeaders(dict):
    """Header mapping whose repr never exposes values."""

    def __repr__(self):
        return repr({k: MASK if k.lower() in ("x-api-key", "x-user-key") else v for k, v in self.items()})


def install():
    """Redact every log record and uncaught traceback of the current process."""
    factory = logging.getLogRecordFactory()
    if not getattr(factory, "_redacting", False):
        def redacting_factory(*args, **kwargs):
            record = factory(*args, **kwargs)
            record.msg, record.args = redact(record.getMessage()), ()
            if record.exc_info:
                record.exc_text = redact("".join(traceback.format_exception(*record.exc_info)))
                record.exc_info = None
            return record

        redacting_factory._redacting = True
        logging.setLogRecordFactory(redacting_factory)

    def excepthook(kind, value, tb):
        sys.stderr.write(redact("".join(traceback.format_exception(kind, value, tb))))

    sys.excepthook = excepthook
