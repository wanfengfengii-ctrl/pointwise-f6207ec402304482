SCHEMA = '''
CREATE TABLE IF NOT EXISTS active_presses (
    lesson TEXT NOT NULL,
    press TEXT NOT NULL,
    seat TEXT NOT NULL,
    input_key INTEGER NOT NULL,
    pitch INTEGER NOT NULL,
    PRIMARY KEY (lesson, press)
);
CREATE INDEX IF NOT EXISTS active_pitches ON active_presses(lesson, pitch);
'''


def apply_press(db, lesson, press, seat, key, pitch):
    db.execute('INSERT INTO active_presses VALUES (?, ?, ?, ?, ?)', (lesson, press, seat, key, pitch))


def apply_release(db, lesson, press, seat, key, pitch):
    removed = db.execute('''
        DELETE FROM active_presses
        WHERE lesson = ? AND press = ? AND seat = ? AND input_key = ? AND pitch = ?
    ''', (lesson, press, seat, key, pitch)).rowcount
    return removed == 1


def has_key_holders(db, lesson, pitch):
    return db.execute('''
        SELECT 1 FROM active_presses WHERE lesson = ? AND pitch = ? LIMIT 1
    ''', (lesson, pitch)).fetchone() is not None


def has_active_presses(db, lesson):
    return db.execute('SELECT 1 FROM active_presses WHERE lesson = ? LIMIT 1', (lesson,)).fetchone() is not None
