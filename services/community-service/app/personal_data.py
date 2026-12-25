"""Every column here that holds a person's id, and what account deletion does with it (ADR 0012).

A new table or column with a person's id must be declared here (``tests/test_personal_data_tables.py``
fails otherwise) and covered by ``/leaderboard/me/export`` and ``DELETE /internal/users/{id}`` (ADR 0007).
"""

from __future__ import annotations

from eco_common.personal_data import ANONYMISE, DELETE, PersonalDataTables

PERSONAL_DATA_TABLES: PersonalDataTables = {
    "user_scores": {"user_id": DELETE},
    "activity_daily_cheers": {"user_id": DELETE},
    "circle_members": {"user_id": DELETE},  # app/circles/membership.py passes on what they own
    "circle_removals": {"user_id": DELETE},
    "user_blocks": {"blocker_user_id": DELETE, "blocked_user_id": DELETE},
    "circle_reports": {"reporter_user_id": ANONYMISE, "reported_user_id": ANONYMISE},  # cleared; the report stays
    # Replaced by a stand-in: the shared counters stay true and event ids still dedupe.
    "score_events": {"user_id": ANONYMISE},
    "activity_daily_people": {"user_id": ANONYMISE},
    "leaderboard_snapshots": {"data": ANONYMISE},  # the entries' user_id
    "deleted_users": {"user_id": "keep: the tombstone that refuses late events for the id (ADR 0007)"},
    "community_goals": {"created_by": "keep: the super admin who set the goal; a bare id (ADR 0007)"},
}
