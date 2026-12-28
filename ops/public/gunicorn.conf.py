"""gunicorn's settings for the front desk. Each line closes something found in the source of gunicorn
27.0.1: read there what a setting does before changing it. A misspelt name is ignored without a word."""

import os

if "PORT" in os.environ:
    raise SystemExit("PORT is set: the front desk listens on a Unix socket only")
if "GUNICORN_CMD_ARGS" in os.environ:  # read after this file, so it would win over every line of it
    raise SystemExit("GUNICORN_CMD_ARGS is set: it would override this file")
# gunicorn's own test (gunicorn/systemd.py): it uses a passed socket only under this process id, and
# would otherwise listen on 127.0.0.1:8000.
if os.environ.get("LISTEN_PID") != str(os.getpid()) or os.environ.get("LISTEN_FDS") != "1":
    _socket = os.environ.get("AIPORTAL_SOCKET", "")
    if not os.path.isabs(_socket):
        raise SystemExit("no socket passed by systemd, and AIPORTAL_SOCKET is not an absolute path")
    bind = [f"unix:{_socket}"]

wsgi_app = "aiportal.frontdesk.wsgi:build_app()"
workers = 1  # the vote rate limiter and the page totals live in this one process
worker_class = "gthread"
# A page is a few short reads; more threads would only queue for the database. A portrait's picture is 138 to 267 KiB
# at 1024 a side, what the painters send, and can reach 1069 KiB at 2048, the largest permitted; Caddy takes it whole
# (response_buffers 4MiB in the Caddyfile), so that a slow reader holds no thread.
threads = 8
worker_connections = 256
keepalive = 5
timeout = 30
graceful_timeout = 30
limit_request_line = 2048
limit_request_fields = 50
limit_request_field_size = 4096
reuse_port = False
preload_app = False
control_socket_disable = True
forwarder_headers = ""
http_parser = "python"
accesslog = None
errorlog = "-"
loglevel = "info"
logger_class = "aiportal.frontdesk.gunicorn_log.QuietLogger"
