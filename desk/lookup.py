from desk.ledger import find_request
from score.drafts import Problem


def present_receipt(request):
    if request.outcome is None:
        return 202, {'lesson': request.lesson, 'request': request.request, 'status': 'pending'}
    return 200, request.outcome


def lookup_receipt(db, lesson, request):
    existing = find_request(db, lesson, request)
    if existing is None:
        raise Problem('request_not_found', 404)
    return present_receipt(existing)
