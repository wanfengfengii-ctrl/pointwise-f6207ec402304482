from piano.admission import PianoAction, admit_pedal, admit_remote
from piano import audition
from score.drafts import Problem, fields, identifier, input_key, integer
from score.transpose import HIGHEST_PITCH, LOWEST_PITCH


def handle_remote_action(storage, body):
    fields(body, ('lesson', 'request', 'seat', 'key', 'pitch', 'action', 'press'))
    action = body['action']
    if action == 'release':
        press = identifier(body['press'])
    elif action == 'press' and body['press'] is None:
        press = None
    else:
        raise Problem('invalid_action')
    pitch = integer(body['pitch'])
    if not LOWEST_PITCH <= pitch <= HIGHEST_PITCH:
        raise Problem('pitch_out_of_range')
    intent = PianoAction(
        lesson=identifier(body['lesson']), request=identifier(body['request']), source='desk', action=action,
        seat=identifier(body['seat']), key=input_key(body['key']), pitch=pitch, press=press,
    )
    outcome = admit_remote(storage, intent)
    return 200, {'intent': body, 'outcome': outcome.public()}


def handle_pedal(storage, body):
    fields(body, ('lesson', 'request', 'action'))
    action = body['action']
    if action not in ('up', 'down'):
        raise Problem('invalid_action')
    intent = PianoAction(identifier(body['lesson']), identifier(body['request']), 'pedal', action)
    return 200, admit_pedal(storage, intent).public()


def handle_audition(storage, body):
    return audition.handle_audition(storage, body)
