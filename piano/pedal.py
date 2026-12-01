from piano.keys import has_key_holders


SCHEMA = '''
CREATE TABLE IF NOT EXISTS pedal_positions (
    lesson TEXT PRIMARY KEY,
    down INTEGER NOT NULL CHECK(down IN (0, 1))
);
CREATE TABLE IF NOT EXISTS sustained_keys (
    lesson TEXT NOT NULL,
    pitch INTEGER NOT NULL,
    PRIMARY KEY (lesson, pitch)
);
'''


def is_sustained(db, lesson, pitch):
    return db.execute('SELECT 1 FROM sustained_keys WHERE lesson = ? AND pitch = ?', (lesson, pitch)).fetchone() is not None


def sustain_if_down(db, lesson, pitch):
    position = db.execute('SELECT down FROM pedal_positions WHERE lesson = ?', (lesson,)).fetchone()
    if position is None or not position['down']:
        return False
    db.execute('INSERT INTO sustained_keys VALUES (?, ?)', (lesson, pitch))
    return True


def clear_sustain(db, lesson, pitch):
    db.execute('DELETE FROM sustained_keys WHERE lesson = ? AND pitch = ?', (lesson, pitch))


def has_sustained_keys(db, lesson):
    return db.execute('SELECT 1 FROM sustained_keys WHERE lesson = ? LIMIT 1', (lesson,)).fetchone() is not None


def apply_pedal(db, lesson, action):
    down = action == 'down'
    db.execute('''
        INSERT INTO pedal_positions VALUES (?, ?)
        ON CONFLICT(lesson) DO UPDATE SET down = excluded.down
    ''', (lesson, int(down)))
    if down:
        return []
    sustained = db.execute('SELECT pitch FROM sustained_keys WHERE lesson = ? ORDER BY pitch', (lesson,)).fetchall()
    db.execute('DELETE FROM sustained_keys WHERE lesson = ?', (lesson,))
    return [row['pitch'] for row in sustained if not has_key_holders(db, lesson, row['pitch'])]
