from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from app.config_utils import ConfigMapper
from app.db import get_db
from app.enums import UserRole
from app.logging_config import get_logger
from app.models import User
from app.utils.security import hash_password

log = get_logger(__name__)


def create_tables() -> None:
    """Apply migrations so the schema is up to date."""

    settings = ConfigMapper.get()
    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database_uri)

    command.upgrade(alembic_cfg, "head")
    log.info(
        "Database schema migrated",
        extra={"database_url": settings.database_uri},
    )


def create_superadmin() -> None:
    """Seed a super administrator account when missing."""

    settings = ConfigMapper.get()
    with get_db(settings.database_uri) as db:
        existing = db.query(User).filter(User.email == settings.SUPER_ADMIN_EMAIL).first()
        if existing:
            log.info(
                "Super admin already exists",
                extra={"email": settings.SUPER_ADMIN_EMAIL},
            )
            return

        superadmin = User(
            email=settings.SUPER_ADMIN_EMAIL,
            password_hash=hash_password(settings.SUPER_ADMIN_PASSWORD),
            role=UserRole.SUPER_ADMIN,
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
                extra={"email": settings.SUPER_ADMIN_EMAIL},
            )
        except IntegrityError:
            db.rollback()
            log.exception(
                "Failed to create super admin",
                extra={"email": settings.SUPER_ADMIN_EMAIL},
            )


def bootstrap() -> None:
    """Run migrations and ensure the super admin exists."""

    try:
        ConfigMapper.get()
    except RuntimeError:
        ConfigMapper.set()

    log.info("Bootstrap process started")
    create_tables()
    create_superadmin()
    log.info("Bootstrap process completed")
