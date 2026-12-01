from score.drafts import Problem
from score.revisions import get_revision


def resolve_seat_key(db, session, seat, key):
    if seat not in session.seats:
        raise Problem('seat_not_assigned', 403)
    revision = get_revision(db, session.revision)
    if revision is None:
        raise Problem('missing_frozen_revision', 500)
    mapping = revision.mapping.get(seat, {})
    if str(key) not in mapping:
        raise Problem('key_not_configured')
    return mapping[str(key)]
