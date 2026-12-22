"""Conversation memory in one small SQLite file."""
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

DB = Path(__file__).parent.parent / ".data" / "solemate.db"


def _open():
    DB.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB, timeout=10)
    db.executescript("""
        create table if not exists chats(phone text primary key, state text not null);
        create table if not exists seen(id text primary key, at real not null);
        create table if not exists requests(id integer primary key, phone text, reason text, at real);
        create table if not exists usage(month text primary key, n integer not null);""")
    return closing(db)


def load(phone: str) -> dict:
    with _open() as db:
        row = db.execute("select state from chats where phone=?", (phone,)).fetchone()
    return json.loads(row[0]) if row else {"messages": [], "pending": None, "need": {}}


def save(phone: str, state: dict) -> None:
    with _open() as db, db:
        db.execute("insert or replace into chats values(?,?)", (phone, json.dumps(state)))


def reset(phone: str) -> None:
    with _open() as db, db:
        db.execute("delete from chats where phone=?", (phone,))
        db.execute("delete from requests where phone=?", (phone,))


def first_time(message_id: str) -> bool:
    """False when WhatsApp delivers the same message again."""
    with _open() as db, db:
        db.execute("delete from seen where at < ?", (time.time() - 14 * 86400,))
        return db.execute("insert or ignore into seen values(?,?)", (message_id, time.time())).rowcount == 1


def add_request(phone: str, reason: str) -> None:
    with _open() as db, db:
        db.execute("insert into requests(phone,reason,at) values(?,?,?)", (phone, reason[:500], time.time()))


def requests() -> list[dict]:
    with _open() as db:
        rows = db.execute("select phone,reason,at from requests order by id desc limit 50").fetchall()
    return [{"phone": p, "reason": r, "at": a} for p, r, a in rows]


def use_quota(limit: int) -> bool:
    """Count one outgoing message this month. False when the limit is reached."""
    month = time.strftime("%Y-%m", time.gmtime())
    with _open() as db, db:
        db.execute("insert or ignore into usage values(?,0)", (month,))
        return db.execute("update usage set n=n+1 where month=? and n<?", (month, limit)).rowcount == 1
