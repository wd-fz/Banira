import json
from datetime import timedelta
from sqlalchemy import and_, or_, select
from banira import create_app
from banira.common import now
from banira.models import Assignment, BackgroundJob, LiveQuiz, db
with create_app().app_context():
    stamp = now()
    pending = select(BackgroundJob.id).where(or_(
        BackgroundJob.state == "RUNNING",
        and_(BackgroundJob.state == "QUEUED", BackgroundJob.kind == "judge", BackgroundJob.available_at <= stamp),
    ))
    queries = {
        "classroom": select(LiveQuiz.id).where(LiveQuiz.state.in_(("LOBBY", "ACTIVE"))),
        "deadline": select(Assignment.id).where(Assignment.deadline_at.between(stamp, stamp + timedelta(minutes=15))),
        "jobs": pending,
    }
    print(json.dumps({name: bool(db.session.scalar(query.limit(1))) for name, query in queries.items()}))
