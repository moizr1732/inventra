"""Report whether the database is at the latest Alembic migration."""
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.config import BACKEND_DIR
from app.database.connection import engine


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return cfg


def schema_status() -> str:
    """'up_to_date', 'out_of_date', or 'unknown' (the check itself could not run)."""
    head = ScriptDirectory.from_config(_alembic_config()).get_current_head()
    try:
        with engine.connect() as connection:
            current = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except ProgrammingError:
        return "out_of_date"  # no alembic_version table: migrations have never been applied
    except Exception:
        return "unknown"
    return "up_to_date" if current == head else "out_of_date"
