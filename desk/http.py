from desk.dispatch import deliver_action
from desk.lookup import lookup_receipt, present_receipt
from desk.requests import reserve_action
from lesson.sessions import connect, lesson_gate
from score.drafts import fields, identifier


def handle_action(storage, send, body):
    lesson = identifier(body.get('lesson'))
    with lesson_gate(storage, lesson), connect(storage.office, write=True) as db:
        request = reserve_action(db, body)
    if request.outcome is not None:
        return present_receipt(request)
    settled = deliver_action(storage, request, send)
    return present_receipt(settled)


def handle_receipt(storage, body):
    fields(body, ('lesson', 'request'))
    lesson = identifier(body['lesson'])
    request = identifier(body['request'])
    with connect(storage.office) as db:
        return lookup_receipt(db, lesson, request)
