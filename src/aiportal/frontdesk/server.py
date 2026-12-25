"""How the front desk's server writes to the log.

Its request handler writes no request line and no error line: each of those the server writes by
default starts with the reader's address, and the site stores and logs no address at all. A failure
outside the application is the one thing it records, without the address.
"""

import logging

from werkzeug.serving import WSGIRequestHandler


def printable(text: str) -> str:
    """`text` without the characters that could break a log line or move a terminal's cursor."""
    return "".join(filter(str.isprintable, text))


class SilentRequestHandler(WSGIRequestHandler):
    """Writes no request or error line: every one of them starts with the reader's address."""

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        pass

    def log(self, type: str, message: str, *args: object) -> None:
        pass  # `log_error` and `log_message` write through here

    def handle(self) -> None:
        try:
            super().handle()
        except Exception as error:
            # Not let through: the server would print it under the reader's address. No traceback, and
            # nothing that could break the line, for the text may quote what the reader sent.
            logging.getLogger("aiportal.frontdesk").error(
                "request failed outside the application: %s: %s", type(error).__name__, printable(str(error))
            )
