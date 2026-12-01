from dataclasses import dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS piano_outputs (
    lesson TEXT NOT NULL,
    number INTEGER NOT NULL,
    acceptance INTEGER NOT NULL,
    pitch INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('on', 'off')),
    source TEXT NOT NULL,
    request TEXT NOT NULL,
    PRIMARY KEY (lesson, number)
);
'''


@dataclass(frozen=True)
class OutputEvent:
    lesson: str
    number: int
    acceptance: int
    pitch: int
    kind: str
    source: str
    request: str


def append_outputs(db, lesson, acceptance, source, request, changes):
    if not changes:
        return ()
    first = db.execute('''
        SELECT COALESCE(MAX(number), 0) + 1 FROM piano_outputs WHERE lesson = ?
    ''', (lesson,)).fetchone()[0]
    events = [OutputEvent(lesson, number, acceptance, pitch, kind, source, request)
              for number, (pitch, kind) in enumerate(changes, start=first)]
    db.executemany('INSERT INTO piano_outputs VALUES (?, ?, ?, ?, ?, ?, ?)', (
        (e.lesson, e.number, e.acceptance, e.pitch, e.kind, e.source, e.request) for e in events
    ))
    return tuple(event.number for event in events)


def read_outputs(db, lesson):
    rows = db.execute('''
        SELECT lesson, number, acceptance, pitch, kind, source, request
        FROM piano_outputs WHERE lesson = ? ORDER BY number
    ''', (lesson,))
    return tuple(OutputEvent(**dict(row)) for row in rows)
