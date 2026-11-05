from pathlib import Path
from threading import Lock

import kuzu

from hunt.config import get_settings
from hunt.logging import log
from hunt.persona.schema import SCHEMA_DDL


_dbs: dict[str, kuzu.Database] = {}
_conns: dict[str, kuzu.Connection] = {}
_lock = Lock()


def _user_db_path(user_id: str) -> Path:
    settings = get_settings()
    base = Path(settings.persona_dir).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{user_id}.db"


def get_connection(user_id: str) -> kuzu.Connection:
    """Return a Kuzu connection for the given user, creating + initializing on first call."""
    with _lock:
        if user_id in _conns:
            return _conns[user_id]
        path = _user_db_path(user_id)
        is_new = not path.exists()
        db = kuzu.Database(str(path))
        conn = kuzu.Connection(db)
        # Every statement is IF NOT EXISTS, so re-running upgrades older DBs in place.
        for stmt in SCHEMA_DDL:
            conn.execute(stmt)
        if is_new:
            log.info("persona_db_initialized", user_id=user_id, path=str(path))
        _dbs[user_id] = db
        _conns[user_id] = conn
        return conn


def close_user(user_id: str) -> None:
    with _lock:
        _conns.pop(user_id, None)
        _dbs.pop(user_id, None)


def close_all() -> None:
    with _lock:
        _conns.clear()
        _dbs.clear()
