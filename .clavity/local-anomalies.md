# Untriaged anomalies

- [tool] install (uutils coreutils 0.10.0) cannot copy /dev/stdin over a file that exists: "No such file or directory", exit 1; reproduced * n/a * 2026-12-26 * task=whole-branch review of plan D2
- [tool] uv 0.12.21 makes .venv/.lock writable for everyone (666) whatever the umask; /opt/aiportal gets a chmod 644 in Stage A, the newsroom checkout has it still; reproduced * ~/.local/share/aiportal-runtime/newsroom/.venv/.lock * 2026-12-26 * task=whole-branch review of plan D2
