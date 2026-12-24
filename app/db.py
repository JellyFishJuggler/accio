from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


def make_engine(url: str) -> Engine:
    # check_same_thread is needed because FastAPI may serve requests across threads.
    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    elif "-pooler" in url:
        # Neon's pooled connection is PgBouncer in transaction mode; disable prepared statements.
        connect_args = {"prepare_threshold": None}
    else:
        connect_args = {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
