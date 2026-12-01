from lesson.sessions import connect
from score.drafts import Problem, fields, get_draft, identifier, parse_draft, save_draft
from score.revisions import release_revision


def handle_draft(storage, body):
    fields(body, ('draft',), ('seats',))
    draft_id = identifier(body['draft'])
    editing = 'seats' in body
    with connect(storage.office, write=editing) as db:
        if editing:
            draft = save_draft(db, parse_draft(draft_id, body['seats']))
        else:
            draft = get_draft(db, draft_id)
        if draft is None:
            raise Problem('draft_not_found', 404)
    return 200, {'draft': draft.draft, 'seats': draft.seats}


def handle_release(storage, body):
    fields(body, ('draft', 'revision'), ('seats',))
    draft_id = identifier(body['draft'])
    revision_id = identifier(body['revision'])
    with connect(storage.office, write=True) as db:
        if 'seats' in body:
            draft = parse_draft(draft_id, body['seats'])
        else:
            draft = get_draft(db, draft_id)
        if draft is None:
            raise Problem('draft_not_found', 404)
        revision = release_revision(db, draft, revision_id)
    return 200, revision.public()
