# Untriaged anomalies

- [tool] rtk uv run ruff check --output-format concise tests/test_db.py shows 1 finding where rtk bypass shows 4 (the three SIM117 are dropped, exit code unchanged) * tests/test_db.py:344 * 2026-12-26 * task=gate of plan D2 task 1
- [process] served tests start gunicorn from the installed package, so a mutant in a copied tree is not tested unless PYTHONPATH names that copy: the run passes falsely * tests/served.py:40 * 2026-12-26 * task=review of plan D2 task 1
