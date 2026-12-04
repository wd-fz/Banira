"""Non-secret settings shared by the admin, drafts, classrooms and optional services."""

from .models import SystemSettings, db

DEFAULTS = {"schoolName": "Banira", "personalDrafts": False, "classroomLimit": 120, "aiEnabled": False}


def current_settings():
    row = db.session.get(SystemSettings, 1)
    return {**DEFAULTS, **(row.values if row else {}), "revision": row.revision if row else 0}
