from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from app.config_utils import ConfigMapper
from app.db import get_db
from app.logging_config import get_logger
from app.models import User
from app.utils.security import hash_password
from app.enums import UserRole


log = get_logger(__name__)


def create_tables():
    """Apply all Alembic migrations to ensure the schema is current."""
    settings = ConfigMapper.get()

    from app.db import DatabasePool, _CONNECTION_POOL

    if settings.database_uri not in _CONNECTION_POOL:
        DatabasePool(
            settings.database_uri,
            pool_size=settings.DB_POOL_SIZE,
            max_overflow=settings.DB_MAX_OVERFLOW,
            pool_recycle=settings.DB_POOL_RECYCLE,
            pool_timeout=settings.DB_POOL_TIMEOUT,
        )

    alembic_cfg = Config(
        str(Path(__file__).resolve().parents[1] / "alembic.ini")
    )
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database_uri)

    command.upgrade(alembic_cfg, "head")
    log.info(
        "Database schema migrated",
        extra={"database_url": settings.database_uri},
    )


def create_superadmin():
    """Create a super administrator if one does not already exist.

    Returns:
        None: The database is updated in place.
    """

    settings = ConfigMapper.get()
    with get_db(settings.database_uri) as db:  # ensures proper commit/rollback/close
        existing = (
            db.query(User).filter(User.email == settings.SUPER_ADMIN_EMAIL).first()
        )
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
            db.commit()
            log.info(
                "Super admin created",
                extra={"email": settings.SUPER_ADMIN_EMAIL},
            )
        except IntegrityError as e:
            db.rollback()
            log.exception(
                "Failed to create super admin",
                extra={"email": settings.SUPER_ADMIN_EMAIL},
            )


def bootstrap():
    """Execute the full bootstrap workflow (tables + super admin).

    Returns:
        None: Bootstrapping effects are written directly to the database.
    """
    try:
        ConfigMapper.get()
    except RuntimeError:
        ConfigMapper.set()

    log.info("Bootstrap process started")
    create_tables()
    create_superadmin()
    log.info("Bootstrap process completed")
