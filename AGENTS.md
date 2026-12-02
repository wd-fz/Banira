# Banira

- `frontend/` contains the Vue teacher and student workbench. Feature views use `ui/components/` and the typed controller. See [Claude handoff](docs/claude-handoff.md) for Miuix and Konsta UI ownership.
- `backend/` contains the Flask API, SQLite models and migrations. `sdk/` builds the browser SDK for the independent resource service.
- Run the verification commands in [README.md](README.md). Browser and backend tests use temporary databases and fictional accounts.
- After changing an API route or response, update the contract in `scripts/openapi.py` and regenerate `specifications/openapi.json`.
