import json
from dataclasses import dataclass

from score.drafts import Problem, json_text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS desk_requests (
    lesson TEXT NOT NULL REFERENCES lesson_sessions(lesson),
    request TEXT NOT NULL,
    seat TEXT NOT NULL,
    input_key INTEGER NOT NULL,
    pitch INTEGER NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('press', 'release')),
    press TEXT,
    outcome TEXT,
    PRIMARY KEY (lesson, request)
);
CREATE INDEX IF NOT EXISTS pending_desk_requests ON desk_requests(lesson) WHERE outcome IS NULL;
'''


@dataclass(frozen=True)
class DeskRequest:
    lesson: str
    request: str
    seat: str
    key: int
    pitch: int
    action: str
    press: str | None
    outcome: dict | None = None

    @property
    def signature(self):
        return self.seat, self.key, self.action, self.press


def find_request(db, lesson, request):
    row = db.execute('SELECT * FROM desk_requests WHERE lesson = ? AND request = ?', (lesson, request)).fetchone()
    if row is None:
        return None
    outcome = json.loads(row['outcome']) if row['outcome'] is not None else None
    return DeskRequest(lesson, request, row['seat'], row['input_key'], row['pitch'], row['action'], row['press'], outcome)


def insert_pending(db, request):
    db.execute('''
        INSERT INTO desk_requests (lesson, request, seat, input_key, pitch, action, press)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (request.lesson, request.request, request.seat, request.key, request.pitch, request.action, request.press))
    return request


def settle_request(db, request, outcome):
    db.execute('''
        UPDATE desk_requests SET outcome = ?
        WHERE lesson = ? AND request = ? AND outcome IS NULL
    ''', (json_text(outcome), request.lesson, request.request))
    current = find_request(db, request.lesson, request.request)
    if current is None or current.outcome != outcome:
        raise Problem('receipt_inconsistent', 500)
    return current


def has_pending(db, lesson):
    return db.execute('''
        SELECT 1 FROM desk_requests WHERE lesson = ? AND outcome IS NULL LIMIT 1
    ''', (lesson,)).fetchone() is not None
