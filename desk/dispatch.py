import json
from http.client import HTTPConnection, HTTPException

from desk.ledger import find_request, settle_request
from lesson.sessions import connect, lesson_gate
from score.drafts import json_text


def post_json(port, path, body, *, token=None):
    headers = {'Content-Type': 'application/json'}
    if token is not None:
        headers['X-Desk-Token'] = token
    client = HTTPConnection('127.0.0.1', port, timeout=12)
    try:
        client.request('POST', path, body=json_text(body).encode('utf-8'), headers=headers)
        response = client.getresponse()
        return response.status, json.loads(response.read())
    finally:
        client.close()


def build_piano_action(request):
    return {
        'lesson': request.lesson,
        'request': request.request,
        'seat': request.seat,
        'key': request.key,
        'pitch': request.pitch,
        'action': request.action,
        'press': request.press,
    }


def _verified_outcome(message, reply):
    if reply is None:
        return None
    status, wrapped = reply
    if status != 200 or not isinstance(wrapped, dict) or wrapped.get('intent') != message:
        return None
    outcome = wrapped.get('outcome')
    if not isinstance(outcome, dict):
        return None
    if (outcome.get('lesson'), outcome.get('source'), outcome.get('request')) != (
        message['lesson'], 'desk', message['request'],
    ):
        return None
    acceptance = outcome.get('acceptance')
    numbers = outcome.get('output_ids')
    if type(acceptance) is not int or acceptance < 1:
        return None
    if not isinstance(numbers, list) or len(numbers) > 2 or any(type(n) is not int or n < 1 for n in numbers):
        return None
    common = {'lesson', 'source', 'request', 'status', 'acceptance', 'output_ids'}
    if outcome.get('status') == 'applied' and set(outcome) == common:
        return outcome
    if outcome.get('status') == 'rejected' and set(outcome) == common | {'error'} and not numbers:
        if isinstance(outcome['error'], str) and outcome['error']:
            return outcome
    return None


def deliver_action(storage, request, send):
    message = build_piano_action(request)
    try:
        reply = send(message)
    except (OSError, HTTPException, ValueError):
        reply = None
    outcome = _verified_outcome(message, reply)
    if outcome is None:
        with connect(storage.office) as db:
            return find_request(db, request.lesson, request.request)
    with lesson_gate(storage, request.lesson), connect(storage.office, write=True) as db:
        return settle_request(db, request, outcome)
