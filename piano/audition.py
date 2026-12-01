"""Gradual piano-side audition of two note pairs taken from a sealed record.

The whole classroom publishes one fixed takeover policy.  ``continuous`` lets the
already sounding demo note keep ringing when the first live press takes it over
(no extra edge).  ``reattack`` makes that takeover press emit a release edge and
then a fresh attack edge for the same pitch.
"""

import json
from hashlib import sha256

from lesson.sessions import connect, lesson_gate, require_open
from piano.journal import next_acceptance_number
from piano.keys import has_key_holders
from piano.outputs import append_outputs
from piano.pedal import is_sustained
from review.releases import read_record
from score.drafts import Problem, fields, identifier, integer, json_text


POLICY = 'continuous'
POLICIES = ('continuous', 'reattack')
STEP_LIMIT = 4
AUDITION_SOURCE = 'audition'


SCHEMA = '''
CREATE TABLE IF NOT EXISTS audition_demos (
    lesson TEXT PRIMARY KEY,
    start_request TEXT NOT NULL,
    record INTEGER NOT NULL,
    policy TEXT NOT NULL CHECK(policy IN ('continuous', 'reattack')),
    next_step INTEGER NOT NULL,
    on_numbers TEXT NOT NULL,
    plan TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audition_notes (
    lesson TEXT NOT NULL,
    on_number INTEGER NOT NULL,
    pitch INTEGER NOT NULL,
    off_number INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('waiting', 'sounding', 'complete', 'skipped', 'taken_over')),
    sounding INTEGER NOT NULL CHECK(sounding IN (0, 1)),
    takeover_request TEXT,
    takeover_acceptance INTEGER,
    outputs TEXT NOT NULL,
    PRIMARY KEY (lesson, on_number)
);
CREATE INDEX IF NOT EXISTS audition_note_pitches ON audition_notes(lesson, pitch);
CREATE TABLE IF NOT EXISTS audition_requests (
    lesson TEXT NOT NULL,
    request TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    acceptance INTEGER,
    response TEXT NOT NULL,
    PRIMARY KEY (lesson, request)
);
'''


# --------------------------------------------------------------------------- #
# Read helpers used by the piano admission path.
# --------------------------------------------------------------------------- #

def _demo(db, lesson):
    return db.execute('SELECT * FROM audition_demos WHERE lesson = ?', (lesson,)).fetchone()


def note_sounding(db, lesson, pitch):
    return db.execute('''
        SELECT 1 FROM audition_notes
        WHERE lesson = ? AND pitch = ? AND sounding = 1 AND status = 'sounding'
        LIMIT 1
    ''', (lesson, pitch)).fetchone() is not None


def takeover_note(db, lesson, pitch, request, acceptance):
    """Permanently hand the sounding demo note of ``pitch`` to the live press."""
    updated = db.execute('''
        UPDATE audition_notes
        SET status = 'taken_over', sounding = 0, takeover_request = ?, takeover_acceptance = ?
        WHERE lesson = ? AND pitch = ? AND sounding = 1 AND status = 'sounding'
    ''', (request, acceptance, lesson, pitch)).rowcount
    return updated == 1


def policy_for(db, lesson):
    row = _demo(db, lesson)
    return row['policy'] if row is not None else POLICY


# --------------------------------------------------------------------------- #
# Step machinery.
# --------------------------------------------------------------------------- #

def _note(db, lesson, on_number):
    return db.execute('''
        SELECT * FROM audition_notes WHERE lesson = ? AND on_number = ?
    ''', (lesson, on_number)).fetchone()


def _apply_step(db, demo, step):
    """Advance one demo step.  Returns the list of ``(pitch, kind)`` edges."""
    lesson = demo['lesson']
    entry = json.loads(demo['plan'])[step - 1]
    on_number, pitch, kind = entry['on_number'], entry['pitch'], entry['kind']
    note = _note(db, lesson, on_number)
    if note is None:
        raise Problem('audition_inconsistent', 500)

    if kind == 'on':
        if note['status'] != 'waiting':
            raise Problem('audition_inconsistent', 500)
        if has_key_holders(db, lesson, pitch) or is_sustained(db, lesson, pitch):
            db.execute('''
                UPDATE audition_notes SET status = 'skipped', sounding = 0
                WHERE lesson = ? AND on_number = ?
            ''', (lesson, on_number))
            return []
        db.execute('''
            UPDATE audition_notes SET status = 'sounding', sounding = 1
            WHERE lesson = ? AND on_number = ?
        ''', (lesson, on_number))
        return [(pitch, 'on')]

    if kind == 'off':
        if note['status'] == 'sounding':
            db.execute('''
                UPDATE audition_notes SET status = 'complete', sounding = 0
                WHERE lesson = ? AND on_number = ?
            ''', (lesson, on_number))
            return [(pitch, 'off')]
        # A skipped pair or an already taken-over tail still consumes its step
        # but must not move the note again.
        if note['status'] in ('skipped', 'taken_over', 'complete'):
            return []
        raise Problem('audition_inconsistent', 500)

    raise Problem('audition_inconsistent', 500)


def _record_note_outputs(db, lesson, on_number, numbers):
    if not numbers:
        return
    row = _note(db, lesson, on_number)
    outputs = json.loads(row['outputs'])
    outputs.extend(numbers)
    db.execute('''
        UPDATE audition_notes SET outputs = ? WHERE lesson = ? AND on_number = ?
    ''', (json_text(outputs), lesson, on_number))


def _fingerprint(payload):
    return sha256(json_text(payload).encode('utf-8')).hexdigest()


def _request_row(db, lesson, request):
    return db.execute('''
        SELECT * FROM audition_requests WHERE lesson = ? AND request = ?
    ''', (lesson, request)).fetchone()


def _replay(db, lesson, request, fingerprint):
    row = _request_row(db, lesson, request)
    if row is None:
        return None
    if row['fingerprint'] != fingerprint:
        raise Problem('request_conflict', 409)
    return json.loads(row['response'])


def _remember(db, lesson, request, fingerprint, acceptance, response):
    db.execute('''
        INSERT INTO audition_requests (lesson, request, fingerprint, acceptance, response)
        VALUES (?, ?, ?, ?, ?)
    ''', (lesson, request, fingerprint, acceptance, json_text(response)))


# --------------------------------------------------------------------------- #
# Start.
# --------------------------------------------------------------------------- #

def _on_numbers(value):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem('invalid_on_numbers')
    numbers = [integer(item) for item in value]
    return numbers


def _select_pairs(record, on_numbers):
    by_on = {pair.on_number: pair for pair in record.pairs}
    missing = [number for number in on_numbers if number not in by_on]
    if missing:
        raise Problem('on_number_not_found', 404)
    chosen = [by_on[number] for number in on_numbers]
    if len({pair.pitch for pair in chosen}) != 2:
        raise Problem('invalid_audition_pair', 409)
    return chosen


def _build_plan(chosen):
    entries = []
    for pair in chosen:
        entries.append({
            'pitch': pair.pitch, 'on_number': pair.on_number, 'off_number': pair.off_number,
            'number': pair.on_number, 'kind': 'on',
        })
        entries.append({
            'pitch': pair.pitch, 'on_number': pair.on_number, 'off_number': pair.off_number,
            'number': pair.off_number, 'kind': 'off',
        })
    entries.sort(key=lambda entry: entry['number'])
    return entries


def handle_start(storage, body):
    fields(body, ('lesson', 'request', 'action', 'record', 'on_numbers'))
    lesson = identifier(body['lesson'])
    request = identifier(body['request'])
    record_id = integer(body['record'])
    numbers = _on_numbers(body['on_numbers'])
    fingerprint = _fingerprint({
        'lesson': lesson, 'request': request, 'action': 'start',
        'record': record_id, 'on_numbers': numbers,
    })
    with lesson_gate(storage, lesson), connect(storage.piano, write=True) as piano:
        replayed = _replay(piano, lesson, request, fingerprint)
        if replayed is not None:
            return 200, replayed
        with connect(storage.office) as office:
            require_open(office, lesson)
            record = read_record(office, record_id)
        if record is None:
            raise Problem('record_not_found', 404)
        chosen = _select_pairs(record, numbers)
        if _demo(piano, lesson) is not None:
            raise Problem('audition_conflict', 409)
        plan = _build_plan(chosen)
        piano.execute('''
            INSERT INTO audition_demos (lesson, start_request, record, policy, next_step, on_numbers, plan)
            VALUES (?, ?, ?, ?, 1, ?, ?)
        ''', (lesson, request, record_id, POLICY, json_text(numbers), json_text(plan)))
        for pair in chosen:
            piano.execute('''
                INSERT INTO audition_notes
                    (lesson, on_number, pitch, off_number, status, sounding, takeover_request, takeover_acceptance, outputs)
                VALUES (?, ?, ?, ?, 'waiting', 0, NULL, NULL, '[]')
            ''', (lesson, pair.on_number, pair.pitch, pair.off_number))
        response = {
            'lesson': lesson, 'request': request, 'action': 'start',
            'record': record_id, 'on_numbers': numbers, 'policy': POLICY,
        }
        _remember(piano, lesson, request, fingerprint, None, response)
        return 200, response


# --------------------------------------------------------------------------- #
# Step.
# --------------------------------------------------------------------------- #

def handle_step(storage, body):
    fields(body, ('lesson', 'request', 'action', 'step'))
    lesson = identifier(body['lesson'])
    request = identifier(body['request'])
    step = integer(body['step'])
    fingerprint = _fingerprint({
        'lesson': lesson, 'request': request, 'action': 'step', 'step': step,
    })
    with lesson_gate(storage, lesson), connect(storage.piano, write=True) as piano:
        replayed = _replay(piano, lesson, request, fingerprint)
        if replayed is not None:
            return 200, replayed
        with connect(storage.office) as office:
            require_open(office, lesson)
        demo = _demo(piano, lesson)
        if demo is None:
            raise Problem('audition_not_found', 404)
        if not 1 <= step <= STEP_LIMIT or step != demo['next_step']:
            raise Problem('step_out_of_order', 409)
        acceptance = next_acceptance_number(piano, lesson)
        changes = _apply_step(piano, demo, step)
        numbers = append_outputs(piano, lesson, acceptance, AUDITION_SOURCE, request, changes)
        entries = json.loads(demo['plan'])
        _record_note_outputs(piano, lesson, entries[step - 1]['on_number'], numbers)
        piano.execute('UPDATE audition_demos SET next_step = ? WHERE lesson = ?', (step + 1, lesson))
        response = {
            'lesson': lesson, 'request': request, 'action': 'step', 'step': step,
            'acceptance': acceptance, 'output_ids': list(numbers),
        }
        _remember(piano, lesson, request, fingerprint, acceptance, response)
        return 200, response


# --------------------------------------------------------------------------- #
# Read and sealed detail.
# --------------------------------------------------------------------------- #

def _detail(db, demo):
    notes = []
    for row in db.execute('SELECT * FROM audition_notes WHERE lesson = ? ORDER BY on_number', (demo['lesson'],)):
        takeover = None
        if row['takeover_request'] is not None:
            takeover = {'request': row['takeover_request'], 'acceptance': row['takeover_acceptance']}
        notes.append({
            'pitch': row['pitch'],
            'on_number': row['on_number'],
            'off_number': row['off_number'],
            'status': row['status'],
            'audition_output_ids': json.loads(row['outputs']),
            'takeover': takeover,
        })
    return {
        'lesson': demo['lesson'],
        'request': demo['start_request'],
        'record': demo['record'],
        'policy': demo['policy'],
        'next_step': None if demo['next_step'] > STEP_LIMIT else demo['next_step'],
        'notes': notes,
    }


def handle_read(storage, body):
    fields(body, ('lesson', 'request', 'action'))
    lesson = identifier(body['lesson'])
    request = identifier(body['request'])
    with connect(storage.piano) as piano:
        demo = _demo(piano, lesson)
        if demo is None or demo['start_request'] != request:
            raise Problem('audition_not_found', 404)
        return 200, _detail(piano, demo)


def sealed_detail(storage, lesson):
    """The frozen completion detail for a sealed lesson, or ``None``."""
    with connect(storage.piano) as piano:
        demo = _demo(piano, lesson)
        if demo is None:
            return None
        return _detail(piano, demo)


def audition_incomplete(storage, lesson):
    with connect(storage.piano) as piano:
        demo = _demo(piano, lesson)
    return demo is not None and demo['next_step'] <= STEP_LIMIT


def handle_audition(storage, body):
    fields(body, ('lesson', 'request', 'action'), ('record', 'on_numbers', 'step'))
    action = body['action']
    if action == 'start':
        return handle_start(storage, body)
    if action == 'step':
        return handle_step(storage, body)
    if action == 'read':
        return handle_read(storage, body)
    raise Problem('invalid_action')
