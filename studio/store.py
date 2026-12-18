import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from shutil import copyfile
from uuid import uuid4


class Library:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, data TEXT NOT NULL,
                    updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, project TEXT NOT NULL,
                    state TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
                    priority INTEGER NOT NULL DEFAULT 0,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.root / "library.sqlite", timeout=15)
        try:
            with db:
                yield db
        finally:
            db.close()

    def create(self, metadata):
        book = dict(metadata, id=uuid4().hex, pages=[], approved=False)
        self.save(book)
        return book

    def save(self, book):
        with self.connect() as db:
            db.execute("""
                INSERT INTO projects(id,data) VALUES (?,?)
                ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated=CURRENT_TIMESTAMP
            """, (book["id"], json.dumps(book, ensure_ascii=False)))

    def get(self, identifier):
        with self.connect() as db:
            row = db.execute("SELECT data FROM projects WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise ValueError("Project no longer exists.")
        return json.loads(row[0])

    def projects(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT data FROM projects ORDER BY updated DESC, rowid DESC")]

    def assets(self, book):
        folder = self.root / "assets" / book["id"]
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def setting(self, key, default=""):
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def configure(self, key, value):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, value))

    def enqueue(self, book):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                "SELECT 1 FROM jobs WHERE project=? AND state IN ('queued','running','paused')",
                (book["id"],)).fetchone()
            if active:
                raise ValueError("This project already has an active job.")
            db.execute("INSERT INTO jobs(id,project,state) VALUES (?,?,?)",
                       (uuid4().hex, book["id"], "queued"))

    def jobs(self):
        with self.connect() as db:
            return db.execute("SELECT id,project,state,detail,priority FROM jobs "
                              "ORDER BY priority DESC, created, rowid").fetchall()

    def state(self, job, new, previous, detail=""):
        with self.connect() as db:
            cursor = db.execute("UPDATE jobs SET state=?,detail=? WHERE id=? AND state=?",
                                (new, detail, job, previous))
            return cursor.rowcount == 1

    def checkpoint(self, job, book, detail):
        with self.connect() as db:
            claimed = db.execute(
                "UPDATE jobs SET detail=? WHERE id=? AND project=? AND state='running'",
                (detail, job, book["id"])).rowcount
            if claimed:
                db.execute("UPDATE projects SET data=?,updated=CURRENT_TIMESTAMP WHERE id=?",
                           (json.dumps(book, ensure_ascii=False), book["id"]))
            return claimed == 1

    def reprioritize(self, job, offset):
        with self.connect() as db:
            db.execute("UPDATE jobs SET priority=MAX(-10,MIN(10,priority+?)) WHERE id=?",
                       (offset, job))

    def duplicate(self, book):
        result = json.loads(json.dumps(book))
        result.update(id=uuid4().hex, title=book["title"]+" (copy)", approved=False)
        source = self.assets(book)
        target = self.assets(result)
        for page in result["pages"]:
            for key in ("original", "processed"):
                if key in page:
                    copyfile(source / page[key], target / page[key])
        self.save(result)
        return result

    def trash(self, book):
        folder = self.assets(book)
        trash = self.root / "trash"
        trash.mkdir(exist_ok=True)
        target = trash / f'{book["id"]}-{uuid4().hex}'
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM jobs WHERE project=? AND state IN ('queued','running')",
                          (book["id"],)).fetchone():
                raise ValueError("Pause or cancel generation first.")
            folder.rename(target)
            try:
                (target / "Project.json").write_text(json.dumps(book, ensure_ascii=False), encoding="utf-8")
                db.execute("DELETE FROM jobs WHERE project=?", (book["id"],))
                db.execute("DELETE FROM projects WHERE id=?", (book["id"],))
            except (OSError, sqlite3.Error):
                target.rename(folder)
                raise

    def running(self, job):
        with self.connect() as db:
            return db.execute("SELECT 1 FROM jobs WHERE id=? AND state='running'", (job,)).fetchone() is not None
