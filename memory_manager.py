import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from app_data import storage
from config import (
    ASSISTANT_PERSPECTIVES_FILE, ASSISTANT_PROFILE_FILE, COMPRESSED_CONTEXT_FILE, CONTEXT_WINDOW,
    CONVERSATION_EPISODES_FILE, FACTS_FILE, HISTORY_FILE, MAX_HISTORY, USER_PROFILE_FILE,
)
from memory_rules import ASSISTANT, EPISODES, FACTS, PERSPECTIVES, USER, canonical_key, normalize, owner_hints, profile_topics


_METADATA_KEY = "_memoire"
_FILES = {
    USER: USER_PROFILE_FILE, ASSISTANT: ASSISTANT_PROFILE_FILE, FACTS: FACTS_FILE,
    PERSPECTIVES: ASSISTANT_PERSPECTIVES_FILE, EPISODES: CONVERSATION_EPISODES_FILE,
}
_FACT_SCOPES = (FACTS, PERSPECTIVES, EPISODES)


@dataclass(frozen=True)
class MemoryChange:
    category: str
    key: str
    value: str | None  # None signifie que le souvenir doit être oublié.
    search_terms: tuple[str, ...] = ()
    evidence: str = ""
    evidence_quotes: tuple[tuple[str, str], ...] = ()
    nature: str = ""
    scope: str = ""
    operation: str = "record"


@dataclass(frozen=True)
class SummaryBatch:
    previous: str
    messages: list[dict]
    through: int
    generation: int


class MemoryManager:
    """Partage le rappel entre les interfaces et conserve un historique SQLite intégral."""

    def __init__(self, *, new_session=False):
        self._lock = storage.lock
        database = storage.memory_database
        self._database = database if database.path.is_file() else None
        if self._database is None and storage.memory_migrated:
            raise OSError("Ouvrez Anna pour restaurer la base mémoire depuis son dossier de données.")
        self._session_id = uuid4().hex if new_session and self._database is not None else None
        self._history_path = Path(HISTORY_FILE)
        self._profile_paths = {category: Path(filename) for category, filename in _FILES.items()}
        self._legacy_summary_path = Path(COMPRESSED_CONTEXT_FILE)
        self._summary_path = self._legacy_summary_path.with_suffix(".json")
        self._unreadable = set()
        self._generation = 0
        self._summary_epoch = 0
        self.history = []
        self.user_profile = {}
        self.assistant_profile = {}
        self.facts = {}
        self._conversation_memories = {}
        self._metadata = {}
        self._last_id = 0
        self.load_all()
        # Les anciens messages restent disponibles pour terminer l’apprentissage en attente.
        self._session_start = self._last_id if new_session else None

    @property
    def database_path(self):
        """Chemin effectivement utilisé par ce gestionnaire, s’il travaille avec SQLite."""
        return self._database.path if self._database is not None else None

    def _load_file(self, path, default):
        if self._database is not None:
            if path in self._profile_paths.values():
                return self._database.read_collection(path.name)
            return self._database.read_document(path.name, default)
        try:
            with storage.path(path).open(encoding="utf-8") as stream:
                data = json.load(stream)
            if isinstance(data, type(default)):
                return data
            raise ValueError("format JSON inattendu")
        except FileNotFoundError:
            return default
        except (OSError, ValueError) as exc:
            self._unreadable.add(path)
            print(f"[Mémoire] Lecture de {path.name} impossible ({exc}).")
            return default

    @staticmethod
    def _write_file(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False,
            ) as stream:
                temporary_path = Path(stream.name)
                json.dump(data, stream, ensure_ascii=False, indent=4)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def _save_file(self, path, data):
        if self._database is not None:
            storage.path(path, write=True)
            self._database.write_document(path.name, data)
            return
        if path in self._unreadable:
            raise OSError(f"{path.name} est illisible. Sa copie d’origine est conservée.")
        self._write_file(storage.path(path, write=True), data)

    def load_all(self):
        with self._lock:
            self._unreadable.clear()
            for category, path in self._profile_paths.items():
                data = self._load_file(path, {})
                metadata = data.pop(_METADATA_KEY, {})
                self._metadata[category] = {
                    key: row for key, row in metadata.items() if isinstance(row, dict)
                } if isinstance(metadata, dict) else {}
                self._set_category(category, data)

            self._summary_epoch = max(
                (record.get("summary_reset", 0)
                 for scope in self._metadata.values() for record in scope.values()
                 if type(record.get("summary_reset")) is int), default=0,
            )
            self._summary = self._load_file(self._summary_path, {})
            if not self._summary:
                try:
                    if self._database is None:
                        text = storage.path(self._legacy_summary_path).read_text(encoding="utf-8")
                    else:
                        text = self._load_file(self._legacy_summary_path, "")
                    self._summary = {"text": text, "through": 0}
                except FileNotFoundError:
                    pass
                except (OSError, UnicodeError) as exc:
                    print(f"[Mémoire] Ancien résumé illisible ({exc}).")

            loaded_history = (
                self._database.messages(MAX_HISTORY) if self._database is not None
                else self._load_file(self._history_path, [])[-MAX_HISTORY:]
            )
            self.history = []
            last_history_id = 0
            for row in loaded_history:
                if not isinstance(row, dict) or not isinstance(row.get("role"), str):
                    continue
                message_id = row.get("message_id")
                if not isinstance(message_id, int) or message_id <= last_history_id:
                    message_id = last_history_id + 1
                self.history.append({**row, "message_id": message_id})
                last_history_id = message_id

            revisions = (
                row.get("message_id") for scope in self._metadata.values() for row in scope.values()
            )
            self._last_id = max(
                self._last_id, last_history_id, self._summary_cursor(), *(value for value in revisions if isinstance(value, int)),
            )
            if self._database is not None:
                self._last_id = max(self._last_id, self._database.last_message_id())

    def _set_category(self, category, data):
        if category == FACTS:
            self.facts = data
        elif category == USER:
            self.user_profile = data
        elif category == ASSISTANT:
            self.assistant_profile = data
        else:
            self._conversation_memories[category] = data

    def _data_for(self, category):
        if category in self._conversation_memories:
            return self._conversation_memories[category]
        return {USER: self.user_profile, ASSISTANT: self.assistant_profile, FACTS: self.facts}[category]

    def sources(self):
        """Retourne un instantané utilisable pendant qu’un autre fil enregistre un souvenir."""
        with self._lock:
            superseded = self._superseded_sources()
            index = {
                category: {
                    key: {
                        "terms": tuple(term for term in record.get("search_terms", ()) if isinstance(term, str))
                        if isinstance(record.get("search_terms"), (list, tuple)) else (),
                        "evidence": record.get("evidence", ""),
                        "message_id": record.get("message_id", 0),
                        "source_turn": record.get("source_turn"),
                        "explicit": record.get("explicit"),
                        "evidence_quotes": record.get("evidence_quotes", ()),
                        "nature": record.get("nature", ""),
                        "scope": record.get("scope", ""),
                        "withdrawn": record.get("withdrawn", False),
                        "superseded": category in (EPISODES, PERSPECTIVES)
                        and type(record.get("message_id")) is int
                        and record.get("message_id") in superseded,
                    } for key, record in scope.items()
                } for category, scope in self._metadata.items()
            }
            return {
                USER: dict(self.user_profile), ASSISTANT: dict(self.assistant_profile),
                "facts": dict(self.facts), "index": index,
                **{category: dict(data) for category, data in self._conversation_memories.items()},
            }

    def add_message(self, role, content, *, pending_learning=False, learn_with=None):
        """Ajoute un message et retourne son identifiant croissant, stable après redémarrage."""
        with self._lock:
            if self._database is not None:
                storage.path(self._history_path, write=True)
                self._last_id = max(self._last_id, self._database.last_message_id())
            message_id = self._last_id + 1
            row = {"role": role, "content": content, "timestamp": datetime.now().isoformat(), "message_id": message_id}
            if self._session_id is not None:
                row["session_id"] = self._session_id
            if pending_learning:
                row["pending_learning"] = True
            source = next((item for item in reversed(self.history) if item["message_id"] == learn_with), None)
            if source is not None and source["role"] != "user":
                source = None
            if source is not None:
                row["reply_to"] = learn_with
            if self._database is not None:
                self._database.append_message(row, {**source, "pending_learning": True} if source is not None else None)
            if source is not None:
                source["pending_learning"] = True
            self._last_id = message_id
            self.history = [*self.history, row][-MAX_HISTORY:]
            if self._database is None:
                self._save_history()
            return self._last_id

    def _save_history(self):
        try:
            self._save_file(self._history_path, self.history)
        except OSError as exc:
            print(f"[Mémoire] Sauvegarde de l’historique impossible ({exc}).")

    def next_pending(self, *, exclude=()):
        with self._lock:
            if self._database is not None:
                pending, replies = self._database.pending_turn(exclude)
                if pending is None:
                    return None
                visible = list(self._visible_history([pending, *replies]))
                if not visible:
                    return {**pending, "content": "", "reply": ""}
                reply = next((row["content"] for row in visible[1:] if isinstance(row.get("content"), str)), "")
                return {**pending, "reply": reply}
            pending = next((
                row for row in self.history
                if row.get("pending_learning") and row["message_id"] not in exclude
            ), None)
            if pending is None:
                return None
            visible = list(self._visible_history())
            message_id = pending["message_id"]
            if not any(row["message_id"] == message_id for row in visible):
                # Un ancien tour oublié ne doit pas alimenter un autre souvenir.
                return {**pending, "content": "", "reply": ""}
            reply = next((
                row["content"] for row in visible if row.get("reply_to") == message_id and isinstance(row.get("content"), str)
            ), "")
            return {**pending, "reply": reply}

    def finish_pending(self, message_id):
        with self._lock:
            if self._database is not None:
                storage.path(self._history_path, write=True)
                self._database.finish_pending(message_id)
            self._finish_pending_in_history(message_id)

    def _finish_pending_in_history(self, message_id):
        for row in self.history:
            if row["message_id"] == message_id and row.pop("pending_learning", None):
                if self._database is None:
                    self._save_history()
                return

    def apply_changes(self, changes: list[MemoryChange], message_id: int, *, explicit: bool, finish_pending=False):
        """Valide l’ordre des modifications et confirme uniquement les écritures terminées."""
        applied = []
        failed = False
        staged, updates, versions, purges = [], [], [], []
        with self._lock:
            source = next((row for row in reversed(self.history) if row["message_id"] == message_id), None)
            if not explicit and message_id in self._superseded_sources():
                changes = []
            for category, path in self._profile_paths.items():
                scoped = [change for change in changes if change.category == category]
                if not scoped:
                    continue
                old_data, old_metadata = self._data_for(category), self._metadata[category]
                data, metadata = dict(old_data), dict(old_metadata)
                committed = []
                touched = set()
                invalidates_summary = False
                for change in scoped:
                    key = canonical_key(category, change.key, change.value or "")
                    if not key or (change.value is not None and not change.value.strip()):
                        continue
                    aliases = self._aliases(category, data, key)
                    if category == FACTS and len(aliases) > 1:
                        # Des projets différents peuvent avoir reçu la même clé générique autrefois.
                        target_key = change.key if change.key in aliases else key
                        target = data.get(target_key)
                        same_fact = [alias for alias in aliases if self._value(data[alias]) == self._value(target)]
                        if len(same_fact) != len(aliases):
                            key, aliases = target_key, same_fact
                    if category == FACTS and change.key != key and change.key in metadata:
                        key = change.key
                        aliases = [key] if key in data else []
                    previous_key = key if key in data or key in metadata or not aliases else aliases[0]
                    previous = metadata.get(previous_key, {})
                    revision = previous.get("message_id")
                    if isinstance(revision, int) and revision >= message_id:
                        continue
                    if previous.get("blocked") and not explicit:
                        continue

                    previous_value = data.get(key, data.get(aliases[0]) if aliases else None)
                    changed_value = previous_value is not None and self._value(previous_value) != change.value
                    if previous_value is not None and change.scope and change.scope != (previous.get("scope") or "durable"):
                        continue
                    if previous_value is not None and change.nature == "hypothesis" and previous.get("nature") != "hypothesis":
                        continue
                    if previous_value is not None and previous.get("explicit") and not explicit:
                        # Une répétition automatique ne devient pas une nouvelle source d'autorité.
                        if not changed_value or change.operation not in ("correct", "withdraw"):
                            continue
                    is_forget = change.value is None and change.operation != "withdraw"
                    if changed_value and not is_forget:
                        versions.append((path.name, key, previous_value, previous))
                    if is_forget:
                        purges.append((path.name, key))
                    for alias in aliases:
                        data.pop(alias)
                    record = {**previous, "message_id": message_id,
                              "explicit": explicit or change.operation == "correct"}
                    if source is not None:
                        record["source_turn"] = {
                            field: source[field] for field in ("role", "timestamp", "session_id") if field in source
                        }
                    else:
                        record.pop("source_turn", None)
                    supporting = {
                        item for item in previous.get("supporting_turns", ()) if type(item) is int
                    }
                    if isinstance(revision, int) and previous_value is not None:
                        supporting.add(revision)
                    if changed_value or change.value is None:
                        invalidates_summary = True
                        record["summary_reset"] = message_id
                        if supporting:
                            record["superseded_sources"] = sorted(supporting | set(record.get("superseded_sources", ())))
                        supporting.clear()
                    if supporting:
                        record["supporting_turns"] = sorted(supporting)
                    else:
                        record.pop("supporting_turns", None)
                    if change.nature:
                        record["nature"] = change.nature
                    if change.scope:
                        record["scope"] = change.scope
                    record["withdrawn"] = change.operation == "withdraw"
                    if record["withdrawn"]:
                        record["blocked"] = True
                        if previous_value is not None:
                            data[key] = previous_value
                        if change.evidence_quotes:
                            record["withdrawal_evidence"] = [text for _, text in change.evidence_quotes]
                    elif change.value is None:
                        record["blocked"] = True
                        record["hidden_through"] = message_id
                        record.pop("search_terms", None)
                        record.pop("evidence", None)
                        record.pop("evidence_quotes", None)
                        record.pop("withdrawal_evidence", None)
                        if isinstance(revision, int) and not previous.get("blocked"):
                            record["hidden_source"] = revision
                    else:
                        record["blocked"] = False
                        record.pop("withdrawal_evidence", None)
                        record["search_terms"] = change.search_terms
                        if change.evidence:
                            record["evidence"] = change.evidence
                        else:
                            record.pop("evidence", None)
                        if change.evidence_quotes:
                            record["evidence_quotes"] = [
                                {"role": role, "content": content} for role, content in change.evidence_quotes
                            ]
                        else:
                            record.pop("evidence_quotes", None)
                        data[key] = self._fact_value(previous_value, change.value) if category in _FACT_SCOPES else change.value
                    metadata[key] = record
                    touched.update((*aliases, key))
                    committed.append(MemoryChange(
                        category, key, change.value, change.search_terms, change.evidence, change.evidence_quotes,
                        change.nature, change.scope, change.operation,
                    ))

                if committed:
                    staged.append((category, path, data, metadata, committed, invalidates_summary))
                    updates.extend(
                        (path.name, key, (old_data.get(key), old_metadata.get(key)), (data.get(key), metadata.get(key)))
                        for key in sorted(touched)
                    )
            if self._database is not None and (staged or finish_pending):
                try:
                    storage.path(self._history_path, write=True)
                    discard = (self._summary_path.name, self._legacy_summary_path.name) if any(
                        item[-1] for item in staged
                    ) else ()
                    if not self._database.commit_memories(
                        updates, superseded=versions, forgotten=purges, message_id=message_id,
                        finish_pending=finish_pending, discard=discard,
                    ):
                        return [], False
                except OSError as exc:
                    print(f"[Mémoire] Révision SQLite non enregistrée ({exc}).")
                    return [], True

            corrected = False
            for category, path, data, metadata, committed, invalidated in staged:
                if self._database is None:
                    try:
                        self._save_file(path, {**data, _METADATA_KEY: metadata})
                    except OSError as exc:
                        print(f"[Mémoire] Sauvegarde de {path.name} impossible ({exc}).")
                        failed = True
                        continue
                self._set_category(category, data)
                self._metadata[category] = metadata
                applied.extend(committed)
                corrected |= invalidated
            self._last_id = max(self._last_id, message_id)
            if corrected:
                self._generation += 1
                self._summary_epoch = max(self._summary_epoch, message_id)
            if finish_pending and not failed:
                self._finish_pending_in_history(message_id)
        return applied, failed

    @staticmethod
    def _aliases(category, data, canonical):
        return [
            key for key, value in data.items()
            if canonical_key(category, key, value if isinstance(value, str) else "") == canonical
        ]

    @staticmethod
    def _value(record):
        return record.get("value") if isinstance(record, dict) else record

    @staticmethod
    def _fact_value(previous, value):
        now = datetime.now().isoformat()
        if isinstance(previous, dict) and previous.get("value") == value:
            count = previous.get("count")
            return {**previous, "count": count + 1 if isinstance(count, int) else 1, "last_seen": now}
        return {"value": value, "count": 1, "first_seen": now, "last_seen": now}

    def process_extracted_fact(self, fact_dict):
        """Accepte aussi le format simple des anciens outils du projet."""
        if not isinstance(fact_dict, dict):
            return
        category, key, value = (fact_dict.get(field) for field in ("categorie", "cle", "valeur"))
        if category in _FILES and isinstance(key, str) and isinstance(value, str):
            with self._lock:
                self.apply_changes([MemoryChange(category, key, value)], self._last_id + 1, explicit=True)

    def update_user_profile(self, key, value):
        self.process_extracted_fact({"categorie": USER, "cle": key, "valeur": value})

    def update_assistant_profile(self, key, value):
        self.process_extracted_fact({"categorie": ASSISTANT, "cle": key, "valeur": value})

    def add_fact(self, key, value):
        self.process_extracted_fact({"categorie": FACTS, "cle": key, "valeur": value})

    def get_context(self, context_size=None):
        """Retourne la fenêtre de messages en masquant les anciens détails oubliés au modèle."""
        if context_size is None:
            context_size = CONTEXT_WINDOW
        with self._lock:
            session = self._session_history()
            recent = session[-context_size:]
            if not recent:
                return []
            first_id = recent[0]["message_id"]
            # Si la fenêtre commence par une réponse, inclure son tour dans le filtre d’oubli.
            start = len(session) - len(recent)
            while start > 0 and session[start]["role"] != "user":
                start -= 1
            return [dict(row) for row in self._visible_history(session[start:]) if row["message_id"] >= first_id]

    def _session_history(self):
        if self._session_start is None:
            return self.history
        return [row for row in self.history if row["message_id"] > self._session_start]

    def _visible_history(self, rows=None):
        hidden_sources = self._superseded_sources() | {
            record["hidden_source"] for scope in self._metadata.values() for record in scope.values()
            if isinstance(record.get("hidden_source"), int)
        }
        user_message_hidden = False
        for row in self.history if rows is None else rows:
            role, text, message_id = row["role"], row.get("content"), row["message_id"]
            visible = message_id not in hidden_sources and row.get("reply_to") not in hidden_sources and (
                not isinstance(text, str) or self._visible_text(text, role, message_id)
            )
            if role == "user":
                user_message_hidden = not visible
            if visible and not (role == "assistant" and user_message_hidden):
                yield row

    def _superseded_sources(self):
        return {
            number
            for metadata in self._metadata.values() for record in metadata.values()
            for number in record.get("superseded_sources", ())
            if type(number) is int
        }

    def _visible_text(self, text, role, message_id):
        for category, metadata in self._metadata.items():
            for key, record in metadata.items():
                boundary = record.get("hidden_through")
                if not isinstance(boundary, int) or message_id > boundary:
                    continue
                topics = profile_topics(text)
                if key not in topics and not set(normalize(key).split()) <= set(normalize(text).split()):
                    continue
                assistant_name = self.assistant_profile.get("nom", "Anna")
                owners = owner_hints(text, topics, str(assistant_name))
                if role == "assistant":
                    # Dans la bouche d’Anna, « mes » désigne Anna et « tes » désigne l’humain.
                    owners = {ASSISTANT if item == USER else USER for item in owners}
                owner = ASSISTANT if category == PERSPECTIVES else category
                if category in (FACTS, EPISODES) or not owners or owner in owners:
                    return False
        return True

    def _summary_cursor(self):
        if not self._summary_current():
            return 0
        through = self._summary.get("through")
        return through if isinstance(through, int) else 0

    def _summary_current(self):
        epoch = self._summary.get("memory_epoch", 0)
        return type(epoch) is int and epoch >= self._summary_epoch

    def compressed_context(self):
        with self._lock:
            cursor = self._summary_cursor()
            if not self._summary_current() or (self._session_start is not None and cursor <= self._session_start):
                return ""
            text = self._summary.get("text", "")
            if not isinstance(text, str):
                return ""
            return "\n".join(
                line for line in text.splitlines() if self._visible_text(line, None, cursor)
            ).strip()

    def summary_batch(self, context_size):
        """Sélectionne les messages anciens après le dernier identifiant résumé."""
        with self._lock:
            session = self._session_history()
            if context_size <= 0 or len(session) <= context_size:
                return None
            if self._database is None:
                older = [row for row in session[:-context_size] if row["message_id"] > self._summary_cursor()][:20]
                visibility_rows = session
            else:
                session_start = self._session_start or 0
                older, preceding = self._database.summary_rows(
                    after=max(session_start, self._summary_cursor()),
                    before=session[-context_size]["message_id"], session_start=session_start, limit=20,
                )
                visibility_rows = [*preceding, *older]
            if len(older) < 5:
                return None
            visible = {row["message_id"] for row in self._visible_history(visibility_rows)}
            messages = [
                {"role": row["role"], "content": row["content"][:450]} for row in older
                if row["role"] in ("user", "assistant") and isinstance(row.get("content"), str)
                and row["message_id"] in visible
            ]
            return SummaryBatch(self.compressed_context(), messages, older[-1]["message_id"], self._generation)

    def save_summary(self, batch, summary):
        with self._lock:
            if batch.generation != self._generation or batch.through <= self._summary_cursor():
                return
            state = {"text": summary, "through": batch.through, "memory_epoch": self._summary_epoch}
            self._save_file(self._summary_path, state)
            self._summary = state

    def clear(self):
        """Efface l’historique et son résumé. Les profils et faits durables sont indépendants."""
        with self._lock:
            paths = (self._history_path, self._legacy_summary_path, self._summary_path)
            if self._database is not None:
                storage.path(self._history_path, write=True)
                self._database.clear_history(documents=(path.name for path in paths[1:]))
            else:
                for path in paths:
                    storage.path(path, write=True).unlink(missing_ok=True)
                    self._unreadable.discard(path)
            self._generation += 1
            self.history = []
            self._summary = {}
