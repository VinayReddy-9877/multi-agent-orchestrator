import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, state TEXT NOT NULL)')
            db.execute('''CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT,
                event TEXT
            )''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def create(self, request):
        run = {
            'id': uuid.uuid4().hex,
            'request': request.model_dump(),
            'status': 'queued',
            'scope': None,
            'graph': None,
            'outputs': {},
            'attempts': {},
            'faults_used': [],
            'replans': 0,
            'approved': False,
            'usage': {'tokens': 0, 'model': None},
            'error': None,
            'report': None,
        }
        with self.connect() as db:
            db.execute('INSERT INTO runs VALUES (?, ?)', (run['id'], json.dumps(run)))
        self.event(run['id'], 'queued')
        return run

    def get(self, run_id):
        with self.connect() as db:
            row = db.execute('SELECT state FROM runs WHERE id = ?', (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return json.loads(row[0])

    def save(self, run):
        with self.connect() as db:
            db.execute('UPDATE runs SET state = ? WHERE id = ?', (json.dumps(run), run['id']))

    def event(self, run_id, kind, **fields):
        event = {'kind': kind, 'time': time.time(), **fields}
        with self.connect() as db:
            db.execute('INSERT INTO events(run_id, event) VALUES (?, ?)', (run_id, json.dumps(event)))

    def events(self, run_id, after=0):
        with self.connect() as db:
            rows = db.execute(
                'SELECT seq, event FROM events WHERE run_id = ? AND seq > ? ORDER BY seq',
                (run_id, after),
            ).fetchall()
        return [{'seq': seq, **json.loads(event)} for seq, event in rows]

    def recent(self):
        with self.connect() as db:
            rows = db.execute('SELECT state FROM runs ORDER BY rowid DESC LIMIT 30').fetchall()
        return [json.loads(row[0]) for row in rows]
