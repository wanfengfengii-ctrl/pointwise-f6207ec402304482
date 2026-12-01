import json
from dataclasses import dataclass

from score.drafts import json_text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS piano_outcomes (
    lesson TEXT NOT NULL,
    source TEXT NOT NULL CHECK(source IN ('desk', 'pedal')),
    request TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    acceptance INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('applied', 'rejected')),
    output_ids TEXT NOT NULL,
    error TEXT,
    PRIMARY KEY (lesson, source, request),
    UNIQUE (lesson, acceptance)
);
'''


@dataclass(frozen=True)
class PianoOutcome:
    lesson: str
    source: str
    request: str
    fingerprint: str
    acceptance: int
    status: str
    output_ids: tuple[int, ...]
    error: str | None = None

    def public(self):
        body = {
            'lesson': self.lesson,
            'source': self.source,
            'request': self.request,
            'acceptance': self.acceptance,
            'status': self.status,
            'output_ids': list(self.output_ids),
        }
        if self.error is not None:
            body['error'] = self.error
        return body


def find_outcome(db, lesson, source, request):
    row = db.execute('''
        SELECT fingerprint, acceptance, status, output_ids, error FROM piano_outcomes
        WHERE lesson = ? AND source = ? AND request = ?
    ''', (lesson, source, request)).fetchone()
    if row is None:
        return None
    return PianoOutcome(lesson, source, request, row['fingerprint'], row['acceptance'], row['status'],
                        tuple(json.loads(row['output_ids'])), row['error'])


def next_acceptance_number(db, lesson):
    desk = db.execute('''
        SELECT COALESCE(MAX(acceptance), 0) FROM piano_outcomes WHERE lesson = ?
    ''', (lesson,)).fetchone()[0]
    audition = db.execute('''
        SELECT COALESCE(MAX(acceptance), 0) FROM audition_requests WHERE lesson = ?
    ''', (lesson,)).fetchone()[0]
    return max(desk, audition) + 1


def record_outcome(db, outcome):
    db.execute('INSERT INTO piano_outcomes VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (
        outcome.lesson, outcome.source, outcome.request, outcome.fingerprint, outcome.acceptance,
        outcome.status, json_text(outcome.output_ids), outcome.error,
    ))
    return outcome
