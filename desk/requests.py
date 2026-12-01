from desk.ledger import DeskRequest, find_request, insert_pending
from lesson.seats import resolve_seat_key
from lesson.sessions import require_open
from score.drafts import Problem, fields, identifier, input_key


def validate_press_reference(db, lesson, seat, key, pitch, reference):
    original = find_request(db, lesson, reference)
    if original is None or original.action != 'press':
        raise Problem('invalid_press_reference', 409)
    if (original.seat, original.key, original.pitch) != (seat, key, pitch):
        raise Problem('invalid_press_reference', 409)


def reserve_action(db, body):
    fields(body, ('lesson', 'request', 'seat', 'key', 'action'), ('press',))
    lesson = identifier(body['lesson'])
    request = identifier(body['request'])
    seat = identifier(body['seat'])
    key = input_key(body['key'])
    action = body['action']
    if action == 'release' and 'press' in body:
        press = identifier(body['press'])
    elif action == 'press' and 'press' not in body:
        press = None
    else:
        raise Problem('invalid_action')
    existing = find_request(db, lesson, request)
    if existing is not None:
        if existing.signature != (seat, key, action, press):
            raise Problem('request_conflict', 409)
        return existing
    session = require_open(db, lesson)
    pitch = resolve_seat_key(db, session, seat, key)
    if action == 'release':
        validate_press_reference(db, lesson, seat, key, pitch, press)
    return insert_pending(db, DeskRequest(lesson, request, seat, key, pitch, action, press))
