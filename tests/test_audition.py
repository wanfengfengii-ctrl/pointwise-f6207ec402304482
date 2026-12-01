import json
from pathlib import Path

from desk.dispatch import post_json
from tests.support import ClassroomTest


FIXTURE = Path(__file__).resolve().parent.parent / 'examples' / 'audition.json'
TARGET = 'audition-target'


class AuditionTests(ClassroomTest):
    def setUp(self):
        super().setUp()
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))

    def audition(self, body, *, status=200):
        code, answer = post_json(self.live.piano_port, '/piano/audition', body)
        self.assertEqual(code, status, (body, answer))
        return answer

    def build_source(self):
        source = self.fixture['source']
        self.office('/score/release', self.score)
        self.office('/lesson/open', source['open'])
        for body in source['actions']:
            self.office('/desk/action', body)
        return self.office('/lesson/close', source['close'])['record']

    def open_target(self):
        self.office('/lesson/open', self.fixture['target']['open'])

    def start(self, record, on_numbers, *, request='show', lesson=TARGET, status=200):
        body = {'lesson': lesson, 'request': request, 'action': 'start',
                'record': record, 'on_numbers': on_numbers}
        return self.audition(body, status=status)

    def step(self, request, step, *, lesson=TARGET, status=200):
        return self.audition({'lesson': lesson, 'request': request, 'action': 'step', 'step': step}, status=status)

    def read_demo(self, *, request='show', lesson=TARGET, status=200):
        return self.audition({'lesson': lesson, 'request': request, 'action': 'read'}, status=status)

    def target_action(self, request, **options):
        return self.action(request, lesson=TARGET, **options)

    def target_release(self, request, press, **options):
        return self.release(request, press, lesson=TARGET, **options)

    def target_pedal(self, request, action, **options):
        return self.pedal(request, action, lesson=TARGET, **options)

    def close_target(self, **options):
        return self.close_lesson(lesson=TARGET, request='target-finish', **options)

    def note_by_pitch(self, detail):
        return {note['pitch']: note for note in detail['notes']}

    def test_two_note_rehearsal(self):
        record = self.build_source()
        self.open_target()
        start = self.start(record, [2, 1])
        self.assertEqual(start, {'lesson': TARGET, 'request': 'show', 'action': 'start',
                                 'record': record, 'on_numbers': [2, 1], 'policy': 'continuous'})
        self.assertEqual(self.step('s1', 1)['output_ids'], [1])
        self.assertEqual(self.step('s2', 2)['output_ids'], [2])
        # 示范的 60 正响着，甲席按了又松开同音：A1 接管（连续口径无边沿），A2 释 60。
        self.assert_applied(self.target_action('A1'), 3, [])
        self.assert_applied(self.target_release('A2', 'A1'), 4, [3])
        self.assertEqual(self.step('s3', 3)['output_ids'], [])
        self.assertEqual(self.step('s4', 4)['output_ids'], [4])

        detail = self.read_demo()
        self.assertIsNone(detail['next_step'])
        self.assertEqual(detail['policy'], 'continuous')
        notes = self.note_by_pitch(detail)
        self.assertEqual(notes[60]['status'], 'taken_over')
        self.assertEqual(notes[60]['takeover'], {'request': 'A1', 'acceptance': 3})
        self.assertEqual(notes[60]['audition_output_ids'], [1])
        self.assertEqual(notes[62]['status'], 'complete')
        self.assertEqual(notes[62]['audition_output_ids'], [2, 4])
        self.assertEqual(notes[62]['takeover'], None)

        sealed = self.close_target()
        result = self.read_record(sealed['record'])
        self.assertEqual(self.sound_events(result), [
            (1, 60, 'on', 's1'), (2, 62, 'on', 's2'), (3, 60, 'off', 'A2'), (4, 62, 'off', 's4'),
        ])
        self.assertEqual(result['timeline'][0]['source'], 'audition')
        self.assertEqual(result['audition'], detail)
        # 原收场号与逐音结局固定在封件里
        self.assertEqual(result['audition']['record'], record)
        self.assertEqual(self.note_by_pitch(result['audition'])[60]['on_number'], 1)
        self.assertEqual(self.note_by_pitch(result['audition'])[62]['off_number'], 4)

    def test_skip_pair_when_live_note_sustained(self):
        record = self.build_source()
        self.open_target()
        self.target_action('A1')
        self.target_pedal('P1', 'down')
        self.target_release('A2', 'A1')
        self.start(record, [1, 2])
        self.assertEqual(self.step('s1', 1)['output_ids'], [])
        self.assertEqual(self.step('s2', 2)['output_ids'], [2])
        self.assertEqual(self.step('s3', 3)['output_ids'], [])
        self.assertEqual(self.step('s4', 4)['output_ids'], [3])
        self.target_pedal('P2', 'up')
        notes = self.note_by_pitch(self.read_demo())
        self.assertEqual(notes[60]['status'], 'skipped')
        self.assertEqual(notes[60]['audition_output_ids'], [])
        self.assertEqual(notes[62]['status'], 'complete')
        result = self.read_record(self.close_target()['record'])
        self.assertEqual(self.sound_events(result), [
            (1, 60, 'on', 'A1'), (2, 62, 'on', 's2'), (3, 62, 'off', 's4'), (4, 60, 'off', 'P2'),
        ])

    def test_pedal_extends_taken_over_note(self):
        record = self.build_source()
        self.open_target()
        self.start(record, [1, 2])
        self.step('s1', 1)
        self.step('s2', 2)
        self.target_action('A1')
        self.target_pedal('P1', 'down')
        self.target_release('A2', 'A1')
        self.assertEqual(self.step('s3', 3)['output_ids'], [])
        self.assertEqual(self.step('s4', 4)['output_ids'], [3])
        self.assertEqual(self.close_target(status=409), {'error': 'piano_sounding'})
        self.assert_applied(self.target_pedal('P2', 'up'), 8, [4])
        result = self.read_record(self.close_target()['record'])
        self.assertEqual(self.sound_events(result), [
            (1, 60, 'on', 's1'), (2, 62, 'on', 's2'), (3, 62, 'off', 's4'), (4, 60, 'off', 'P2'),
        ])
        self.assertEqual(self.note_by_pitch(result['audition'])[60]['status'], 'taken_over')

    def test_close_blocked_until_demo_complete(self):
        record = self.build_source()
        self.open_target()
        self.start(record, [1, 2])
        self.step('s1', 1)
        self.assertEqual(self.close_target(status=409), {'error': 'audition_incomplete'})
        self.step('s2', 2)
        self.step('s3', 3)
        self.assertEqual(self.close_target(status=409), {'error': 'audition_incomplete'})
        self.step('s4', 4)
        self.assertEqual(self.close_target(status=200)['record'], 2)

    def test_replay_and_conflicts(self):
        record = self.build_source()
        self.open_target()
        start = self.start(record, [1, 2])
        first = self.step('s1', 1)
        # 同号同参复领
        self.assertEqual(self.start(record, [1, 2]), start)
        self.assertEqual(self.step('s1', 1), first)
        # 同号异参
        self.assertEqual(self.start(record, [2, 1], status=409), {'error': 'request_conflict'})
        self.assertEqual(self.step('s1', 2, status=409), {'error': 'request_conflict'})
        # 每课最多开一段
        self.assertEqual(self.start(record, [1, 2], request='again', status=409), {'error': 'audition_conflict'})
        # 步骤越序
        self.assertEqual(self.step('sX', 3, status=409), {'error': 'step_out_of_order'})
        self.step('s2', 2)
        self.step('s3', 3)
        self.step('s4', 4)
        # 走完后再越序
        self.assertEqual(self.step('s5', 4, status=409), {'error': 'step_out_of_order'})
        # 课已封，成功写入仍凭同号同参复领
        self.close_target()
        self.assertEqual(self.start(record, [1, 2]), start)
        self.assertEqual(self.step('s4', 4)['step'], 4)
        # 新课次失格
        self.assertEqual(self.start(record, [1, 2], request='late', status=409), {'error': 'lesson_closed'})

    def test_not_found_cases(self):
        record = self.build_source()
        self.open_target()
        self.assertEqual(self.start(99, [1, 2], status=404), {'error': 'record_not_found'})
        self.assertEqual(self.start(record, [1, 9], status=404), {'error': 'on_number_not_found'})
        self.assertEqual(self.start(record, [1, 1], status=409), {'error': 'invalid_audition_pair'})
        self.assertEqual(self.start(record, [1, 2], lesson='ghost', status=404), {'error': 'lesson_not_found'})
        self.assertEqual(self.read_demo(request='absent', status=404), {'error': 'audition_not_found'})
        self.assertEqual(self.step('z1', 1, lesson='evening', status=404), {'error': 'lesson_not_found'})

    def test_read_progress(self):
        record = self.build_source()
        self.open_target()
        self.start(record, [1, 2])
        detail = self.read_demo()
        self.assertEqual(detail['next_step'], 1)
        self.assertEqual([n['status'] for n in detail['notes']], ['waiting', 'waiting'])
        self.step('s1', 1)
        detail = self.read_demo()
        self.assertEqual(detail['next_step'], 2)
        notes = self.note_by_pitch(detail)
        self.assertEqual(notes[60]['status'], 'sounding')
        self.assertEqual(notes[62]['status'], 'waiting')

    def test_takeover_survives_lost_reply_and_restart(self):
        record = self.build_source()
        self.open_target()
        self.start(record, [1, 2])
        self.step('s1', 1)
        self.step('s2', 2)
        self.controls.drop_reply(TARGET, 'A1')
        pending = self.target_action('A1', status=202)
        self.assertEqual(pending['status'], 'pending')
        committed = self.controls.discarded_reply(TARGET, 'A1')
        self.assert_applied(committed, 3, [])
        self.live.restart_office()
        self.live.restart_piano()
        # 重投原请求复领首次结局，接管不重复
        self.assertEqual(self.target_action('A1'), committed)
        detail = self.read_demo()
        self.assertEqual(self.note_by_pitch(detail)[60]['takeover'], {'request': 'A1', 'acceptance': 3})
        self.assert_applied(self.target_release('A2', 'A1'), 4, [3])
        self.step('s3', 3)
        self.step('s4', 4)
        result = self.read_record(self.close_target()['record'])
        self.assertEqual(self.note_by_pitch(result['audition'])[60]['status'], 'taken_over')

    def test_normal_lesson_has_no_audition_key(self):
        self.prepare()
        self.action('A1')
        self.release('A2', 'A1')
        result = self.read_record(self.close_lesson()['record'])
        self.assertNotIn('audition', result)

    def test_taken_over_note_may_sound_again(self):
        record = self.build_source()
        self.open_target()
        self.start(record, [1, 2])
        self.step('s1', 1)
        self.step('s2', 2)
        self.target_action('A1')
        self.target_release('A2', 'A1')
        # 接管音再次起音，旧示范尾步只推进进度
        self.assert_applied(self.target_action('A3'), 5, [4])
        self.assertEqual(self.step('s3', 3)['output_ids'], [])
        self.assertEqual(self.step('s4', 4)['output_ids'], [5])
        self.assertEqual(self.close_target(status=409), {'error': 'piano_sounding'})
        self.assert_applied(self.target_release('A4', 'A3'), 8, [6])
        result = self.read_record(self.close_target()['record'])
        self.assertEqual(self.sound_events(result), [
            (1, 60, 'on', 's1'), (2, 62, 'on', 's2'), (3, 60, 'off', 'A2'),
            (4, 60, 'on', 'A3'), (5, 62, 'off', 's4'), (6, 60, 'off', 'A4'),
        ])
        self.assertEqual(self.note_by_pitch(result['audition'])[60]['status'], 'taken_over')

    def test_invalid_fields(self):
        record = self.build_source()
        self.open_target()
        base = {'lesson': TARGET, 'request': 'show', 'action': 'start', 'record': record, 'on_numbers': [1, 2]}
        self.assertEqual(self.audition({'lesson': TARGET, 'request': 'show', 'action': 'start'}, status=400),
                         {'error': 'invalid_fields'})
        self.assertEqual(self.audition({**base, 'on_numbers': [1]}, status=400), {'error': 'invalid_on_numbers'})
        self.assertEqual(self.audition({**base, 'on_numbers': [1, 'x']}, status=400), {'error': 'integer_required'})
        self.assertEqual(self.audition({**base, 'record': 'r'}, status=400), {'error': 'integer_required'})
        self.assertEqual(self.audition({'lesson': TARGET, 'request': 'show', 'action': 'bogus'}, status=400),
                         {'error': 'invalid_action'})
        self.assertEqual(self.audition({'lesson': TARGET, 'request': 's', 'action': 'step', 'step': '1'}, status=400),
                         {'error': 'integer_required'})
