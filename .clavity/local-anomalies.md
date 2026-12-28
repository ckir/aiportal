# Untriaged anomalies

- [defect] a run of the CLI from any checkout uses the live database: AIPORTAL_DB_FILE in /etc/aiportal/settings.toml wins over a temporary AIPORTAL_DATA_DIR, and open_db upgrades the schema without asking * src/aiportal/settings.py:122 * on 2026-12-28 13:51 a review script raised the live database to schema 5 and the site answered 503 until 14:39
