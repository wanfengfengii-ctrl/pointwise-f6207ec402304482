import json
from dataclasses import dataclass

from score.drafts import Problem, identifier, json_text, save_draft
from score.transpose import build_pitch_map


SCHEMA = '''
CREATE TABLE IF NOT EXISTS score_revisions (
    revision TEXT PRIMARY KEY,
    draft TEXT NOT NULL REFERENCES score_drafts(draft),
    source TEXT NOT NULL,
    mapping TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class ScoreRevision:
    revision: str
    draft: str
    source: dict
    mapping: dict

    def public(self):
        return {'revision': self.revision, 'draft': self.draft, 'mapping': self.mapping}


def get_revision(db, revision_id):
    row = db.execute('''
        SELECT draft, source, mapping FROM score_revisions WHERE revision = ?
    ''', (revision_id,)).fetchone()
    if row is None:
        return None
    return ScoreRevision(revision_id, row['draft'], json.loads(row['source']), json.loads(row['mapping']))


def release_revision(db, draft, revision_id):
    identifier(revision_id)
    existing = get_revision(db, revision_id)
    if existing is not None:
        if (existing.draft, existing.source) != (draft.draft, draft.seats):
            raise Problem('revision_conflict', 409)
        return existing
    mapping = build_pitch_map(draft)
    save_draft(db, draft)
    db.execute('INSERT INTO score_revisions VALUES (?, ?, ?, ?)', (
        revision_id, draft.draft, json_text(draft.seats), json_text(mapping),
    ))
    return ScoreRevision(revision_id, draft.draft, draft.seats, mapping)
