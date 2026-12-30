import sqlite3
from contextlib import closing, contextmanager

from config import DATABASE_PATH

ACTIVE = ("pending", "confirmed")


@contextmanager
def get_conn():
    """Відкриває з'єднання, фіксує зміни й закриває його."""
    with closing(sqlite3.connect(DATABASE_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            yield conn


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                full_name TEXT,
                visit_type TEXT NOT NULL,
                proposed_datetime TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Нові колонки для запису за розкладом (додаються до старої бази без втрати записів).
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(bookings)")}
        if "start_at" not in columns:
            conn.execute("ALTER TABLE bookings ADD COLUMN start_at TEXT")
        if "duration" not in columns:
            conn.execute("ALTER TABLE bookings ADD COLUMN duration INTEGER")
        if "reminded" not in columns:
            conn.execute("ALTER TABLE bookings ADD COLUMN reminded INTEGER NOT NULL DEFAULT 0")


def create_booking(user_id, username, full_name, visit_type, proposed_datetime, start_at=None, duration=None):
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO bookings (user_id, username, full_name, visit_type, proposed_datetime,
                                     status, start_at, duration)
               VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)""",
            (user_id, username, full_name, visit_type, proposed_datetime, start_at, duration),
        )
        return cur.lastrowid


def get_booking_dict(booking_id):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        return dict(row) if row else None


def update_booking_status(booking_id, status):
    with get_conn() as conn:
        conn.execute("UPDATE bookings SET status = ? WHERE id = ?", (status, booking_id))


def mark_reminded(booking_id):
    with get_conn() as conn:
        conn.execute("UPDATE bookings SET reminded = 1 WHERE id = ?", (booking_id,))


def get_user_active_bookings(user_id):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM bookings WHERE user_id = ? AND status IN (?, ?) "
            "ORDER BY COALESCE(start_at, proposed_datetime)",
            (user_id, *ACTIVE),
        ).fetchall()
        return [dict(r) for r in rows]


def get_busy_intervals(from_iso, to_iso):
    """Активні записи з точним часом, що починаються між from_iso і to_iso."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, start_at, duration FROM bookings WHERE status IN (?, ?) "
            "AND start_at IS NOT NULL AND start_at >= ? AND start_at < ?",
            (*ACTIVE, from_iso, to_iso),
        ).fetchall()
        return [dict(r) for r in rows]


def get_due_reminders(until_iso, now_iso):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM bookings WHERE status = 'confirmed' AND reminded = 0 "
            "AND start_at IS NOT NULL AND start_at > ? AND start_at <= ?",
            (now_iso, until_iso),
        ).fetchall()
        return [dict(r) for r in rows]
