import csv
import os
import pickle
import sqlite3
from datetime import datetime
import cv2
import face_recognition
import numpy as np


def parse_user_info(filename_base):
    """Extract (Name, UID) from a filename stem like 'Gopal-Rajbhar-101' or 'John_Doe-102'."""
    if '-' in filename_base:
        name_raw, uid = filename_base.rsplit('-', 1)
        name = name_raw.replace('_', ' ').replace('-', ' ').strip()
        uid = uid.strip()
    else:
        name = filename_base.replace('_', ' ').strip()
        uid = "Unknown"
    return name, uid


class AttendanceDatabase:
    """SQLite database manager for registered users, face encodings, and attendance logs."""

    def __init__(self, db_path="attendance.db"):
        self.db_path = db_path
        self._init_tables()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_tables(self):
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    uid TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    image_path TEXT DEFAULT '',
                    image_mtime REAL DEFAULT 0,
                    encoding BLOB NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS attendance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uid TEXT NOT NULL,
                    name TEXT NOT NULL,
                    date TEXT NOT NULL,
                    entry_time TEXT NOT NULL,
                    exit_time TEXT DEFAULT '',
                    UNIQUE(uid, date)
                )
                """
            )
            conn.commit()

    def user_exists(self, uid):
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM users WHERE uid = ?", (str(uid),)).fetchone()
            return row is not None

    def add_user(self, uid, name, encoding, image_path="", image_mtime=0.0):
        """Insert or update a user and their 128-d face encoding in SQLite."""
        encoding_bytes = np.asarray(encoding, dtype=np.float64).tobytes()
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO users (uid, name, image_path, image_mtime, encoding, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (str(uid), name, image_path, float(image_mtime), encoding_bytes, created_at),
            )
            conn.commit()

    def get_all_users(self):
        """Return all registered users with decoded numpy face encodings."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT uid, name, image_path, image_mtime, encoding, created_at FROM users ORDER BY created_at ASC"
            ).fetchall()

        users = []
        for row in rows:
            encoding_arr = np.frombuffer(row["encoding"], dtype=np.float64).copy()
            users.append(
                {
                    "uid": row["uid"],
                    "name": row["name"],
                    "image_path": row["image_path"],
                    "image_mtime": row["image_mtime"],
                    "encoding": encoding_arr,
                    "created_at": row["created_at"],
                }
            )
        return users

    def delete_user(self, uid, remove_image_file=True):
        """Delete a user from SQLite and optionally remove their face image from disk."""
        with self._connect() as conn:
            row = conn.execute("SELECT image_path FROM users WHERE uid = ?", (str(uid),)).fetchone()
            if row is None:
                return False
            image_path = row["image_path"]
            conn.execute("DELETE FROM users WHERE uid = ?", (str(uid),))
            conn.commit()

        if remove_image_file and image_path and os.path.exists(image_path):
            try:
                os.remove(image_path)
            except OSError:
                pass
        return True

    def get_next_unique_id(self):
        """Return the next sequential numeric Unique ID based on users in SQLite."""
        with self._connect() as conn:
            rows = conn.execute("SELECT uid FROM users").fetchall()

        numeric_ids = []
        for row in rows:
            digits = "".join(filter(str.isdigit, str(row["uid"])))
            if digits:
                numeric_ids.append(int(digits))
        return max(numeric_ids) + 1 if numeric_ids else 101

    def sync_images_folder(self, images_dir="images", legacy_cache_file=None):
        """
        Sync offline images from images/ into SQLite users table.
        Reuses legacy pickle cache if present so first-time migration is instant.
        """
        if not os.path.exists(images_dir):
            return 0

        legacy_cache = {}
        if legacy_cache_file and os.path.exists(legacy_cache_file):
            try:
                with open(legacy_cache_file, "rb") as f:
                    legacy_cache = pickle.load(f)
            except Exception:
                legacy_cache = {}

        existing_by_uid = {u["uid"]: u for u in self.get_all_users()}
        synced_count = 0

        for filename in os.listdir(images_dir):
            file_path = os.path.join(images_dir, filename)
            if not os.path.isfile(file_path):
                continue

            stem, ext = os.path.splitext(filename)
            if ext.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
                continue

            name, uid = parse_user_info(stem)
            try:
                mtime = os.path.getmtime(file_path)
            except OSError:
                continue

            existing = existing_by_uid.get(uid)
            if existing and existing["image_mtime"] == mtime and existing["name"] == name:
                continue

            encode = None
            if filename in legacy_cache and legacy_cache[filename].get("mtime") == mtime:
                encode = legacy_cache[filename].get("encoding")

            if encode is None:
                cur_img = cv2.imread(file_path)
                if cur_img is None:
                    continue
                img_rgb = cv2.cvtColor(cur_img, cv2.COLOR_BGR2RGB)
                try:
                    encodes = face_recognition.face_encodings(img_rgb)
                    if encodes:
                        encode = encodes[0]
                except Exception:
                    encode = None

            if encode is not None:
                self.add_user(uid, name, encode, image_path=file_path, image_mtime=mtime)
                synced_count += 1

        return synced_count

    def migrate_from_csv(self, csv_path="attendance.csv"):
        """One-time migration of existing attendance.csv rows into SQLite if table is empty."""
        if not os.path.exists(csv_path):
            return 0

        with self._connect() as conn:
            count_row = conn.execute("SELECT COUNT(*) AS cnt FROM attendance").fetchone()
            if count_row["cnt"] > 0:
                return 0

            imported = 0
            try:
                with open(csv_path, "r", newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        name = (row.get("Name") or "").strip()
                        uid = (row.get("ID") or "").strip()
                        date_str = (row.get("Date") or "").strip()
                        entry_time = (row.get("Entry_Time") or "").strip()
                        exit_time = (row.get("Exit_Time") or "").strip()
                        if name and uid and date_str and entry_time:
                            conn.execute(
                                """
                                INSERT OR REPLACE INTO attendance (uid, name, date, entry_time, exit_time)
                                VALUES (?, ?, ?, ?, ?)
                                """,
                                (uid, name, date_str, entry_time, exit_time),
                            )
                            imported += 1
                conn.commit()
            except Exception:
                return 0
            return imported

    def record_punch(self, uid, name, min_minutes_before_exit=1.0, now=None):
        """
        Record an Entry or Exit punch for a user on today's date.
        Returns dict with keys: action ('entry'|'exit'|'too_soon'|'already_complete'), time_str, date_str.
        """
        now = now or datetime.now()
        time_str = now.strftime("%H:%M:%S")
        date_str = now.strftime("%d-%m-%Y")

        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, entry_time, exit_time FROM attendance WHERE uid = ? AND date = ?",
                (str(uid), date_str),
            ).fetchone()

            if row is None:
                conn.execute(
                    """
                    INSERT INTO attendance (uid, name, date, entry_time, exit_time)
                    VALUES (?, ?, ?, ?, '')
                    """,
                    (str(uid), name, date_str, time_str),
                )
                conn.commit()
                return {"action": "entry", "time_str": time_str, "date_str": date_str}

            try:
                entry_time_obj = datetime.strptime(row["entry_time"], "%H:%M:%S")
                time_diff = now - entry_time_obj.replace(year=now.year, month=now.month, day=now.day)
                minutes_passed = time_diff.total_seconds() / 60.0
            except Exception:
                minutes_passed = 0.0

            if minutes_passed < min_minutes_before_exit:
                return {"action": "too_soon", "time_str": time_str, "date_str": date_str}

            if not (row["exit_time"] or "").strip():
                conn.execute(
                    "UPDATE attendance SET exit_time = ?, name = ? WHERE id = ?",
                    (time_str, name, row["id"]),
                )
                conn.commit()
                return {"action": "exit", "time_str": time_str, "date_str": date_str}

            return {"action": "already_complete", "time_str": time_str, "date_str": date_str}

    def get_attendance_records(self, date_filter=None, search_query=""):
        """Fetch attendance records ordered by most recent date and entry time."""
        query = "SELECT name, uid, date, entry_time, exit_time FROM attendance WHERE 1=1"
        params = []

        if date_filter:
            query += " AND date = ?"
            params.append(date_filter)

        if search_query:
            pattern = f"%{search_query.strip()}%"
            query += " AND (name LIKE ? OR uid LIKE ?)"
            params.extend([pattern, pattern])

        query += " ORDER BY id DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def export_to_csv(self, csv_path="attendance.csv"):
        """Export all attendance records from SQLite into an Excel-compatible CSV file."""
        records = self.get_attendance_records()
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Name", "ID", "Date", "Entry_Time", "Exit_Time"])
            for rec in records:
                writer.writerow(
                    [rec["name"], rec["uid"], rec["date"], rec["entry_time"], rec["exit_time"]]
                )
        return len(records)
