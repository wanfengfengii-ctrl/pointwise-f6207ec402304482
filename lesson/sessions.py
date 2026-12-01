import json
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from weakref import WeakValueDictionary

from score.drafts import Problem, json_text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS lesson_sessions (
    lesson TEXT PRIMARY KEY,
    revision TEXT NOT NULL REFERENCES score_revisions(revision),
    seats TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('open', 'closed'))
);
'''


class Storage:
    def __init__(self, directory):
        directory = Path(directory)
        self.office = directory / 'classroom.sqlite3'
        self.piano = directory / 'piano.sqlite3'
        self.gates = WeakValueDictionary()
        self.gates_lock = threading.Lock()


@contextmanager
def connect(path, *, write=False):
    db = sqlite3.connect(path, timeout=8)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
        with db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
    finally:
        db.close()


@contextmanager
def lesson_gate(storage, lesson):
    with storage.gates_lock:
        gate = storage.gates.get(lesson)
        if gate is None:
            gate = threading.RLock()
            storage.gates[lesson] = gate
    with gate:
        yield


@dataclass(frozen=True)
class LessonSession:
    lesson: str
    revision: str
    seats: tuple[str, ...]
    status: str


def get_session(db, lesson):
    row = db.execute('''
        SELECT revision, seats, status FROM lesson_sessions WHERE lesson = ?
    ''', (lesson,)).fetchone()
    if row is None:
        return None
    return LessonSession(lesson, row['revision'], tuple(json.loads(row['seats'])), row['status'])


def require_open(db, lesson):
    session = get_session(db, lesson)
    if session is None:
        raise Problem('lesson_not_found', 404)
    if session.status != 'open':
        raise Problem('lesson_closed', 409)
    return session


def insert_session(db, lesson, revision, seats):
    db.execute('INSERT INTO lesson_sessions VALUES (?, ?, ?, ?)', (
        lesson, revision, json_text(seats), 'open',
    ))
    return LessonSession(lesson, revision, seats, 'open')


def mark_closed(db, lesson):
    updated = db.execute('''
        UPDATE lesson_sessions SET status = 'closed' WHERE lesson = ? AND status = 'open'
    ''', (lesson,)).rowcount
    if updated != 1:
        raise Problem('lesson_closed', 409)
