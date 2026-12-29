"""The operation row becomes the item at commit. No separate event store."""
import os
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

User = Literal["alice", "bob"]
OperationId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,96}$")]
Version = Annotated[int, Field(strict=True, ge=1)]
ROOT = Path(__file__).resolve().parents[2]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Title = Annotated[str, Field(min_length=1, max_length=120)]
Note = Annotated[str, Field(max_length=500)]


class Draft(Input):
    operation_id: OperationId
    title: Title
    note: Note = ""


class OperationMissing(Exception):
    pass


class Conflict(Exception):
    pass


def database_path():
    return Path(os.getenv("DEMO_DB", ROOT / ".data/checklist.sqlite3")).resolve()


@contextmanager
def transaction(write=False):
    with closing(sqlite3.connect(database_path(), timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def initialize():
    database_path().parent.mkdir(parents=True, exist_ok=True)
    with transaction(True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, owner TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS operations (
            id INTEGER PRIMARY KEY, owner TEXT NOT NULL, operation_id TEXT NOT NULL,
            title TEXT NOT NULL, note TEXT NOT NULL, status TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1, UNIQUE(owner, operation_id))""")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_preview
            ON operations(owner) WHERE status IN ('pending','taken')""")


def session_user(db, token):
    row = db.execute("SELECT owner FROM sessions WHERE token=?", (token,)).fetchone()
    if not row:
        raise PermissionError("演示身份已失效，请刷新页面")
    return row[0]


def open_session(user: User, previous=None):
    token = secrets.token_urlsafe()
    with transaction(True) as db:
        if previous:
            session_user(db, previous)
            db.execute("DELETE FROM sessions WHERE token=?", (previous,))
        db.execute("INSERT INTO sessions VALUES (?,?)", (token, user))
    return token


def item(row):
    return {k: row[k] for k in ("id", "operation_id", "title", "note")}


class Checklist:
    def __init__(self, owner: User, session=None):
        if owner not in ("alice", "bob"):
            raise PermissionError("未知演示身份")
        self.owner, self.session = owner, session

    @contextmanager
    def db(self, write=False):
        with transaction(write) as db:
            if self.session and session_user(db, self.session) != self.owner:
                raise PermissionError("演示身份已更改")
            yield db

    def _find(self, db, key):
        return db.execute("SELECT * FROM operations WHERE owner=? AND operation_id=?",
                          (self.owner, key)).fetchone()

    def _active(self, db):
        return db.execute("""SELECT operation_id,title,note,status,version FROM operations
                            WHERE owner=? AND status IN ('pending','taken')""", (self.owner,)).fetchone()

    def snapshot(self):
        with self.db() as db:
            rows = db.execute("""SELECT * FROM operations WHERE owner=?
                                 AND status='committed' ORDER BY id DESC""", (self.owner,))
            pending = self._active(db)
            return {"user": self.owner, "items": [item(r) for r in rows],
                    "pending": dict(pending) if pending else None}

    def _receipt(self, db, key):
        row = self._find(db, key)
        if not row:
            raise OperationMissing("未找到操作")
        result = {k: row[k] for k in ("operation_id", "status", "version")}
        if row["status"] == "committed":
            result["item"] = item(row)
        return result

    def receipt(self, key):
        with self.db() as db:
            return self._receipt(db, key)

    def _insert(self, db, draft, status):
        db.execute("""INSERT INTO operations(owner, operation_id, title, note, status)
                      VALUES (?,?,?,?,?)""",
                   (self.owner, draft.operation_id, draft.title, draft.note, status))

    def preview(self, draft):
        with self.db(True) as db:
            row = self._find(db, draft.operation_id)
            if row:
                if (row["title"], row["note"]) != (draft.title, draft.note):
                    raise Conflict("相同操作号不能更换内容")
            elif self._active(db):
                raise Conflict("请先完成或取消当前预览")
            else:
                self._insert(db, draft, "pending")
            return self._receipt(db, draft.operation_id)

    def create(self, draft, version=None):
        """Only the manual endpoint can supply a takeover version."""
        key = draft.operation_id
        with self.db(True) as db:
            row = self._find(db, key)
            if not row and version is None:
                self._insert(db, draft, "committed")
            elif row and row["status"] == "committed":
                if (draft.title, draft.note) != (row["title"], row["note"]):
                    raise Conflict("相同操作号不能更换内容")
            elif row and row["status"] == "taken" and row["version"] == version:
                db.execute("""UPDATE operations SET title=?,note=?,status='committed',
                             version=version+1 WHERE id=?""", (draft.title, draft.note, row["id"]))
            else:
                raise Conflict("操作已改变，请重新读取")
            return self._receipt(db, key)

    def transition(self, key, action, version):
        target = {"confirm": "committed", "takeover": "taken", "cancel": "cancelled"}[action]
        with self.db(True) as db:
            row = self._find(db, key)
            if not row:
                raise OperationMissing("未找到操作")
            permitted = row["status"] == "pending" or (row["status"] == "taken" and action == "cancel")
            if row["version"] != version or not permitted:
                raise Conflict("操作已由其他页面处理，请重新读取")
            db.execute("UPDATE operations SET status=?, version=version+1 WHERE id=?", (target, row["id"]))
            return self._receipt(db, key)
