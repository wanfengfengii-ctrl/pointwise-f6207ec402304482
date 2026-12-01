from copy import deepcopy

from score.drafts import Problem, json_text
from seed import initialize_sample
from tests.support import ClassroomTest


class PreparationTests(ClassroomTest):
    def test_transposed_seats(self):
        revision, session = self.prepare()
        expected = {'A': {'4': 60, '6': 62}, 'B': {'9': 60}}
        self.assertEqual(revision['mapping'], expected)
        self.assertEqual(session, {'lesson': 'evening', 'revision': 'R1', 'seats': ['A', 'B'], 'status': 'open'})
        self.assert_applied(self.action('A1'), 1, [1])
        self.assert_applied(self.action('B1', seat='B', key=9), 2, [])
        self.assert_applied(self.release('A2', 'A1'), 3, [])
        self.assert_applied(self.release('B2', 'B1', seat='B', key=9), 4, [2])
        record = self.read_record(self.close_lesson()['record'])
        downstream = {'revision': session['revision'], 'events': [list(row) for row in self.sound_events(record)]}
        expected_downstream = {'revision': 'R1', 'events': [[1, 60, 'on', 'A1'], [2, 60, 'off', 'B2']]}
        self.assertEqual(downstream, expected_downstream)
        print('POINTWISE_SCENARIO ' + json_text({
            'case_id': 'v1', 'input': self.score, 'expected': expected, 'actual': revision['mapping'],
            'downstream_expected': expected_downstream, 'downstream_actual': downstream,
            'code_paths': ['score/transpose.py', 'score/revisions.py', 'lesson/seats.py', 'piano/admission.py', 'review/releases.py'],
            'oracle': '逐席手算 58+2=60、60+2=62、65-5=60，两个输入键共同持有同一实际键。',
        }))

    def test_out_of_range(self):
        healthy, _ = self.prepare()
        for original, shift in ((72, 1), (48, -1)):
            with self.subTest(original=original, shift=shift):
                invalid = {'draft': 'D1', 'revision': 'bad', 'seats': {'A': {'shift': shift, 'keys': {'4': original}}}}
                self.assertEqual(self.office('/score/release', invalid, status=400), {'error': 'pitch_out_of_range'})
                self.assertEqual(self.office('/lesson/open', {
                    'lesson': 'unmade', 'revision': 'bad', 'seats': ['A'],
                }, status=404), {'error': 'revision_not_found'})
        self.assertEqual(self.office('/score/draft', {'draft': 'D1'})['seats'], self.score['seats'])
        self.assertEqual(self.office('/score/release', self.score), healthy)
        boundaries = {
            'draft': 'bounds', 'revision': 'bounds', 'seats': {'A': {'shift': 0, 'keys': {'1': 48, '2': 72}}},
        }
        self.assertEqual(self.office('/score/release', boundaries)['mapping'], {'A': {'1': 48, '2': 72}})

    def test_bound_revision(self):
        self.office('/score/release', self.score)
        changed = deepcopy(self.score)
        changed['revision'] = 'R2'
        changed['seats']['B']['shift'] = -4
        second = self.office('/score/release', changed)
        self.assertEqual(second['mapping']['B']['9'], 61)
        session = self.office('/lesson/open', self.lesson_sample['open'])
        self.assertEqual(session['revision'], 'R1')
        self.assert_applied(self.action('A1'), 1, [1])
        self.assert_applied(self.action('B1', seat='B', key=9), 2, [])
        self.assert_applied(self.release('A2', 'A1'), 3, [])
        self.assert_applied(self.release('B2', 'B1', seat='B', key=9), 4, [2])
        record = self.read_record(self.close_lesson()['record'])
        self.assertEqual(self.sound_events(record), [(1, 60, 'on', 'A1'), (2, 60, 'off', 'B2')])

    def test_invalid_open(self):
        for revision, seats, status, error in (
            ('absent', ['A'], 404, 'revision_not_found'),
            ('R1', ['A', 'unconfigured'], 400, 'seat_not_configured'),
        ):
            self.office('/score/release', self.score)
            attempt = {'lesson': 'evening', 'revision': revision, 'seats': seats}
            self.assertEqual(self.office('/lesson/open', attempt, status=status), {'error': error})
            self.assertEqual(self.action('A1', status=404), {'error': 'lesson_not_found'})
        only_a = {'lesson': 'evening', 'revision': 'R1', 'seats': ['A']}
        self.assertEqual(self.office('/lesson/open', only_a)['seats'], ['A'])
        self.assertEqual(self.action('B1', seat='B', key=9, status=403), {'error': 'seat_not_assigned'})
        self.assertEqual(self.action('bad-key', key=9, status=400), {'error': 'key_not_configured'})
        self.assertEqual(self.office('/lesson/open', self.lesson_sample['open'], status=409), {'error': 'lesson_conflict'})

    def test_incomplete_and_noninteger_draft(self):
        for part, error in (
            ({'keys': {'4': 58}}, 'invalid_fields'),
            ({'keys': {'4': 58}, 'shift': True}, 'integer_required'),
            ({'keys': {'4': 58.5}, 'shift': 2}, 'integer_required'),
            ({'keys': {}, 'shift': 2}, 'invalid_key_domain'),
        ):
            with self.subTest(part=part):
                body = {'draft': 'incomplete', 'revision': 'invalid', 'seats': {'A': part}}
                self.assertEqual(self.office('/score/release', body, status=400), {'error': error})
                self.assertEqual(self.office('/score/draft', {'draft': 'incomplete'}, status=404), {'error': 'draft_not_found'})

    def test_seed_reuse(self):
        expected = {'draft': 'D1', 'revision': 'R1', 'lesson': 'evening', 'status': 'open'}
        self.assertEqual(initialize_sample(self.directory), expected)
        self.assertEqual(initialize_sample(self.directory), expected)
        edited = deepcopy(self.score['seats'])
        edited['A']['keys']['4'] = 59
        self.office('/score/draft', {'draft': 'D1', 'seats': edited})
        first = self.action('A1')
        self.assert_applied(first, 1, [1])
        self.release('A2', 'A1')
        close = self.close_lesson()
        record = self.read_record(close['record'])
        self.live.restart_office()
        self.live.restart_piano()
        self.assertEqual(initialize_sample(self.directory), {**expected, 'status': 'closed'})
        self.assertEqual(self.office('/score/draft', {'draft': 'D1'})['seats'], edited)
        self.assertEqual(self.receipt('A1'), first)
        self.assertEqual(self.close_lesson(), close)
        self.assertEqual(self.read_record(close['record']), record)
        self.assertEqual(self.sound_events(record), [(1, 60, 'on', 'A1'), (2, 60, 'off', 'A2')])

    def test_seed_dependency_conflict_preserves_edited_draft(self):
        edited = deepcopy(self.score['seats'])
        edited['B']['shift'] = -3
        self.office('/score/draft', {'draft': 'D1', 'seats': edited})
        with self.assertRaisesRegex(Problem, '^sample_dependency_conflict$'):
            initialize_sample(self.directory)
        self.assertEqual(self.office('/score/draft', {'draft': 'D1'})['seats'], edited)
        self.assertEqual(self.office('/lesson/open', self.lesson_sample['open'], status=404), {'error': 'revision_not_found'})
        self.office('/score/draft', {'draft': 'D1', 'seats': self.score['seats']})
        self.office('/score/release', self.score)
        self.office('/score/draft', {'draft': 'D1', 'seats': edited})
        self.assertEqual(initialize_sample(self.directory)['status'], 'open')
        self.assertEqual(self.office('/score/draft', {'draft': 'D1'})['seats'], edited)
