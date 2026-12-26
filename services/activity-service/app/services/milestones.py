"""What one person's logs have reached, worked out from the logs each time (ADR 0014).

Thresholds may be added, never changed or removed: nothing is stored, so taking one away would take
it from the people who reached it.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Date, Integer, Numeric, and_, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.enums import IMPACT_METRICS, ImpactMetric

from app.models.user_activity import UserActivity
from app.schemas.milestone import Milestone, MilestoneKind, MyMilestones, WeeksTakenPart

LOGS = (1, 10, 25, 50, 100, 250, 500, 1000)
WEEKS = (2, 4, 12, 26, 52, 104)
IMPACT: dict[str, tuple[int, ...]] = {
    ImpactMetric.CO2_KG: (10, 50, 100, 500, 1000),
    ImpactMetric.TREES: (1, 10, 50, 100),
    ImpactMetric.WATER_L: (100, 1000, 10000),
    ImpactMetric.WASTE_KG: (1, 10, 50, 100),
}


async def my_milestones(session: AsyncSession, user_id: UUID) -> MyMilestones:
    """The logs are counted in the order they were accepted, so a late one never moves a date. Its
    day and week are those it was done in (UTC; accepted in, when the app didn't say)."""
    done = func.timezone("UTC", func.coalesce(UserActivity.done_at, UserActivity.created_at))
    logs = (
        select(
            UserActivity.created_at, UserActivity.id,
            cast(done, Date).label("day"),
            func.date_trunc("week", done).label("week"),  # its Monday
            # Numeric, not float: ten times 0.1 is 1
            *(func.coalesce(cast(UserActivity.impact[m].astext, Numeric), 0).label(m) for m in IMPACT_METRICS),
        )
        .where(UserActivity.user_id == user_id)
        .subquery()
    )
    accepted = (logs.c.created_at, logs.c.id)
    in_week = func.row_number().over(partition_by=logs.c.week, order_by=accepted)
    marked = select(logs, cast(in_week == 1, Integer).label("new_week")).subquery()

    accepted = (marked.c.created_at, marked.c.id)
    so_far = select(
        *accepted, marked.c.day, marked.c.new_week,
        func.row_number().over(order_by=accepted).label("logs"),
        # An explicit ROWS frame: the same numbers as the default, faster
        func.sum(marked.c.new_week).over(order_by=accepted, rows=(None, 0)).label("weeks"),
        func.sum(marked.c.new_week).over().label("weeks_total"),
        *(marked.c[m].label(f"{m}_added") for m in IMPACT_METRICS),
        *(func.sum(marked.c[m]).over(order_by=accepted, rows=(None, 0)).label(m) for m in IMPACT_METRICS),
    ).subquery()

    def reaches(metric: str, threshold: int):
        after = so_far.c[metric]
        return and_(after >= threshold, after - so_far.c[f"{metric}_added"] < threshold)

    reached = (
        [(MilestoneKind.LOGS, None, t, so_far.c.logs == t) for t in LOGS]
        + [(MilestoneKind.WEEKS, None, t, and_(so_far.c.new_week == 1, so_far.c.weeks == t)) for t in WEEKS]
        + [(MilestoneKind.IMPACT, m, t, reaches(m, t)) for m, thresholds in IMPACT.items() for t in thresholds]
    )
    conditions = [condition for *_, condition in reached]
    # The first log is always one of the rows, so there are none only for someone without logs.
    query = select(so_far.c.day, so_far.c.weeks_total, *(c.label(f"r{i}") for i, c in enumerate(conditions)))
    rows = (await session.execute(query.where(or_(*conditions)))).all()

    found = [
        (index, Milestone(kind=kind, metric=metric, threshold=threshold, reached_on=row.day))
        for row in rows
        for index, (kind, metric, threshold, _) in enumerate(reached)
        if row[index + 2]
    ]
    # Newest first; on one day the bigger ones first, in a fixed order.
    found.sort(key=lambda item: (item[1].reached_on, item[0]), reverse=True)
    total = int(rows[0].weeks_total) if rows else 0
    return MyMilestones(weeks=WeeksTakenPart(total=total), personal=[milestone for _, milestone in found])
