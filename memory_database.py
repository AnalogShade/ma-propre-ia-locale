"""Stockage SQLite local de l'historique, des fiches et de leurs révisions."""

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4


DATABASE_NAME = "memory.sqlite3"
SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    reply_to INTEGER,
    pending INTEGER NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX pending_messages ON messages(id) WHERE pending = 1;
CREATE INDEX message_replies ON messages(reply_to, id);
CREATE TABLE memories (
    collection TEXT NOT NULL,
    key TEXT NOT NULL,
    position INTEGER NOT NULL,
    value TEXT,
    revision TEXT,
    PRIMARY KEY(collection, key)
);
CREATE TABLE documents (name TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE legacy_sources (name TEXT PRIMARY KEY, sha256 TEXT NOT NULL);
"""

_VERSION_TABLE = """
CREATE TABLE memory_versions (
    collection TEXT NOT NULL,
    key TEXT NOT NULL,
    superseded_at INTEGER NOT NULL,
    value TEXT NOT NULL,
    revision TEXT,
    PRIMARY KEY(collection, key, superseded_at)
)
"""


def _encode(value):
    return json.dumps(value, ensure_ascii=False)


class MemoryDatabase:
    def __init__(self, path):
        self.path = Path(path).absolute()

    @contextmanager
    def _connect(self, *, write=False):
        mode = "rw" if write else "ro"
        try:
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True)) as connection:
                with connection:
                    yield connection
        except sqlite3.Error as exc:
            raise OSError(f"Base mémoire SQLite inaccessible ou illisible ({self.path.name}) : {exc}") from exc

    @contextmanager
    def _write(self):
        with self._connect(write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            self._set_state(connection, "revision", self._get_state(connection, "revision", 0) + 1)
            self._set_state(connection, "commit", uuid4().hex)

    @classmethod
    def create(cls, path, *, messages, collections, documents, manifest):
        """Construit la base dans un fichier de préparation fermé avant publication."""
        database = cls(path)
        try:
            with closing(sqlite3.connect(database.path)) as connection:
                connection.executescript(_SCHEMA)
                with connection:
                    connection.execute(_VERSION_TABLE)
                    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                    database._set_state(connection, "identity", uuid4().hex)
                    database._set_state(connection, "revision", 0)
                    database._set_state(connection, "commit", uuid4().hex)
                    database._set_state(connection, "last_message_id", max((row["message_id"] for row in messages), default=0))
                    for row in messages:
                        database._insert_message(connection, row)
                    for name, data in collections.items():
                        database._replace_collection(connection, name, data)
                    for name, data in documents.items():
                        database._write_document(connection, name, data)
                    connection.executemany("INSERT INTO legacy_sources VALUES (?, ?)", manifest.items())
        except sqlite3.Error as exc:
            raise OSError(f"Impossible de créer la base mémoire : {exc}") from exc
        database.verify()
        return database

    @staticmethod
    def _get_state(connection, key, default=None):
        row = connection.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        try:
            return json.loads(row[0]) if row else default
        except ValueError as exc:
            raise OSError(f"La métadonnée SQLite {key} est illisible.") from exc

    @staticmethod
    def _set_state(connection, key, value):
        connection.execute("INSERT OR REPLACE INTO state VALUES (?, ?)", (key, _encode(value)))

    def schema_version(self, *, recover=False):
        with self._connect(write=recover) as connection:
            return self._check_version(connection)

    @staticmethod
    def _check_version(connection):
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version not in (1, SCHEMA_VERSION):
            raise OSError(f"Version de la base mémoire incompatible ({version}).")
        return version

    def upgrade(self):
        """Ajoute l’historique des révisions après sauvegarde de la base v1."""
        with self._write() as connection:
            if self._check_version(connection) == 1:
                connection.execute(_VERSION_TABLE)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def identity(self, *, recover=False):
        with self._connect(write=recover) as connection:
            self._check_version(connection)
            identity = self._get_state(connection, "identity")
            revision = self._get_state(connection, "revision")
            commit = self._get_state(connection, "commit")
            if not isinstance(identity, str) or not isinstance(revision, int) or not isinstance(commit, str):
                raise OSError("Les métadonnées de la base mémoire sont incomplètes.")
            return identity, revision, commit

    def verify(self):
        self.identity()
        with self._connect() as connection:
            if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise OSError("La base mémoire n’a pas passé son contrôle d’intégrité.")

    def backup(self, target):
        """Crée une copie autonome, avec les transactions validées au moment de la copie."""
        try:
            with self._connect() as source, closing(sqlite3.connect(target)) as destination:
                source.backup(destination)
        except sqlite3.Error as exc:
            raise OSError(f"Impossible de sauvegarder la base mémoire : {exc}") from exc
        MemoryDatabase(target).verify()

    def last_message_id(self):
        with self._connect() as connection:
            return self._get_state(connection, "last_message_id", 0)

    @staticmethod
    def _insert_message(connection, row):
        connection.execute(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
            "role=excluded.role, content=excluded.content, reply_to=excluded.reply_to, "
            "pending=excluded.pending, payload=excluded.payload",
            (
                row["message_id"], row["role"],
                row.get("content") if isinstance(row.get("content"), str) else "",
                row.get("reply_to") if isinstance(row.get("reply_to"), int) else None,
                int(bool(row.get("pending_learning"))), _encode(row),
            ),
        )

    def append_message(self, row, source=None):
        with self._write() as connection:
            if source is not None:
                self._insert_message(connection, source)
            self._insert_message(connection, row)
            self._set_state(connection, "last_message_id", row["message_id"])

    def messages(self, limit=None):
        with self._connect() as connection:
            if limit is None:
                rows = connection.execute("SELECT payload FROM messages ORDER BY id")
                return [json.loads(row[0]) for row in rows]
            rows = connection.execute("SELECT payload FROM messages ORDER BY id DESC LIMIT ?", (limit,))
            return [json.loads(row[0]) for row in reversed(rows.fetchall())]

    def summary_rows(self, *, after, before, session_start, limit):
        """Retourne un lot ancien et son message utilisateur précédent pour le filtre d’oubli."""
        with self._connect() as connection:
            rows = [
                json.loads(payload) for (payload,) in connection.execute(
                    "SELECT payload FROM messages WHERE id > ? AND id < ? ORDER BY id LIMIT ?",
                    (after, before, limit),
                )
            ]
            if not rows or rows[0]["role"] == "user":
                return rows, []
            previous = connection.execute(
                "SELECT payload FROM messages WHERE id > ? AND id < ? AND role = 'user' ORDER BY id DESC LIMIT 1",
                (session_start, rows[0]["message_id"]),
            ).fetchone()
            return rows, [json.loads(previous[0])] if previous else []

    def pending_turn(self, exclude):
        with self._connect() as connection:
            candidates = connection.execute("SELECT payload FROM messages WHERE pending = 1 ORDER BY id")
            pending = next((row for (payload,) in candidates if (row := json.loads(payload))["message_id"] not in exclude), None)
            if pending is None:
                return None, []
            replies = connection.execute(
                "SELECT payload FROM messages WHERE reply_to = ? AND role = 'assistant' ORDER BY id",
                (pending["message_id"],),
            )
            return pending, [json.loads(row[0]) for row in replies]

    def finish_pending(self, message_id):
        with self._write() as connection:
            self._finish_pending(connection, message_id)

    def _finish_pending(self, connection, message_id):
        row = connection.execute(
            "SELECT payload FROM messages WHERE id = ? AND pending = 1", (message_id,),
        ).fetchone()
        if not row:
            return False
        message = json.loads(row[0])
        message.pop("pending_learning", None)
        self._insert_message(connection, message)
        return True

    def read_collection(self, name):
        values = {}
        revisions = {}
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT key, value, revision FROM memories WHERE collection = ? ORDER BY position",
                (name,),
            )
            for key, value, revision in rows:
                if value is not None:
                    values[key] = json.loads(value)
                if revision is not None:
                    revisions[key] = json.loads(revision)
        if revisions:
            values["_memoire"] = revisions
        return values

    @staticmethod
    def _replace_collection(connection, name, data):
        values = {key: value for key, value in data.items() if key != "_memoire"}
        revisions = data.get("_memoire", {})
        connection.execute("DELETE FROM memories WHERE collection = ?", (name,))
        connection.executemany(
            "INSERT INTO memories VALUES (?, ?, ?, ?, ?)",
            [
                (name, key, position, _encode(values[key]) if key in values else None,
                 _encode(revisions[key]) if key in revisions else None)
                for position, key in enumerate(dict.fromkeys((*values, *revisions)))
            ],
        )

    def commit_memories(self, updates, *, superseded, forgotten, message_id, finish_pending=False, discard=()):
        """Valide ensemble les fiches, les anciennes valeurs et la fin du tour différé."""
        with self._write() as connection:
            if finish_pending and not self._finish_pending(connection, message_id):
                return False
            for name, key, previous, updated in updates:
                row = connection.execute(
                    "SELECT value, revision FROM memories WHERE collection = ? AND key = ?", (name, key),
                ).fetchone() or (None, None)
                stored = [json.loads(part) if part is not None else None for part in row]
                if stored != json.loads(_encode(previous)):
                    raise OSError("Une fiche mémoire a changé pendant la préparation de sa révision.")
                value, revision = (_encode(part) if part is not None else None for part in updated)
                if value is None and revision is None:
                    connection.execute("DELETE FROM memories WHERE collection = ? AND key = ?", (name, key))
                    continue
                connection.execute(
                    """INSERT INTO memories VALUES (?, ?, (
                           SELECT COALESCE(MAX(position) + 1, 0) FROM memories WHERE collection = ?
                       ), ?, ?) ON CONFLICT(collection, key) DO UPDATE SET
                           value = excluded.value, revision = excluded.revision""",
                    (name, key, name, value, revision),
                )
            connection.executemany(
                "INSERT INTO memory_versions VALUES (?, ?, ?, ?, ?)",
                [(name, key, message_id, _encode(value), _encode(revision))
                 for name, key, value, revision in superseded],
            )
            connection.executemany("DELETE FROM memory_versions WHERE collection = ? AND key = ?", forgotten)
            connection.executemany("DELETE FROM documents WHERE name = ?", ((name,) for name in discard))
            return True

    def read_document(self, name, default):
        with self._connect() as connection:
            row = connection.execute("SELECT payload FROM documents WHERE name = ?", (name,)).fetchone()
            return json.loads(row[0]) if row else default

    @staticmethod
    def _write_document(connection, name, payload):
        connection.execute("INSERT OR REPLACE INTO documents VALUES (?, ?)", (name, _encode(payload)))

    def write_document(self, name, payload):
        with self._write() as connection:
            self._write_document(connection, name, payload)

    def clear_history(self, *, documents):
        with self._write() as connection:
            connection.execute("DELETE FROM messages")
            connection.executemany("DELETE FROM documents WHERE name = ?", ((name,) for name in documents))
