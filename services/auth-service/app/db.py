import threading
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

# Global connection pool dictionary
_CONNECTION_POOL = {}
_POOL_LOCK = threading.Lock()
log = get_logger(__name__)


class DatabasePool:
    """Manages a SQLAlchemy database engine and session factory."""

    def __init__(
        self,
        database_url: str,
        pool_size: int = 5,
        max_overflow: int = 10,
        pool_recycle: int = 3600,
        pool_timeout: int = 30,
    ):
        """Initialise a pooled SQLAlchemy engine and session factory.

        Args:
            database_url (str): SQLAlchemy-compatible database URL.
            pool_size (int): Number of persistent connections maintained in the pool.
            max_overflow (int): Additional connections permitted beyond ``pool_size``.
            pool_recycle (int): Number of seconds before connections are recycled to
                guard against server timeouts.
            pool_timeout (int): Seconds to wait for a connection before raising ``TimeoutError``.
        """
        self.engine = create_engine(
            database_url,
            poolclass=QueuePool,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_pre_ping=True,
            pool_recycle=pool_recycle,
            pool_timeout=pool_timeout,
            future=True,
        )
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        # Store in global pool dict
        _CONNECTION_POOL[database_url] = self
        log.info(
            "Database pool initialised",
            extra={
                "database_url": database_url.split("@")[-1],
                "pool_size": pool_size,
                "max_overflow": max_overflow,
                "pool_timeout": pool_timeout,
                "pool_recycle": pool_recycle,
            },
        )


@contextmanager
def get_db(database_url: str):
    """Yield a transactional database session bound to the configured pool.

    Args:
        database_url (str): SQLAlchemy database URL used to identify the pool.

    Yields:
        Session: A SQLAlchemy session with automatic commit/rollback handling.
    """

    # Thread-safe pool creation
    if database_url not in _CONNECTION_POOL:
        with _POOL_LOCK:
            if database_url not in _CONNECTION_POOL:
                settings = ConfigMapper.get()
                DatabasePool(
                    database_url,
                    pool_size=settings.DB_POOL_SIZE,
                    max_overflow=settings.DB_MAX_OVERFLOW,
                    pool_recycle=settings.DB_POOL_RECYCLE,
                    pool_timeout=settings.DB_POOL_TIMEOUT,
                )

    db = _CONNECTION_POOL[database_url].SessionLocal()
    log.debug("Database session opened", extra={"database_url": database_url})
    try:
        yield db
        db.commit()
        log.debug("Database session committed", extra={"database_url": database_url})
    except Exception:
        db.rollback()
        log.exception(
            "Database session rolled back", extra={"database_url": database_url}
        )
        raise
    finally:
        db.close()
        log.debug("Database session closed", extra={"database_url": database_url})


def dispose_pool(database_url: str) -> None:
    """Dispose of the engine and remove the pool for the given database URL.

    Args:
        database_url (str): The database URL whose pool should be disposed.
    """

    pool = _CONNECTION_POOL.pop(database_url, None)
    if pool:
        pool.engine.dispose()
        log.info("Database pool disposed", extra={"database_url": database_url})


def dispose_all_pools() -> None:
    """Dispose all cached database pools."""

    urls = list(_CONNECTION_POOL.keys())
    for url in urls:
        dispose_pool(url)
