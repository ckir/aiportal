"""How the front desk's server writes to the log.

Its request handler writes no request line and no error line: each of those the server writes by
default starts with the reader's address, and the site stores and logs no address at all. A failure
outside the application is the one thing it records, without the address.
"""

import logging
import sys

from werkzeug.serving import WSGIRequestHandler


def printable(text: str) -> str:
    """`text` without the characters that could break a log line or move a terminal's cursor."""
    return "".join(filter(str.isprintable, text))


def _failed_outside(*_args: object) -> None:
    """In place of the server's `log`: what escapes the application comes here as a traceback with the error's text."""
    kind = sys.exc_info()[0]
    logging.getLogger("aiportal.frontdesk").error(
        "request failed outside the application: %s", "unknown" if kind is None else kind.__name__
    )


class SilentRequestHandler(WSGIRequestHandler):
    """Writes no request or error line: every one of them starts with the reader's address."""

    def setup(self) -> None:
        # Werkzeug writes some failures through the server's `log`, not this handler's.
        self.server.log = _failed_outside
        super().setup()

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        pass

    def log(self, type: str, message: str, *args: object) -> None:
        pass  # `log_error` and `log_message` write through here

    def handle(self) -> None:
        try:
            super().handle()
        except Exception as error:  # noqa: BLE001 - the server must not print it
            # Not let through: the server would print it under the reader's address. No traceback and
            # no text, for either may quote what the reader sent.
            logging.getLogger("aiportal.frontdesk").error(
                "request failed outside the application: %s", type(error).__name__
            )
