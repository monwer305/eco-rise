"""Every column here that holds a person's id, and what account deletion does with it (ADR 0012).

A new table or column with a person's id must be declared here (``tests/test_personal_data_tables.py``
fails otherwise) and covered by the export and ``delete_account`` (ADR 0007).
"""

from __future__ import annotations

from eco_common.personal_data import ANONYMISE, DELETE, PersonalDataTables

_ADMIN_PROVENANCE = "keep: the admin who created or changed another account; a bare id (ADR 0007)"
_OUTBOX = "keep: the deletion outbox itself, removed once every step is done (ADR 0012)"

PERSONAL_DATA_TABLES: PersonalDataTables = {
    "users": {"id": DELETE, "created_by": _ADMIN_PROVENANCE, "updated_by": _ADMIN_PROVENANCE},
    "refresh_tokens": {"user_id": DELETE},  # cascades from users
    # Kept so security history stays countable; id, email, IP and user agent are cleared.
    "audit_events": {
        "principal_id": ANONYMISE,
        "principal_email": ANONYMISE,
        "ip_address": ANONYMISE,
        "user_agent": ANONYMISE,
        "details": "keep: reason codes and flags only (app/auth/routes.py), never an id or address",
    },
    "account_deletions": {"user_id": _OUTBOX},
    "account_deletion_steps": {"user_id": _OUTBOX},
}
