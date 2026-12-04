from collections.abc import Iterator

from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import settings


def make_engine(url: str) -> Engine:
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


settings.data_dir.mkdir(parents=True, exist_ok=True)
engine = make_engine(settings.db_url)


def init_db(eng: Engine = engine) -> None:
    from app import models  # noqa: F401  (register tables)

    SQLModel.metadata.create_all(eng)
    _add_missing_columns(eng)


def _add_missing_columns(eng: Engine) -> None:
    """create_all only makes new tables. Add nullable columns that older databases lack."""
    with eng.begin() as conn:
        insp = inspect(conn)
        for table in SQLModel.metadata.sorted_tables:
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                if not col.nullable:
                    raise RuntimeError(f"Cannot auto-add non-nullable column {table.name}.{col.name}")
                col_type = col.type.compile(dialect=eng.dialect)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}'))


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
