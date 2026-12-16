# Banira

- `frontend/` contains the Vue teacher and student workbench. Feature views use `ui/components/` and the typed controller. See [Claude handoff](docs/claude-handoff.md) for Miuix and Konsta UI ownership.
- `backend/` contains the Flask API, SQLite models and migrations. `sdk/` builds the browser SDK for the independent resource service.
- Run the verification commands in [README.md](README.md). Browser and backend tests use temporary databases and fictional accounts.
- After changing an API route or response, update the contract in `scripts/openapi.py` and regenerate `specifications/openapi.json`.
- SQLite is the only supported database. All future application code, migrations, queries, tests, deployment tools, backups, images, offline packages, CI and user guides must target SQLite only. Do not add external database drivers, connection options, service variants or alternate SQL dialects. Keep signed historical evidence intact. Reject incompatible instances without modifying their data. Run `python3 -m unittest discover -s scripts/security` with each change.
