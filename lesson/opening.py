from lesson.sessions import get_session, insert_session
from score.drafts import Problem, identifier
from score.revisions import get_revision


def open_lesson(db, lesson, revision_id, seats):
    identifier(lesson)
    identifier(revision_id)
    if not isinstance(seats, list) or not seats:
        raise Problem('invalid_seats')
    assigned = tuple(sorted(identifier(seat) for seat in seats))
    if len(set(assigned)) != len(assigned):
        raise Problem('invalid_seats')
    existing = get_session(db, lesson)
    if existing is not None:
        if (existing.revision, existing.seats) != (revision_id, assigned):
            raise Problem('lesson_conflict', 409)
        return existing
    revision = get_revision(db, revision_id)
    if revision is None:
        raise Problem('revision_not_found', 404)
    if any(seat not in revision.mapping for seat in assigned):
        raise Problem('seat_not_configured')
    return insert_session(db, lesson, revision_id, assigned)
