from dataclasses import asdict

from lesson.sessions import connect
from piano.audition import sealed_detail
from review.releases import read_record
from score.drafts import Problem, fields, integer


def handle_read(storage, body):
    fields(body, ('record',))
    record_id = integer(body['record'])
    if not 1 <= record_id <= 2**63 - 1:
        raise Problem('invalid_record')
    with connect(storage.office) as db:
        record = read_record(db, record_id)
    if record is None:
        raise Problem('record_not_found', 404)
    result = asdict(record)
    detail = sealed_detail(storage, record.lesson)
    if detail is not None:
        result['audition'] = detail
    return 200, result
