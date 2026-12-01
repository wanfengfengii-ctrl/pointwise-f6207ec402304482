from concurrent.futures import ThreadPoolExecutor

from tests.support import ClassroomTest


class PlayTests(ClassroomTest):
    def test_solo(self):
        self.prepare()
        on = self.action('A1')
        off = self.release('A2', 'A1')
        self.assert_applied(on, 1, [1])
        self.assert_applied(off, 2, [2])
        self.assertEqual(self.receipt('A1'), on)
        self.assertEqual(self.receipt('A2'), off)
        self.assertEqual(self.sound_events(self.read_record(self.close_lesson()['record'])), [
            (1, 60, 'on', 'A1'), (2, 60, 'off', 'A2'),
        ])

    def test_shared_key_and_pedal(self):
        self.prepare()
        self.assert_applied(self.action('A1'), 1, [1])
        self.assert_applied(self.action('B1', seat='B', key=9), 2, [])
        self.assert_applied(self.release('A2', 'A1'), 3, [])
        self.assertEqual(self.receipt('A2')['output_ids'], [], '乙仍在按住同一实际键')
        self.assert_applied(self.pedal('P1', 'down'), 4, [])
        self.assert_applied(self.release('B2', 'B1', seat='B', key=9), 5, [])
        self.assertEqual(self.receipt('B2')['output_ids'], [], '踏板仍在延续音高 60')
        self.assert_applied(self.pedal('P2', 'up'), 6, [2])
        record = self.read_record(self.close_lesson()['record'])
        self.assertEqual(self.sound_events(record), [(1, 60, 'on', 'A1'), (2, 60, 'off', 'P2')])
        pair, = record['pairs']
        self.assertEqual((pair['on_request'], pair['off_request'], pair['off_source']), ('A1', 'P2', 'pedal'))

    def test_wrong_press(self):
        self.prepare()
        on = self.action('A1')
        self.assertEqual(self.release('bad-seat', 'A1', seat='B', key=9, status=409), {'error': 'invalid_press_reference'})
        self.assertEqual(self.release('bad-key', 'A1', key=6, status=409), {'error': 'invalid_press_reference'})
        self.assertEqual(self.receipt('bad-seat', status=404), {'error': 'request_not_found'})
        self.assertEqual(self.receipt('A1'), on)
        self.assertEqual(self.close_lesson(status=409), {'error': 'piano_sounding'})
        self.assert_applied(self.release('A2', 'A1'), 2, [2])

    def test_lost_reply(self):
        self.prepare()
        self.controls.drop_reply('evening', 'A1')
        pending = self.action('A1', status=202)
        self.assertEqual(pending, {'lesson': 'evening', 'request': 'A1', 'status': 'pending'})
        self.assertEqual(self.receipt('A1', status=202), pending)
        committed = self.controls.discarded_reply('evening', 'A1')
        self.assert_applied(committed, 1, [1])
        self.live.restart_office()
        self.assertEqual(self.action('A1', key=6, status=409), {'error': 'request_conflict'})
        self.assertEqual(self.receipt('A1', status=202), pending)
        self.assertEqual(self.action('A1'), committed)
        self.assertEqual(self.receipt('A1'), committed)
        self.assert_applied(self.release('A2', 'A1'), 2, [2])
        self.assertEqual(self.sound_events(self.read_record(self.close_lesson()['record'])), [
            (1, 60, 'on', 'A1'), (2, 60, 'off', 'A2'),
        ])

    def test_same_seat_presses(self):
        self.prepare()
        self.assert_applied(self.action('A1'), 1, [1])
        self.assert_applied(self.action('A2'), 2, [])
        first = self.release('A3', 'A1')
        second = self.release('A4', 'A2')
        self.assert_applied(first, 3, [])
        self.assert_applied(second, 4, [2])
        self.assertEqual(self.receipt('A3'), first)
        self.assertEqual(self.receipt('A4'), second)
        self.assertEqual(self.sound_events(self.read_record(self.close_lesson()['record'])), [
            (1, 60, 'on', 'A1'), (2, 60, 'off', 'A4'),
        ])

    def test_pedal_first(self):
        self.prepare()
        self.assert_applied(self.action('A1'), 1, [1])
        pause = self.controls.pause('evening', 'A2')
        with ThreadPoolExecutor(max_workers=1) as pool:
            release = pool.submit(self.release, 'A2', 'A1')
            try:
                self.assertTrue(pause.arrived.wait(6))
                self.assertEqual(self.receipt('A2', status=202)['status'], 'pending')
                self.assert_applied(self.pedal('P1', 'down'), 2, [])
            finally:
                pause.resume.set()
            self.assert_applied(release.result(timeout=10), 3, [])
        self.assertEqual(self.receipt('A2')['output_ids'], [])
        self.assert_applied(self.pedal('P2', 'up'), 4, [2])
        first = self.read_record(self.close_lesson()['record'])
        self.assertEqual(self.sound_events(first), [(1, 60, 'on', 'A1'), (2, 60, 'off', 'P2')])
        self.office('/lesson/open', {'lesson': 'reverse', 'revision': 'R1', 'seats': ['A']})
        self.assert_applied(self.action('A1', lesson='reverse'), 1, [1])
        self.assert_applied(self.release('A2', 'A1', lesson='reverse'), 2, [2])
        self.assert_applied(self.pedal('P1', 'down', lesson='reverse'), 3, [])
        self.assert_applied(self.pedal('P2', 'up', lesson='reverse'), 4, [])
        reverse = self.read_record(self.close_lesson(lesson='reverse')['record'])
        self.assertEqual(self.sound_events(reverse), [(1, 60, 'on', 'A1'), (2, 60, 'off', 'A2')])

    def test_pedal_up_with_holder(self):
        self.prepare()
        self.assert_applied(self.action('A1'), 1, [1])
        self.assert_applied(self.pedal('P1', 'down'), 2, [])
        self.assert_applied(self.release('A2', 'A1'), 3, [])
        self.assert_applied(self.action('B1', seat='B', key=9), 4, [])
        self.assert_applied(self.pedal('P2', 'up'), 5, [])
        self.assertEqual(self.close_lesson(status=409), {'error': 'piano_sounding'})
        self.assert_applied(self.release('B2', 'B1', seat='B', key=9), 6, [2])
        self.assertEqual(self.sound_events(self.read_record(self.close_lesson()['record'])), [
            (1, 60, 'on', 'A1'), (2, 60, 'off', 'B2'),
        ])

    def test_multi_sustain(self):
        self.prepare()
        self.assert_applied(self.pedal('P1', 'down'), 1, [])
        self.assert_applied(self.action('A1', key=6), 2, [1])
        self.assert_applied(self.action('A2'), 3, [2])
        self.assert_applied(self.release('A3', 'A1', key=6), 4, [])
        self.assert_applied(self.release('A4', 'A2'), 5, [])
        self.live.restart_piano()
        self.assert_applied(self.pedal('P2', 'up'), 6, [3, 4])
        record = self.read_record(self.close_lesson()['record'])
        self.assertEqual(self.sound_events(record), [
            (1, 62, 'on', 'A1'), (2, 60, 'on', 'A2'), (3, 60, 'off', 'P2'), (4, 62, 'off', 'P2'),
        ])
        self.assertEqual([event['acceptance'] for event in record['timeline']], [2, 3, 6, 6])

    def test_replay_after_repress(self):
        self.prepare()
        self.assert_applied(self.action('A1'), 1, [1])
        self.controls.drop_reply('evening', 'A2')
        pending = self.release('A2', 'A1', status=202)
        self.assertEqual(pending, self.receipt('A2', status=202))
        committed = self.controls.discarded_reply('evening', 'A2')
        self.assert_applied(committed, 2, [2])
        self.assert_applied(self.action('A3'), 3, [3])
        self.live.restart_office()
        self.assertEqual(self.release('A2', 'A1'), committed)
        self.assertEqual(self.receipt('A2'), committed)
        self.assertEqual(self.release('A2', 'A3', status=409), {'error': 'request_conflict'})
        self.assertEqual(self.close_lesson(status=409), {'error': 'piano_sounding'})
        self.assert_applied(self.release('A4', 'A3'), 4, [4])
        record = self.read_record(self.close_lesson()['record'])
        self.assertEqual(self.sound_events(record), [
            (1, 60, 'on', 'A1'), (2, 60, 'off', 'A2'), (3, 60, 'on', 'A3'), (4, 60, 'off', 'A4'),
        ])

    def test_unknown_request(self):
        self.prepare()
        self.assertEqual(self.receipt('absent', status=404), {'error': 'request_not_found'})
        self.assertEqual(self.receipt('absent', lesson='unknown', status=404), {'error': 'request_not_found'})

    def test_duplicate_release_cannot_affect_new_press(self):
        self.prepare()
        self.action('A1')
        self.release('A2', 'A1')
        self.action('A3')
        rejected = self.release('A4', 'A1')
        self.assertEqual(rejected, {'source': 'desk', 'lesson': 'evening', 'request': 'A4',
                                    'status': 'rejected', 'error': 'press_not_active', 'acceptance': 4, 'output_ids': []})
        self.assertEqual(self.release('A4', 'A1'), rejected)
        self.assertEqual(self.receipt('A4'), rejected)
        self.assert_applied(self.release('A5', 'A3'), 5, [4])

    def test_concurrent_same_request(self):
        self.prepare()
        pause = self.controls.pause('evening', 'A1')
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.action, 'A1')
            try:
                self.assertTrue(pause.arrived.wait(6))
                self.assertEqual(self.receipt('A1', status=202)['status'], 'pending')
                same_request = self.action('A1')
                self.assert_applied(same_request, 1, [1])
            finally:
                pause.resume.set()
            self.assertEqual(first.result(timeout=10), same_request)
        self.assert_applied(self.release('A2', 'A1'), 2, [2])
