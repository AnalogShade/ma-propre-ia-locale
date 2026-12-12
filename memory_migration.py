"""Activation et import de la mémoire SQLite, avant le démarrage du dialogue."""

import hashlib
import json
import os
import tempfile
from pathlib import Path

from app_data import _replace_durably
from config import (
    ASSISTANT_PERSPECTIVES_FILE, ASSISTANT_PROFILE_FILE, COMPRESSED_CONTEXT_FILE,
    CONVERSATION_EPISODES_FILE, FACTS_FILE, HISTORY_FILE, USER_PROFILE_FILE,
)
from memory_database import DATABASE_NAME, SCHEMA_VERSION, MemoryDatabase


_COLLECTIONS = (
    USER_PROFILE_FILE, ASSISTANT_PROFILE_FILE, FACTS_FILE, ASSISTANT_PERSPECTIVES_FILE, CONVERSATION_EPISODES_FILE,
)
_SUMMARY_JSON = str(Path(COMPRESSED_CONTEXT_FILE).with_suffix(".json"))
_LEGACY_FILES = (HISTORY_FILE, *_COLLECTIONS, _SUMMARY_JSON, COMPRESSED_CONTEXT_FILE)


def _read_sources(data):
    files = {}
    for name in _LEGACY_FILES:
        try:
            files[name] = data.path(name).read_bytes()
        except FileNotFoundError:
            continue
    return files


def _archive_sources(data, files, manifest):
    if not files:
        return
    identity = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    relative = Path("sauvegardes") / f"memoire-json-{identity[:20]}"
    folder = data.path(relative, write=True)
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        output = data.path(relative / name, write=True)
        if not output.exists():
            stream = tempfile.NamedTemporaryFile(dir=folder, prefix=".anna-import-", delete=False)
            temporary = Path(stream.name)
            try:
                with stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                _replace_durably(temporary, output)
            finally:
                temporary.unlink(missing_ok=True)
        if hashlib.sha256(output.read_bytes()).hexdigest() != manifest[name]:
            raise OSError(f"La sauvegarde de {name} ne correspond pas à l’original.")


def _decode(name, contents, expected):
    try:
        value = json.loads(contents.decode("utf-8-sig"))
        if not isinstance(value, expected):
            raise ValueError("structure inattendue")
        return value
    except (UnicodeError, ValueError) as exc:
        raise OSError(f"Le fichier {name} ne peut pas être importé. Sa sauvegarde est conservée.") from exc


def _decode_history(contents):
    rows = []
    previous_id = 0
    for original in _decode(HISTORY_FILE, contents, list):
        if not isinstance(original, dict) or not isinstance(original.get("role"), str):
            raise OSError(f"Un message de {HISTORY_FILE} a une structure inconnue.")
        message_id = original.get("message_id")
        if message_id is None:
            message_id = previous_id + 1
        if type(message_id) is not int or message_id <= previous_id:
            raise OSError(f"Les identifiants de {HISTORY_FILE} sont incohérents.")
        rows.append({**original, "message_id": message_id})
        previous_id = message_id
    return rows


def _import_database(data, source_files, prepared):
    manifest = {name: hashlib.sha256(contents).hexdigest() for name, contents in source_files.items()}
    _archive_sources(data, source_files, manifest)
    messages = _decode_history(source_files.get(HISTORY_FILE, b"[]"))
    collections = {
        name: _decode(name, source_files[name], dict) for name in _COLLECTIONS if name in source_files
    }
    for name, collection in collections.items():
        metadata = collection.get("_memoire", {})
        if not isinstance(metadata, dict):
            raise OSError(f"Les métadonnées de {name} ont une structure inconnue.")
        if not metadata:
            collection.pop("_memoire", None)

    documents = {}
    if _SUMMARY_JSON in source_files:
        documents[_SUMMARY_JSON] = _decode(_SUMMARY_JSON, source_files[_SUMMARY_JSON], dict)
    if COMPRESSED_CONTEXT_FILE in source_files:
        try:
            documents[COMPRESSED_CONTEXT_FILE] = source_files[COMPRESSED_CONTEXT_FILE].decode("utf-8-sig")
        except UnicodeError as exc:
            raise OSError(f"L’ancien résumé {COMPRESSED_CONTEXT_FILE} est illisible.") from exc

    database = MemoryDatabase.create(
        prepared, messages=messages, collections=collections, documents=documents, manifest=manifest,
    )
    if (
        database.messages() != messages
        or any(database.read_collection(name) != value for name, value in collections.items())
        or any(database.read_document(name, None) != value for name, value in documents.items())
        or _read_sources(data) != source_files
    ):
        raise OSError("L’import n’a pas pu être vérifié. Les fichiers d’origine sont conservés.")
    data.save_memory_snapshot(database)


def _upgrade_database(data, database):
    if database.schema_version(recover=True) == SCHEMA_VERSION:
        return
    identity = database.identity()
    signature = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:20]
    folder = data.control / "sauvegardes"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f"memoire-sqlite-v1-{signature}.sqlite3"
    if not output.exists():
        with tempfile.TemporaryDirectory(dir=data.control, prefix=".anna-version-") as temporary:
            snapshot = Path(temporary) / DATABASE_NAME
            database.backup(snapshot)
            _replace_durably(snapshot, output)
    saved = MemoryDatabase(output)
    saved.verify()
    if saved.identity() != identity or saved.schema_version() != 1:
        raise OSError("La sauvegarde de la mémoire v1 ne correspond pas à la base à mettre à jour.")
    database.upgrade()


def prepare_memory(data, confirm):
    """Prépare une installation neuve, restaure sa copie portable ou propose l’import."""
    with data.lock:
        working = data.memory_database
        if working.path.is_file():
            # SQLite peut avoir un journal à reprendre après un arrêt brutal.
            working.identity(recover=True)
            _upgrade_database(data, working)
            data.mark_memory_migrated()
            return True

        portable = data.path(DATABASE_NAME)
        if data.memory_migrated and not portable.is_file():
            raise OSError("La base mémoire et sa copie sont introuvables. Vérifiez le dossier de données d’Anna.")

        requires_import = data.legacy_pending or any(data.path(name).is_file() for name in _LEGACY_FILES)
        if not portable.is_file() and requires_import and not confirm(data.path(HISTORY_FILE).parent):
            return False

        if data.pending_destination is not None:
            data.move_to(data.pending_destination)
        elif data.legacy_pending:
            data.move_to(data.root, preserve_sources=True)

        data.control.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=data.control, prefix=".anna-import-") as folder:
            prepared = Path(folder) / DATABASE_NAME
            portable = data.path(DATABASE_NAME)
            if portable.is_file():
                copy = MemoryDatabase(prepared)
                MemoryDatabase(portable).backup(prepared)
                _upgrade_database(data, copy)
            else:
                _import_database(data, _read_sources(data), prepared)
            data.activate_memory(prepared)
        return True
