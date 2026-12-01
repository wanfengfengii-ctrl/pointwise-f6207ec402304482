from dataclasses import dataclass

from piano.outputs import OutputEvent
from score.drafts import Problem


@dataclass(frozen=True)
class NotePair:
    pitch: int
    on_number: int
    on_source: str
    on_request: str
    off_number: int
    off_source: str
    off_request: str


def pair_notes(timeline: tuple[OutputEvent, ...]) -> tuple[NotePair, ...]:
    active = {}
    pairs = []
    for event in timeline:
        if event.kind == 'on':
            if event.pitch in active:
                raise Problem('duplicate_onset', 500)
            active[event.pitch] = event
        elif event.kind == 'off':
            start = active.pop(event.pitch, None)
            if start is None:
                raise Problem('orphan_release', 500)
            pairs.append(NotePair(event.pitch, start.number, start.source, start.request,
                                  event.number, event.source, event.request))
        else:
            raise Problem('invalid_output_kind', 500)
    if active:
        raise Problem('unpaired_output', 500)
    return tuple(sorted(pairs, key=lambda pair: pair.on_number))
