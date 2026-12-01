from piano.outputs import OutputEvent
from score.drafts import Problem


def order_outputs(lesson: str, events: tuple[OutputEvent, ...]) -> tuple[OutputEvent, ...]:
    ordered = sorted(events, key=lambda event: event.number)
    previous_acceptance = 0
    for number, event in enumerate(ordered, start=1):
        if event.lesson != lesson or event.number != number:
            raise Problem('invalid_output_sequence', 500)
        if event.acceptance < 1 or event.acceptance < previous_acceptance:
            raise Problem('invalid_acceptance_sequence', 500)
        previous_acceptance = event.acceptance
    return tuple(ordered)
