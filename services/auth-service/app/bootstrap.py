import datetime

from sqlalchemy.exc import IntegrityError

from app.config_utils import ConfigMapper
from app.db import get_db
from app.enums import UserRole
from app.logging_config import get_logger
from app.models import User
from app.utils.security import hash_password

log = get_logger(__name__)


def create_superadmin() -> None:
    """Seed a super administrator account when missing."""

    settings = ConfigMapper.get()
    email = settings.SUPER_ADMIN_EMAIL.strip().lower()

    with get_db(settings.database_uri) as db:
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            log.info(
                "Super admin already exists",
                extra={"email": email},
            )
            return

        superadmin = User(
            email=email,
            password_hash=hash_password(settings.SUPER_ADMIN_PASSWORD),
            role=UserRole.SUPER_ADMIN,
            # Seeded from config, often with an address that receives no mail: count it as
            # verified, or REQUIRE_VERIFIED_EMAIL would lock the operator out.
            email_verified_at=datetime.datetime.now(datetime.timezone.utc),
            is_active=True,
            disabled=False,
        )
        try:
            db.add(superadmin)
            db.flush()
            superadmin.created_by = superadmin.id
            superadmin.updated_by = superadmin.id
            db.commit()
            log.info(
                "Super admin created",
                extra={"email": email},
            )
        except IntegrityError:
            db.rollback()
            log.exception(
                "Failed to create super admin",
                extra={"email": email},
            )


def bootstrap() -> None:
    """Ensure the super admin exists.

    The schema is owned by Flyway (`make migrate SERVICE=auth-service`); run that first.
    """

    try:
        ConfigMapper.get()
    except RuntimeError:
        ConfigMapper.set()

    log.info("Bootstrap process started")
    create_superadmin()
    log.info("Bootstrap process completed")
