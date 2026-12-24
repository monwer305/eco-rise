"""Every column here that holds a person's id, and what account deletion does with it (ADR 0012).

A new table or column with a person's id must be declared here (``tests/test_personal_data_tables.py``
fails otherwise) and covered by ``/my/export`` and ``DELETE /internal/users/{id}`` (ADR 0007).
"""

from __future__ import annotations

from eco_common.personal_data import DELETE, PersonalDataTables

_ADMIN_PROVENANCE = "keep: the admin who created or changed a catalogue entry; a bare id (ADR 0007)"

PERSONAL_DATA_TABLES: PersonalDataTables = {
    "activities": {"created_by": _ADMIN_PROVENANCE, "updated_by": _ADMIN_PROVENANCE},
    "user_activities": {"user_id": DELETE},
    "award_outbox": {"user_id": DELETE},
    "favourite_activities": {"user_id": DELETE},
    "deleted_users": {"user_id": "keep: tombstone (ADR 0007); refuses logs and favourites that arrive after the deletion"},
    # Rows go with the person's submissions (cascade); the actor is a reviewer.
    "activity_logs": {"actor_id": "keep: the reviewer of a submission; the table is unused (known issue #2)"},
}
