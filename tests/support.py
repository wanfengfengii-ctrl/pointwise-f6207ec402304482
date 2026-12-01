import threading
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.dispatch import post_json
from lesson.http import serve
from seed import read_examples


@dataclass
class PausedDelivery:
    arrived: threading.Event = field(default_factory=threading.Event)
    resume: threading.Event = field(default_factory=threading.Event)


class DeliveryControls:
    def __init__(self):
        self.lock = threading.Lock()
        self.paused = {}
        self.dropped = set()
        self.discarded = {}

    def pause(self, lesson, request):
        control = PausedDelivery()
        with self.lock:
            self.paused[lesson, request] = control
        return control

    def drop_reply(self, lesson, request):
        with self.lock:
            self.dropped.add((lesson, request))

    def discarded_reply(self, lesson, request):
        with self.lock:
            return self.discarded[lesson, request]

    def wrap(self, send):
        def deliver(body):
            identity = body['lesson'], body['request']
            with self.lock:
                control = self.paused.pop(identity, None)
                drop = identity in self.dropped
                self.dropped.discard(identity)
            if control is not None:
                control.arrived.set()
                if not control.resume.wait(9):
                    raise TimeoutError('test did not release paused delivery')
            reply = send(body)
            if drop and reply[0] == 200:
                with self.lock:
                    self.discarded[identity] = reply[1]['outcome']
                return None
            return reply
        return deliver


class ClassroomTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='classroom-test-'))
        self.directory = Path(directory)
        self.controls = DeliveryControls()
        self.live = self.enterContext(serve(self.directory, wrap_delivery=self.controls.wrap))
        self.score, self.lesson_sample = read_examples()

    def office(self, path, body, *, status=200):
        code, answer = post_json(self.live.office_port, path, body)
        self.assertEqual(code, status, (path, body, answer))
        return answer

    def prepare(self):
        revision = self.office('/score/release', self.score)
        session = self.office('/lesson/open', self.lesson_sample['open'])
        return revision, session

    def action(self, request, *, action='press', seat='A', key=4, press=None, lesson='evening', status=200):
        body = {'lesson': lesson, 'request': request, 'seat': seat, 'key': key, 'action': action}
        if press is not None:
            body['press'] = press
        return self.office('/desk/action', body, status=status)

    def release(self, request, press, **options):
        return self.action(request, action='release', press=press, **options)

    def receipt(self, request, *, lesson='evening', status=200):
        return self.office('/desk/receipt', {'lesson': lesson, 'request': request}, status=status)

    def pedal(self, request, action, *, lesson='evening', status=200):
        body = {'lesson': lesson, 'request': request, 'action': action}
        code, answer = post_json(self.live.piano_port, '/piano/pedal', body)
        self.assertEqual(code, status, (body, answer))
        return answer

    def close_lesson(self, *, lesson='evening', request='finish', status=200):
        return self.office('/lesson/close', {'lesson': lesson, 'request': request}, status=status)

    def read_record(self, record):
        return self.office('/review/read', {'record': record})

    def assert_applied(self, receipt, acceptance, outputs):
        self.assertEqual(receipt['status'], 'applied')
        self.assertEqual(receipt['acceptance'], acceptance)
        self.assertEqual(receipt['output_ids'], outputs)

    def sound_events(self, record):
        return [(e['number'], e['pitch'], e['kind'], e['request']) for e in record['timeline']]
