import logging
import re

_QUERY_STRING_RE = re.compile(r"\?\S*")


def _strip_query_string(value: object) -> object:
    if isinstance(value, str):
        return _QUERY_STRING_RE.sub("", value)
    return value


class StripQueryStringFilter(logging.Filter):
    """Remove URL query strings from log messages and arguments before propagation."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _strip_query_string(record.msg)
        if isinstance(record.args, dict):
            record.args = {key: _strip_query_string(val) for key, val in record.args.items()}
        elif isinstance(record.args, tuple):
            record.args = tuple(_strip_query_string(val) for val in record.args)
        elif isinstance(record.args, list):
            record.args = [_strip_query_string(val) for val in record.args]
        elif isinstance(record.args, str):
            record.args = _strip_query_string(record.args)
        return True
