from concurrent.futures import ThreadPoolExecutor

from lesson.sessions import connect
from tests.support import ClassroomTest


class ReviewTests(ClassroomTest):
    def test_active_key_blocks_close(self):
        self.prepare()
        self.action('A1')
        self.assertEqual(self.close_lesson(status=409), {'error': 'piano_sounding'})
        self.assertEqual(self.office('/review/read', {'record': 1}, status=404), {'error': 'record_not_found'})
        self.assert_applied(self.release('A2', 'A1'), 2, [2])
        self.assertEqual(self.close_lesson()['record'], 1)

    def test_reopen_receipt(self):
        self.prepare()
        self.action('A1')
        self.release('A2', 'A1')
        sealed = self.close_lesson()
        first = self.read_record(sealed['record'])
        self.assertEqual(self.sound_events(first), [(1, 60, 'on', 'A1'), (2, 60, 'off', 'A2')])
        self.live.restart_office()
        self.live.restart_piano()
        self.assertEqual(self.close_lesson(), sealed)
        self.assertEqual(self.read_record(sealed['record']), first)
        self.assertEqual(first['pairs'], [{
            'pitch': 60, 'on_number': 1, 'on_source': 'desk', 'on_request': 'A1',
            'off_number': 2, 'off_source': 'desk', 'off_request': 'A2',
        }])

    def test_pending_only(self):
        self.prepare()
        self.action('A1')
        self.controls.drop_reply('evening', 'A2')
        self.release('A2', 'A1', status=202)
        self.assert_applied(self.controls.discarded_reply('evening', 'A2'), 2, [2])
        self.assertEqual(self.receipt('A2', status=202)['status'], 'pending')
        self.assertEqual(self.close_lesson(status=409), {'error': 'pending_actions'})
        self.assertEqual(self.office('/review/read', {'record': 1}, status=404), {'error': 'record_not_found'})
        self.assert_applied(self.release('A2', 'A1'), 2, [2])
        self.assertEqual(self.close_lesson()['record'], 1)

    def test_sustain_only(self):
        self.prepare()
        self.action('A1')
        self.pedal('P1', 'down')
        self.assert_applied(self.release('A2', 'A1'), 3, [])
        self.assertEqual(self.close_lesson(status=409), {'error': 'piano_sounding'})
        self.assert_applied(self.pedal('P2', 'up'), 4, [2])
        self.assertEqual(self.sound_events(self.read_record(self.close_lesson()['record'])), [
            (1, 60, 'on', 'A1'), (2, 60, 'off', 'P2'),
        ])

    def test_after_close(self):
        self.prepare()
        on = self.action('A1')
        off = self.release('A2', 'A1')
        down = self.pedal('P1', 'down')
        sealed = self.close_lesson()
        fixed = self.read_record(sealed['record'])
        self.assertEqual(self.pedal('P1', 'down'), down)
        self.assertEqual(self.pedal('P1', 'up', status=409), {'error': 'request_conflict'})
        self.assertEqual(self.pedal('P2', 'up', status=409), {'error': 'lesson_closed'})
        self.assertEqual(self.action('A3', status=409), {'error': 'lesson_closed'})
        self.assertEqual(self.action('A1', key=6, status=409), {'error': 'request_conflict'})
        self.assertEqual(self.action('A1'), on)
        self.assertEqual(self.release('A2', 'A1'), off)
        self.assertEqual(self.receipt('A2'), off)
        self.assertEqual(self.close_lesson(), sealed)
        self.assertEqual(self.close_lesson(request='new', status=409), {'error': 'lesson_closed'})
        self.assertEqual(self.read_record(sealed['record']), fixed)

    def test_output_order(self):
        self.prepare()
        self.action('A1', key=6)
        self.action('A2')
        self.release('A3', 'A1', key=6)
        self.release('A4', 'A2')
        record_id = self.close_lesson()['record']
        self.live.restart_office()
        record = self.read_record(record_id)
        self.assertEqual(self.sound_events(record), [
            (1, 62, 'on', 'A1'), (2, 60, 'on', 'A2'), (3, 62, 'off', 'A3'), (4, 60, 'off', 'A4'),
        ])

    def test_pair_by_pitch(self):
        self.prepare()
        self.action('A1', key=6)
        self.action('A2')
        self.release('A3', 'A2')
        self.release('A4', 'A1', key=6)
        record_id = self.close_lesson()['record']
        self.live.restart_office()
        result = self.read_record(record_id)
        self.assertEqual(self.sound_events(result), [
            (1, 62, 'on', 'A1'), (2, 60, 'on', 'A2'), (3, 60, 'off', 'A3'), (4, 62, 'off', 'A4'),
        ])
        self.assertEqual(result['pairs'], [
            {'pitch': 62, 'on_number': 1, 'on_source': 'desk', 'on_request': 'A1',
             'off_number': 4, 'off_source': 'desk', 'off_request': 'A4'},
            {'pitch': 60, 'on_number': 2, 'on_source': 'desk', 'on_request': 'A2',
             'off_number': 3, 'off_source': 'desk', 'off_request': 'A3'},
        ])

    def test_empty_record(self):
        self.prepare()
        sealed = self.close_lesson()
        self.assertEqual(self.read_record(sealed['record']), {
            'record': sealed['record'], 'lesson': 'evening', 'request': 'finish', 'timeline': [], 'pairs': [],
        })

    def test_unknown_release(self):
        self.assertEqual(self.office('/review/read', {'record': 99}, status=404), {'error': 'record_not_found'})

    def test_inconsistent_output_rolls_back_close(self):
        self.prepare()
        self.action('A1')
        self.release('A2', 'A1')
        with connect(self.live.storage.piano, write=True) as db:
            db.execute('DELETE FROM piano_outputs WHERE lesson = ? AND number = ?', ('evening', 2))
        self.assertEqual(self.close_lesson(status=500), {'error': 'unpaired_output'})
        self.assertEqual(self.office('/review/read', {'record': 1}, status=404), {'error': 'record_not_found'})
        self.assertEqual(self.office('/lesson/open', self.lesson_sample['open'])['status'], 'open')
        self.assertEqual(self.receipt('A2')['output_ids'], [2])

    def test_in_flight_press_blocks_close_before_piano_receives_it(self):
        self.prepare()
        pause = self.controls.pause('evening', 'A1')
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.action, 'A1')
            try:
                self.assertTrue(pause.arrived.wait(6))
                self.assertEqual(self.receipt('A1', status=202)['status'], 'pending')
                self.assertEqual(self.close_lesson(status=409), {'error': 'pending_actions'})
            finally:
                pause.resume.set()
            self.assert_applied(pending.result(timeout=10), 1, [1])
        self.assert_applied(self.release('A2', 'A1'), 2, [2])
        self.assertEqual(self.close_lesson()['record'], 1)
