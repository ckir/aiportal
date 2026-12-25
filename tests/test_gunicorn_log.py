"""gunicorn's log lines as written: nothing a request carried is in them."""

import logging

import gunicorn.config
import pytest

from aiportal.frontdesk.gunicorn_log import QuietLogger

MARK = "zq9marker"
WITHHELD = "gunicorn reported a problem; its text is withheld"


class Written(logging.Handler):
    """Each record as a formatter writes it, a traceback included."""

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append((record.levelname, self.format(record)))


@pytest.fixture
def log():
    return QuietLogger(gunicorn.config.Config())


def collect(name):
    handler = Written()
    logging.getLogger(name).addHandler(handler)
    yield handler.lines
    logging.getLogger(name).removeHandler(handler)


@pytest.fixture
def written(log):
    yield from collect("gunicorn.error")


def fail():
    raise RuntimeError(MARK)


WHERE = f" (RuntimeError at test_gunicorn_log.py:{fail.__code__.co_firstlineno + 1})"

LEVELS = [("warning", "WARNING"), ("error", "ERROR"), ("exception", "ERROR"), ("critical", "CRITICAL")]


@pytest.mark.parametrize("template", [
    "Unhandled signal: %s", "WORKER TIMEOUT (pid:%s)", "Worker (pid:%s) was sent %s!",
    "Worker (pid:%s) was sent %s! Perhaps out of memory?", "Worker (pid:%s) exited with code %s.",
    "Connection in use: %s", "Invalid address: %s", "Can't connect to %s", "Shutting down: %s", "Reason: %s",
])
def test_a_listed_template_is_written_with_its_arguments(log, written, template):
    arguments = (17, "SIGSEGV")[: template.count("%s")]
    log.error(template, *arguments)
    assert written == [("ERROR", template % arguments)]


@pytest.mark.parametrize("template", [
    "Exception in worker process", "Unhandled exception in main loop", "Socket error processing request.",
    "Error handling request", "Error handling request (no URI read)", "Exception in post_request hook",
    "USR2 signal ignored. Child exists.", "USR2 signal ignored. Parent exists.",
])
def test_a_listed_line_is_written_without_arguments(log, written, template):
    log.warning(template, MARK)
    assert written == [("WARNING", template)]


@pytest.mark.parametrize("message, arguments, line", [
    ("Error handling request %s %s", ("GET", f"/{MARK}"), "Error handling request"),
    ("Error handling request %s", (f"/{MARK}",), "Error handling request"),
    (f"Invalid request from ip=: Invalid Method '{MARK}'", (), "Invalid request"),
    (f"connection to {MARK} failed", (), WITHHELD),
    ("Another line: %s", (MARK,), WITHHELD),
    (RuntimeError(MARK), (), WITHHELD),
    ([MARK], (), WITHHELD),
])
def test_every_other_line_quotes_nothing(log, written, message, arguments, line):
    log.warning(message, *arguments)
    assert written == [("WARNING", line)]


@pytest.mark.parametrize("method, level", LEVELS)
def test_each_method_keeps_its_level_and_passes_on_no_traceback(log, written, method, level):
    getattr(log, method)(f"text {MARK}", exc_info=True, stack_info=True)
    assert written == [(level, WITHHELD)]


@pytest.mark.parametrize("method, level", LEVELS)
@pytest.mark.parametrize("message, arguments, line", [
    ("Reason: %s", ("gone",), "Reason: gone"),
    ("Error handling request", (), "Error handling request"),
    ("Error handling request %s", (MARK,), "Error handling request"),
    (f"Invalid request from ip=: {MARK}", (), "Invalid request"),
    (f"text {MARK}", (), WITHHELD),
])
def test_a_handled_exception_is_named_by_type_and_place(log, written, method, level, message, arguments, line):
    try:
        fail()
    except RuntimeError:
        getattr(log, method)(message, *arguments, exc_info=True)
    assert written == [(level, line + WHERE)]


@pytest.mark.parametrize("level, name", [
    (logging.WARNING, "WARNING"), (logging.ERROR, "ERROR"), (logging.CRITICAL, "CRITICAL"),
    ("warning", "WARNING"), ("error", "ERROR"), ("critical", "CRITICAL"),
])
def test_log_from_warning_up_quotes_nothing(log, written, level, name):
    log.log(level, f"text %s {MARK}", MARK, exc_info=True)
    assert written == [(name, WITHHELD)]


@pytest.mark.parametrize("level", [logging.INFO, "info"])
def test_log_at_info_is_written(log, written, level):
    try:
        fail()
    except RuntimeError:
        log.log(level, "Listening at: %s", "a socket", exc_info=True)
    log.info("Using worker: %s", "gthread")
    assert written == [("INFO", "Listening at: a socket"), ("INFO", "Using worker: gthread")]


@pytest.mark.parametrize("level", [logging.DEBUG, "debug", 15, logging.NOTSET])
def test_nothing_is_written_below_info_or_between_it_and_warning(log, written, level):
    log.error_log.setLevel(logging.DEBUG)  # so that it is the class that keeps the line out
    log.log(level, MARK)
    log.debug(MARK)
    log.access(None, None, {}, None)
    assert written == []


def test_a_body_that_may_not_be_sent_is_not_quoted(log):
    QuietLogger(gunicorn.config.Config())  # the filter is added once, however many loggers are made
    assert len(logging.getLogger("gunicorn.http.wsgi").filters) == 1
    for written in collect("gunicorn.http.wsgi"):
        logging.getLogger("gunicorn.http.wsgi").warning("%s bytes for %s", 7, MARK)
        assert written == [("WARNING", "gunicorn: a response body was sent where none is allowed")]
