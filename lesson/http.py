import argparse
import json
import logging
import secrets
import sqlite3
import threading
from contextlib import closing, contextmanager
from dataclasses import asdict
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from desk import ledger
from desk.dispatch import post_json
from desk.http import handle_action, handle_receipt
from lesson import sessions
from lesson.closing import close_lesson
from lesson.opening import open_lesson
from lesson.sessions import Storage, connect, lesson_gate
from piano import audition, journal, keys, outputs, pedal
from piano.http import handle_audition, handle_pedal, handle_remote_action
from review import releases
from review.http import handle_read
from score import drafts, revisions
from score.drafts import Problem, fields, identifier, json_text
from score.http import handle_draft, handle_release


HOST = '127.0.0.1'
MAX_BODY = 64 * 1024
LOGGER = logging.getLogger(__name__)


def initialize_directory(directory):
    Path(directory).mkdir(parents=True, exist_ok=True)
    storage = Storage(directory)
    schemas = (
        (storage.office, (drafts, revisions, sessions, ledger, releases)),
        (storage.piano, (keys, pedal, journal, outputs, audition)),
    )
    for path, owners in schemas:
        script = '\n'.join(owner.SCHEMA for owner in owners)
        with closing(sqlite3.connect(path, timeout=8)) as db:
            db.executescript('BEGIN IMMEDIATE;\n' + script + '\nCOMMIT;')
    return storage


def handle_open(storage, body):
    fields(body, ('lesson', 'revision', 'seats'))
    lesson = identifier(body['lesson'])
    with lesson_gate(storage, lesson), connect(storage.office, write=True) as db:
        session = open_lesson(db, lesson, body['revision'], body['seats'])
    return 200, asdict(session)


def handle_close(storage, body):
    fields(body, ('lesson', 'request'))
    lesson = identifier(body['lesson'])
    request = identifier(body['request'])
    record = close_lesson(storage, lesson, request)
    return 200, {'lesson': lesson, 'request': request, 'record': record}


def _unique_fields(pairs):
    body = {}
    for name, value in pairs:
        if name in body:
            raise Problem('duplicate_json_field')
        body[name] = value
    return body


class JsonHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, format, *args):
        return

    def read_body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            raise Problem('invalid_content_length') from None
        if not 0 < length <= MAX_BODY:
            raise Problem('invalid_content_length', 413 if length > MAX_BODY else 400)
        if self.headers.get_content_type() != 'application/json':
            raise Problem('json_required', 415)
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise Problem('incomplete_body')
        try:
            body = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_fields)
        except (ValueError, RecursionError):
            raise Problem('invalid_json') from None
        if not isinstance(body, dict):
            raise Problem('json_object_required')
        return body

    def send_json(self, status, body):
        data = json_text(body).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        try:
            handler = self.server.routes.get(self.path)
            if handler is None:
                raise Problem('route_not_found', 404)
            if self.path == '/internal/action':
                if self.headers.get('X-Desk-Token') != self.server.token:
                    raise Problem('internal_only', 403)
            status, body = handler(self.read_body())
        except Problem as exc:
            status, body = exc.status, {'error': exc.code}
        except TimeoutError:
            status, body = 408, {'error': 'request_timeout'}
        except Exception:
            LOGGER.exception('Request failed')
            status, body = 500, {'error': 'internal_error'}
        try:
            self.send_json(status, body)
        except OSError:
            self.close_connection = True


class Listener:
    def __init__(self, routes, port, token=None):
        self.server = ThreadingHTTPServer((HOST, port), JsonHandler)
        self.server.routes = routes
        self.server.token = token
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05})
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class LiveClass:
    def __init__(self, storage, office_port, piano_port, wrap_delivery):
        self.storage = storage
        self.requested_office_port = office_port
        self.requested_piano_port = piano_port
        self.token = secrets.token_hex(16)
        self.office = None
        self.piano = None
        self.delivery = self.send_remote
        if wrap_delivery is not None:
            self.delivery = wrap_delivery(self.delivery)

    @property
    def office_port(self):
        return self.office.port

    @property
    def piano_port(self):
        return self.piano.port

    def send_remote(self, body):
        return post_json(self.piano_port, '/internal/action', body, token=self.token)

    def restart_office(self):
        if self.office is not None:
            self.office.stop()
            self.office = None
        routes = {
            '/score/draft': partial(handle_draft, self.storage),
            '/score/release': partial(handle_release, self.storage),
            '/lesson/open': partial(handle_open, self.storage),
            '/lesson/close': partial(handle_close, self.storage),
            '/desk/action': partial(handle_action, self.storage, self.delivery),
            '/desk/receipt': partial(handle_receipt, self.storage),
            '/review/read': partial(handle_read, self.storage),
        }
        self.office = Listener(routes, self.requested_office_port)

    def restart_piano(self):
        if self.piano is not None:
            self.piano.stop()
            self.piano = None
        routes = {
            '/internal/action': partial(handle_remote_action, self.storage),
            '/piano/pedal': partial(handle_pedal, self.storage),
            '/piano/audition': partial(handle_audition, self.storage),
        }
        self.piano = Listener(routes, self.requested_piano_port, self.token)

    def stop(self):
        if self.office is not None:
            self.office.stop()
        if self.piano is not None:
            self.piano.stop()


@contextmanager
def serve(directory, *, office_port=0, piano_port=0, wrap_delivery=None):
    live = LiveClass(initialize_directory(directory), office_port, piano_port, wrap_delivery)
    try:
        live.restart_piano()
        live.restart_office()
        yield live
    finally:
        live.stop()


def main():
    parser = argparse.ArgumentParser(description='Run the classroom and piano listeners')
    parser.add_argument('directory', type=Path)
    parser.add_argument('--office-port', type=int, default=8765)
    parser.add_argument('--piano-port', type=int, default=8766)
    args = parser.parse_args()
    with serve(args.directory, office_port=args.office_port, piano_port=args.piano_port) as live:
        print(json_text({'office_port': live.office_port, 'piano_port': live.piano_port}), flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
