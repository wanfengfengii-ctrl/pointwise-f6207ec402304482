import json
from dataclasses import dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS score_drafts (
    draft TEXT PRIMARY KEY,
    seats TEXT NOT NULL
);
'''


class Problem(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


def json_text(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fields(body, required, optional=()):
    if not isinstance(body, dict):
        raise Problem('invalid_fields')
    names = set(body)
    required = set(required)
    if not required <= names or names - required - set(optional):
        raise Problem('invalid_fields')


def identifier(value):
    if not isinstance(value, str) or not value or len(value) > 80 or value != value.strip():
        raise Problem('invalid_identifier')
    if any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise Problem('invalid_identifier')
    return value


def integer(value):
    if type(value) is not int:
        raise Problem('integer_required')
    return value


def input_key(value):
    if not 0 <= integer(value) <= 2**63 - 1:
        raise Problem('invalid_key')
    return value


@dataclass(frozen=True)
class Draft:
    draft: str
    seats: dict


def parse_draft(draft_id, seats):
    identifier(draft_id)
    if not isinstance(seats, dict) or not seats:
        raise Problem('invalid_seats')
    normalized = {}
    for seat, part in seats.items():
        identifier(seat)
        fields(part, ('shift', 'keys'))
        keys = part['keys']
        if not isinstance(keys, dict) or not keys:
            raise Problem('invalid_key_domain')
        pitches = {}
        for text_key, pitch in keys.items():
            if not isinstance(text_key, str) or not text_key.isascii() or not text_key.isdecimal() or len(text_key) > 19:
                raise Problem('invalid_key')
            key = input_key(int(text_key))
            if str(key) != text_key:
                raise Problem('invalid_key')
            pitches[text_key] = integer(pitch)
        normalized[seat] = {'shift': integer(part['shift']), 'keys': pitches}
    return Draft(draft_id, normalized)


def save_draft(db, draft):
    db.execute('''
        INSERT INTO score_drafts VALUES (?, ?)
        ON CONFLICT(draft) DO UPDATE SET seats = excluded.seats
    ''', (draft.draft, json_text(draft.seats)))
    return draft


def get_draft(db, draft_id):
    row = db.execute('SELECT seats FROM score_drafts WHERE draft = ?', (draft_id,)).fetchone()
    return Draft(draft_id, json.loads(row['seats'])) if row else None
