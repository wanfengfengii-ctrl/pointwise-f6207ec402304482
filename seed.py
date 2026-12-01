import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.dispatch import post_json
from lesson.http import initialize_directory, serve
from lesson.opening import open_lesson
from lesson.sessions import connect
from score.drafts import Problem, get_draft, json_text, parse_draft
from score.revisions import get_revision, release_revision


EXAMPLES = Path(__file__).resolve().parent / 'examples'


def read_examples():
    return tuple(json.loads((EXAMPLES / name).read_text(encoding='utf-8')) for name in ('score.json', 'lesson.json'))


def initialize_sample(directory):
    score, lesson = read_examples()
    sample = parse_draft(score['draft'], score['seats'])
    revision_id = score['revision']
    storage = initialize_directory(directory)
    with connect(storage.office, write=True) as db:
        existing = get_revision(db, revision_id)
        if existing is None:
            current = get_draft(db, sample.draft)
            if current is not None and current != sample:
                raise Problem('sample_dependency_conflict', 409)
        elif (existing.draft, existing.source) != (sample.draft, sample.seats):
            raise Problem('sample_dependency_conflict', 409)
        revision = release_revision(db, sample, revision_id)
        session = open_lesson(db, lesson['open']['lesson'], lesson['open']['revision'], lesson['open']['seats'])
    return {'draft': sample.draft, 'revision': revision.revision, 'lesson': session.lesson, 'status': session.status}


def _request(port, path, body):
    status, result = post_json(port, path, body)
    if status != 200:
        raise RuntimeError(f'{path} returned {status}: {result}')
    return result


def _check(label, actual, expected):
    if actual != expected:
        raise RuntimeError(f'{label}: expected {expected!r}, got {actual!r}')


def demo():
    score, lesson = read_examples()
    with TemporaryDirectory(prefix='classroom-demo-') as directory:
        initialize_sample(directory)
        with serve(directory) as classroom:
            office = classroom.office_port
            revision = _request(office, '/score/release', score)
            session = _request(office, '/lesson/open', lesson['open'])
            expected_mapping = {'A': {'4': 60, '6': 62}, 'B': {'9': 60}}
            _check('frozen mapping', revision['mapping'], expected_mapping)
            _check('bound revision', session['revision'], 'R1')
            observed = {}
            acceptance = []
            for step in lesson['performance']:
                local = step['path'] == '/piano/pedal'
                port = classroom.piano_port if local else office
                result = _request(port, step['path'], step['body'])
                request = step['body']['request']
                _check('action status', result['status'], 'applied')
                if not local:
                    receipt = _request(office, '/desk/receipt', {'lesson': session['lesson'], 'request': request})
                    _check('original receipt', receipt, result)
                observed[request] = result['output_ids']
                acceptance.append(result['acceptance'])
            expected = {'A1': [1], 'B1': [], 'A2': [], 'P1': [], 'B2': [], 'P2': [2]}
            _check('request outputs', observed, expected)
            _check('piano acceptance order', acceptance, [1, 2, 3, 4, 5, 6])
            sealed = _request(office, '/lesson/close', lesson['close'])
            classroom.restart_office()
            record = _request(classroom.office_port, '/review/read', {'record': sealed['record']})
            actual_timeline = [[e['number'], e['kind'], e['pitch'], e['request']] for e in record['timeline']]
            expected_timeline = [[1, 'on', 60, 'A1'], [2, 'off', 60, 'P2']]
            _check('fixed timeline', actual_timeline, expected_timeline)
            _check('note pair', record['pairs'], [{
                'pitch': 60, 'on_number': 1, 'on_source': 'desk', 'on_request': 'A1',
                'off_number': 2, 'off_source': 'pedal', 'off_request': 'P2',
            }])
            print(json_text({'mapping': revision['mapping'], 'receipts': observed, 'record': record}))
            print('POINTWISE_SCENARIO ' + json_text({
                'case_id': 'v4', 'input': lesson['performance'], 'expected': expected, 'actual': observed,
                'downstream_expected': expected_timeline, 'downstream_actual': actual_timeline,
                'code_paths': ['desk/dispatch.py', 'piano/admission.py', 'piano/keys.py', 'piano/pedal.py', 'review/releases.py'],
                'oracle': '58+2 和 65-5 都等于 60。B1 在 A2 后仍持有，B2 后踏板继续延音，P2 才释音。',
            }))


def main():
    parser = argparse.ArgumentParser(description='Initialize or demonstrate the classroom')
    commands = parser.add_subparsers(dest='command', required=True)
    initialize = commands.add_parser('init')
    initialize.add_argument('directory', type=Path)
    commands.add_parser('demo')
    args = parser.parse_args()
    if args.command == 'demo':
        demo()
        return
    try:
        print(json_text(initialize_sample(args.directory)))
    except Problem as exc:
        parser.exit(1, f'{exc.code}\n')


if __name__ == '__main__':
    main()
