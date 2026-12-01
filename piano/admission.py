from dataclasses import asdict, dataclass
from hashlib import sha256

from lesson.sessions import connect, lesson_gate, require_open
from piano import audition
from piano.journal import PianoOutcome, find_outcome, next_acceptance_number, record_outcome
from piano.keys import apply_press, apply_release, has_active_presses, has_key_holders
from piano.outputs import OutputEvent, append_outputs, read_outputs
from piano.pedal import apply_pedal, clear_sustain, has_sustained_keys, is_sustained, sustain_if_down
from score.drafts import Problem, json_text


@dataclass(frozen=True)
class PianoAction:
    lesson: str
    request: str
    source: str
    action: str
    seat: str | None = None
    key: int | None = None
    pitch: int | None = None
    press: str | None = None

    @property
    def fingerprint(self):
        return sha256(json_text(asdict(self)).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class CloseSnapshot:
    held: bool
    sustained: bool
    outputs: tuple[OutputEvent, ...]


def _apply_remote(db, action, acceptance):
    lesson, pitch = action.lesson, action.pitch
    if action.action == 'press':
        sustained = is_sustained(db, lesson, pitch)
        demo_sounding = audition.note_sounding(db, lesson, pitch)
        sounding = sustained or has_key_holders(db, lesson, pitch) or demo_sounding
        takeover = demo_sounding and audition.takeover_note(db, lesson, pitch, action.request, acceptance)
        apply_press(db, lesson, action.request, action.seat, action.key, pitch)
        if sustained:
            clear_sustain(db, lesson, pitch)
        if takeover and audition.policy_for(db, lesson) == 'reattack':
            return [(pitch, 'off'), (pitch, 'on')], None
        return ([] if sounding else [(pitch, 'on')]), None
    if not apply_release(db, lesson, action.press, action.seat, action.key, pitch):
        return [], 'press_not_active'
    if has_key_holders(db, lesson, pitch) or sustain_if_down(db, lesson, pitch):
        return [], None
    return [(pitch, 'off')], None


def _admit(storage, action, apply):
    lesson = action.lesson
    fingerprint = action.fingerprint
    with lesson_gate(storage, lesson), connect(storage.piano, write=True) as piano:
        prior = find_outcome(piano, lesson, action.source, action.request)
        if prior is not None:
            if prior.fingerprint != fingerprint:
                raise Problem('request_conflict', 409)
            return prior
        with connect(storage.office) as office:
            require_open(office, lesson)
        acceptance = next_acceptance_number(piano, lesson)
        changes, error = apply(piano, action, acceptance)
        numbers = append_outputs(piano, lesson, acceptance, action.source, action.request, changes)
        status = 'rejected' if error else 'applied'
        return record_outcome(piano, PianoOutcome(
            lesson, action.source, action.request, fingerprint, acceptance, status, numbers, error,
        ))


def admit_remote(storage, action):
    return _admit(storage, action, _apply_remote)


def _apply_local_pedal(db, action, acceptance):
    released = apply_pedal(db, action.lesson, action.action)
    return [(pitch, 'off') for pitch in released], None


def admit_pedal(storage, action):
    return _admit(storage, action, _apply_local_pedal)


def read_close_snapshot(storage, lesson):
    with connect(storage.piano) as db:
        held = has_active_presses(db, lesson)
        sustained = has_sustained_keys(db, lesson)
        outputs = () if held or sustained else read_outputs(db, lesson)
        return CloseSnapshot(held, sustained, outputs)
