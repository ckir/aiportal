"""gunicorn's log without anything a request carried.

Several of gunicorn's lines quote the request line, a header, the path or an exception's text. It fails
closed: from a warning up, a line is written only when its template, before formatting, is listed here.
"""

import logging
import sys
import traceback
from pathlib import Path

from gunicorn.glogging import Logger

# Their arguments are process ids, signal names, exit codes, the server's own address and why it stops.
_WITH_ARGUMENTS = frozenset({
    "Unhandled signal: %s",
    "WORKER TIMEOUT (pid:%s)",
    "Worker (pid:%s) was sent %s!",
    "Worker (pid:%s) was sent %s! Perhaps out of memory?",
    "Worker (pid:%s) exited with code %s.",
    "Connection in use: %s",
    "Invalid address: %s",
    "Can't connect to %s",
    "Shutting down: %s",
    "Reason: %s",
})
_ALONE = frozenset({
    "Exception in worker process",
    "Unhandled exception in main loop",
    "Socket error processing request.",
    "Error handling request",
    "Error handling request (no URI read)",
    "Exception in post_request hook",
    "USR2 signal ignored. Child exists.",
    "USR2 signal ignored. Parent exists.",
})
# Their arguments are the request's method and path.
_QUOTING_THE_PATH = frozenset({"Error handling request %s %s", "Error handling request %s"})
_WITHHELD = "gunicorn reported a problem; its text is withheld"


class _NoBodyText(logging.Filter):
    """For the lines of `gunicorn.http.wsgi`, which does not log through the logger class."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = "gunicorn: a response body was sent where none is allowed"
        record.args = ()
        return True


_NO_BODY_TEXT = _NoBodyText()


def _raised_at() -> str:
    """The type of the exception being handled and where it was raised; never its text."""
    error = sys.exception()
    if error is None or error.__traceback__ is None:
        return ""
    frame = traceback.extract_tb(error.__traceback__)[-1]
    return f" ({type(error).__name__} at {Path(frame.filename).name}:{frame.lineno})"


class QuietLogger(Logger):
    def __init__(self, cfg) -> None:
        super().__init__(cfg)
        logging.getLogger("gunicorn.http.wsgi").addFilter(_NO_BODY_TEXT)  # one instance, so added once

    def _write(self, level: int, msg: object, args: tuple) -> None:
        # What is not a string, such as an exception given as the message, is never looked up or written.
        text = msg if isinstance(msg, str) else ""
        if text in _WITH_ARGUMENTS:
            line = text
        else:
            args = ()
            if text in _ALONE:
                line = text
            elif text in _QUOTING_THE_PATH:
                line = "Error handling request"
            elif text.startswith("Invalid request from ip="):
                line = "Invalid request"
            else:
                line = _WITHHELD
        where = _raised_at()
        # With arguments the line is still to be formatted.
        self.error_log.log(level, line + (where.replace("%", "%%") if args else where), *args)

    # No keyword argument is passed on: `exc_info` would write the traceback and the exception's text.
    def critical(self, msg, *args, **kwargs):
        self._write(logging.CRITICAL, msg, args)

    def error(self, msg, *args, **kwargs):
        self._write(logging.ERROR, msg, args)

    def warning(self, msg, *args, **kwargs):
        self._write(logging.WARNING, msg, args)

    def exception(self, msg, *args, **kwargs):
        self._write(logging.ERROR, msg, args)

    def log(self, lvl, msg, *args, **kwargs):
        if isinstance(lvl, str):
            lvl = self.LOG_LEVELS.get(lvl.lower(), logging.INFO)
        if lvl >= logging.WARNING:
            self._write(lvl, msg, args)
        elif lvl == logging.INFO:
            self.info(msg, *args)

    def debug(self, msg, *args, **kwargs):
        pass

    def access(self, resp, req, environ, request_time):
        pass
