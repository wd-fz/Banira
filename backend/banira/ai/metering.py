"""Count reservations and upstream calls separately. Never record model content here."""

from datetime import timedelta
from decimal import Decimal

from flask import request
from sqlalchemy import case, delete, func, select

from ..common import ApiError, now, write
from ..jobs import JobError, enqueue
from ..models import AiMeter, AiUsage, db

METER_DAYS = 62


def open_meter(identity, config, feature, owner_id=None):
    profile = config["profile"]
    stamp = now()
    day = stamp.date().isoformat()
    if owner_id:
        month, daily = db.session.execute(select(
            func.count(), func.count().filter(AiMeter.day == day, AiMeter.owner_id == owner_id),
        ).where(AiMeter.profile_id == profile["id"], AiMeter.day >= day[:7] + "-01",
                AiMeter.feature != "test")).one()
        if daily >= profile["dailyPerUser"] or month >= profile["monthlyRequests"]:
            raise ApiError(429, "AI_MODEL_QUOTA", "当前模型的个人日额度或全校月额度已用完。")
    # One deduplicated cleanup per UTC day, even if the school stops using AI.
    remove_at = stamp.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=METER_DAYS + 1)
    enqueue("ai_expiry", remove_at.strftime("%Y-%m-%dT%H"), {}, available_at=remove_at)
    db.session.add(AiMeter(
        id=identity, day=day, owner_id=owner_id, profile_id=profile["id"],
        model=config["AI_MODEL"] or "configured", feature=feature, state="PENDING", currency=profile["currency"],
    ))


def close_meter(identity, state):
    if row := db.session.get(AiMeter, identity):
        row.state = state


def cleanup(threshold):
    cutoff = (threshold - timedelta(days=METER_DAYS)).date().isoformat()
    db.session.execute(delete(AiMeter).where(AiMeter.day < cutoff))
    db.session.execute(delete(AiUsage).where(AiUsage.day < cutoff))


class Metered:
    def __init__(self, source, identity, config):
        self.source = source
        self.identity = identity
        self.prices = config["profile"]

    @write
    def start(self, moderation):
        row = db.session.get(AiMeter, self.identity)
        if row is None or row.state != "PENDING":
            raise JobError("AI_DISABLED", retryable=False)
        if moderation:
            row.moderation += 1
        else:
            row.calls += 1
            row.unmetered += 1

    @write
    def record(self, result):
        row = db.session.get(AiMeter, self.identity)
        if row:
            row.input_tokens += result.input_tokens
            row.output_tokens += result.output_tokens
            if result.metered and self.prices["inputPrice"] is not None:
                row.unmetered -= 1
                charge = (Decimal(str(self.prices["inputPrice"])) * result.input_tokens
                          + Decimal(str(self.prices["outputPrice"])) * result.output_tokens)
                row.cost += float(charge / 1_000_000)

    def complete(self, system, content, *, structured):
        self.start(False)
        db.session.remove()
        result = self.source.complete(system, content, structured=structured)
        self.record(result)
        return result

    def flagged(self, text):
        self.start(True)
        db.session.remove()
        return self.source.flagged(text)


def statistics():
    today = now().date()
    start = today.replace(day=1)
    if request.args.get("month") == "previous":
        start = (start - timedelta(days=1)).replace(day=1)
    month = start.isoformat()[:7]
    columns = (
        func.count().label("requests"),
        *(func.sum(case((AiMeter.state == state, 1), else_=0)).label(state.lower())
          for state in ("SUCCEEDED", "FAILED", "CANCELLED", "PENDING")),
        func.sum(AiMeter.calls).label("calls"), func.sum(AiMeter.moderation).label("moderation"),
        func.sum(AiMeter.input_tokens).label("inputTokens"), func.sum(AiMeter.output_tokens).label("outputTokens"),
        func.sum(AiMeter.unmetered).label("unmetered"), func.sum(AiMeter.cost).label("cost"),
    )
    dimensions = (AiMeter.profile_id.label("profileId"), AiMeter.model, AiMeter.feature, AiMeter.currency)
    query = select(*dimensions, *columns).where(AiMeter.day.startswith(month)).group_by(*dimensions)
    rows = [dict(row) for row in db.session.execute(query.order_by(*dimensions)).mappings()]
    days = select(AiMeter.day, *columns[:-1]).where(AiMeter.day.startswith(month)).group_by(AiMeter.day)
    return {
        "month": month, "rows": rows,
        "days": [dict(row) for row in db.session.execute(days.order_by(AiMeter.day.desc())).mappings()],
        "schoolRequests": db.session.scalar(select(func.coalesce(func.sum(AiUsage.requests), 0))
                                             .where(AiUsage.day.startswith(month))),
    }
