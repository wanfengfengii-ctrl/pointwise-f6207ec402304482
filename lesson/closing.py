from desk.ledger import has_pending
from lesson.sessions import connect, lesson_gate, mark_closed, require_open
from piano.admission import read_close_snapshot
from piano.audition import audition_incomplete
from review.releases import find_close_receipt, seal_record
from score.drafts import Problem


def close_lesson(storage, lesson, request):
    with lesson_gate(storage, lesson):
        with connect(storage.office, write=True) as office:
            existing = find_close_receipt(office, lesson, request)
            if existing is not None:
                return existing
            require_open(office, lesson)
            if has_pending(office, lesson):
                raise Problem('pending_actions', 409)
            if audition_incomplete(storage, lesson):
                raise Problem('audition_incomplete', 409)
            snapshot = read_close_snapshot(storage, lesson)
            if snapshot.held or snapshot.sustained:
                raise Problem('piano_sounding', 409)
            record = seal_record(office, lesson, request, snapshot.outputs)
            mark_closed(office, lesson)
            return record.record
