"""Emplacement des données personnelles et transfert vérifié entre dossiers."""

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from memory_database import DATABASE_NAME, MemoryDatabase


PROJECT_ROOT = Path(__file__).resolve().parent
SETTINGS_FILE = "settings.json"
OUTPUT_IMAGES = "output_images"
_LEGACY_FIXTURES = {Path("attachments/test_dummy.jpg"), Path("output_images/.gitkeep")}
_GENERATED_IMAGE = re.compile(r"image_\d+_-?\d+\.png", re.IGNORECASE)
_COPY_FILE = ".anna-transfer.tmp"


def _control_directory():
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "Projet Anna"


def _overlap(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def _file_digest(path, *, flush=False):
    digest = hashlib.sha256()
    with path.open("r+b" if flush else "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        if flush:
            os.fsync(stream.fileno())
    return digest.hexdigest()


def _sync_directory(path):
    if os.name != "nt":
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _replace_durably(source, target):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        move_file = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move_file.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD)
        move_file.restype = wintypes.BOOL
        replace_existing = 0x1
        write_through = 0x8
        if not move_file(str(source), str(target), replace_existing | write_through):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        source.replace(target)
        _sync_directory(target.parent)


class AppData:
    def __init__(self, project_root=None, control_dir=None):
        self.project = Path(project_root or PROJECT_ROOT).resolve()
        self.control = Path(control_dir or _control_directory()).resolve()
        self.default = self.control / "data"
        self.lock = RLock()
        self._location = self.control / "location.json"
        self._pending_settings = self.control / "settings.pending.json"
        self._state = None

    @contextmanager
    def application_lock(self):
        """Empêche deux instances d'écrire pendant un transfert."""
        if _overlap(self.control, self.project):
            raise OSError("Le dossier de configuration doit être indépendant du dossier du code.")
        self.control.mkdir(parents=True, exist_ok=True)
        with (self.control / "instance.lock").open("a+b") as stream:
            stream.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise OSError("Une autre instance d’Anna utilise déjà ces données.") from exc
            yield

    def _load(self):
        if self._state is None:
            try:
                state = json.loads(self._location.read_text(encoding="utf-8"))
            except FileNotFoundError:
                state = {"root": None, "legacy": bool(self._legacy_files()), "move": None}
            except ValueError as exc:
                raise OSError("Le dossier de données enregistré est illisible.") from exc
            if not isinstance(state, dict) or not {"root", "legacy", "move"} <= state.keys():
                raise OSError("Le dossier de données enregistré est invalide.")
            self._state = state
        return self._state

    def _save(self, **changes):
        state = {**self._load(), **changes}
        self.control.mkdir(parents=True, exist_ok=True)
        temporary = self._location.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            _replace_durably(temporary, self._location)
            _sync_directory(self.control.parent)
        except OSError:
            # Le remplacement peut avoir abouti même si la synchronisation a échoué.
            self._state = None
            raise
        self._state = state

    @property
    def legacy_pending(self):
        return self._load()["legacy"]

    @property
    def root(self):
        saved = self._load()["root"]
        return self._validate_root(Path(saved) if saved else self.default)

    @property
    def pending_destination(self):
        move = self._load()["move"]
        return Path(move["target"]) if move else None

    @property
    def cleanup_pending(self):
        move = self._load()["move"]
        return bool(move and move["committed"])

    @property
    def writable(self):
        return not self.legacy_pending and (self.pending_destination is None or self.cleanup_pending)

    def check_available(self):
        root = self.root
        if self._load()["root"] and not root.is_dir():
            raise OSError(f"Le dossier de données est indisponible. Reconnectez-le puis relancez Anna.\n{root}")

    @property
    def memory_database(self):
        """Base de travail locale, indépendante du support qui reçoit les sauvegardes."""
        return MemoryDatabase(self.control / DATABASE_NAME)

    @property
    def memory_migrated(self):
        return self._load().get("memory_sqlite") is True

    def activate_memory(self, prepared):
        _replace_durably(prepared, self.memory_database.path)
        self.mark_memory_migrated()

    def mark_memory_migrated(self):
        if not self.memory_migrated:
            self._save(memory_sqlite=True)

    def save_memory_snapshot(self, database=None):
        """Publie une copie fermée et vérifiée dans le dossier de données choisi."""
        with self.lock:
            database = self.memory_database if database is None else database
            if self.pending_destination is not None or not database.path.is_file():
                return
            output = self.path(DATABASE_NAME, write=True)
            self._regular(output)
            current = database.identity()
            if output.exists():
                previous = MemoryDatabase(output).identity()
                if current == previous:
                    return
                if current[0] != previous[0] or previous[1] >= current[1]:
                    raise OSError(f"Une autre version de la mémoire existe dans le dossier choisi.\n{output}")
            output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.control, prefix=".anna-snapshot-") as folder:
                snapshot = Path(folder) / DATABASE_NAME
                database.backup(snapshot)
                with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".anna-snapshot-", delete=False) as stream:
                    temporary = Path(stream.name)
                try:
                    self._copy_verified(snapshot, output, temporary, _file_digest(snapshot))
                finally:
                    temporary.unlink(missing_ok=True)

    def _validate_root(self, path):
        root = path.resolve()
        if _overlap(root, self.project):
            raise OSError("Choisissez un dossier dédié à Anna en dehors du dossier du code.")
        if root != self.default and _overlap(root, self.control):
            raise OSError("Choisissez un autre dossier pour protéger la configuration d’Anna.")
        return root

    def path(self, name, *, write=False):
        if write:
            if not self.writable:
                raise OSError("Terminez le déplacement des données dans les réglages d’Anna.")
            self.check_available()
        root = self.project / "data" if self.legacy_pending else self.root
        path = root / name
        if not path.resolve().is_relative_to(root):
            raise OSError("Le chemin des données doit rester dans le dossier d’Anna.")
        return path

    def settings_path(self, *, write=False):
        """Les préférences restent modifiables pendant l'attente d'un transfert."""
        pending = self._pending_settings
        if pending.exists() or (write and not self.writable):
            if _overlap(self.control.resolve(), self.project) or not pending.resolve().is_relative_to(self.control):
                raise OSError("Le dossier de configuration doit être indépendant du dossier du code.")
            return pending
        return self.path(SETTINGS_FILE, write=write)

    def session_name(self, workspace):
        workspace = os.path.normcase(str(Path(workspace).resolve()))
        identifier = hashlib.sha256(os.fsencode(workspace)).hexdigest()
        return Path("sessions") / identifier / "changes_session.json"

    @staticmethod
    def _regular(path):
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1):
            raise OSError(f"Déplacement impossible avec un lien ou un point de jonction.\n{path}")
        return info

    def _tree(self, root, prefix=Path(), *, exclude=()):
        info = self._regular(root)
        if info is None:
            return
        if stat.S_ISDIR(info.st_mode):
            for child in sorted(root.iterdir()):
                relative = prefix / child.name
                if relative not in exclude:
                    yield from self._tree(child, relative, exclude=exclude)
        elif stat.S_ISREG(info.st_mode):
            yield root, prefix
        else:
            raise OSError(f"Type de fichier non pris en charge.\n{root}")

    def _legacy_files(self):
        source = self.project / "data"
        files = list(self._tree(source, exclude=_LEGACY_FIXTURES))
        files.extend(self._tree(self.project / "avatar", Path("avatar"), exclude={Path("avatar/default")}))
        legacy_session = self.project / ".anna/changes_session.json"
        if legacy_session.is_file():
            self._regular(legacy_session.parent)
            files.extend(self._tree(legacy_session, self.session_name(self.project)))
        try:
            settings = json.loads((source / SETTINGS_FILE).read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return files
        output = settings.get("sd_output_dir") if isinstance(settings, dict) else None
        if isinstance(output, str) and output.strip():
            output_dir = (self.project / output).resolve()
            if not output_dir.is_relative_to(source) and output_dir.is_dir():
                for image in sorted(output_dir.iterdir()):
                    if _GENERATED_IMAGE.fullmatch(image.name) and image.is_file():
                        files.extend(self._tree(image, Path(OUTPUT_IMAGES) / image.name))
        return files

    def _manifest(self):
        files = self._legacy_files() if self.legacy_pending else list(self._tree(self.root))
        entries = {}
        for source, relative in files:
            digest = _file_digest(source)
            original = relative
            number = 1
            while entries.get(os.path.normcase(str(relative)), digest) != digest or relative == Path(_COPY_FILE):
                relative = original.with_stem(f"{original.stem} ({number})")
                number += 1
            entries[os.path.normcase(str(relative))] = digest
            yield [str(source), str(relative), digest]

    def move_to(self, destination, *, preserve_sources=False):
        """Copie, vérifie, active, puis retire les fichiers d'origine. Reprend après interruption."""
        with self.lock:
            target = self._validate_root(Path(destination))
            move = self._load()["move"]
            if move:
                if target != self.pending_destination:
                    raise OSError(f"Reprenez d’abord le déplacement vers ce dossier.\n{self.pending_destination}")
            else:
                self.check_available()
                if target == self.root and not self.legacy_pending:
                    return
                if _overlap(target, self.root) and target != self.root:
                    raise OSError("Choisissez un dossier séparé du dossier de données actuel.")
                if not self.legacy_pending:
                    self.save_memory_snapshot()
                manifest = list(self._manifest())
                if any(_overlap(target, Path(item[0])) for item in manifest):
                    raise OSError("Choisissez un dossier séparé des fichiers d’origine.")
                target.mkdir(parents=True, exist_ok=True)
                if any(target.iterdir()):
                    raise OSError("Choisissez un dossier vide ou créez un dossier dédié à Anna.")
                move = {"target": str(target), "files": manifest, "committed": False}
                if preserve_sources:
                    move["preserve_sources"] = True
                self._save(move=move)

            if not target.is_dir():
                raise OSError(f"Le dossier de destination est indisponible.\n{target}")
            if not move["committed"]:
                files_to_copy = move["files"]
                if "settings_digest" in move:
                    # Les préférences en attente remplacent déjà, ou vont remplacer, l'ancien fichier.
                    files_to_copy = [entry for entry in files_to_copy if Path(entry[1]) != Path(SETTINGS_FILE)]
                try:
                    self._copy_files(target, files_to_copy)
                except OSError:
                    if "settings_digest" not in move:
                        self._cancel_copy(target, files_to_copy)
                    raise

            move = self._copy_pending_settings(target, move)
            expected = self._verify_copies(target, move)
            # Toute erreur de publication conserve les deux exemplaires.
            self._save(root=str(target), legacy=False, move={**move, "committed": True})
            if not move.get("preserve_sources"):
                self._remove_sources(target, move["files"], expected)
            if "settings_digest" in move:
                self._pending_settings.unlink(missing_ok=True)
            self._save(move=None)

    def _copy_files(self, target, files):
        temporary = target / _COPY_FILE
        for name, relative, digest in files:
            source = Path(name)
            self._regular(source)
            if source.resolve() != source:
                raise OSError(f"Le fichier d’origine a changé d’emplacement.\n{source}")
            output = target / relative
            if not output.resolve().is_relative_to(target):
                raise OSError(f"Le fichier de destination sort du dossier choisi.\n{relative}")
            if output.exists():
                if _file_digest(output) == digest:
                    continue
                raise OSError(f"Un fichier différent existe dans la destination.\n{relative}")
            output.parent.mkdir(parents=True, exist_ok=True)
            self._copy_verified(source, output, temporary, digest)
        temporary.unlink(missing_ok=True)

    @staticmethod
    def _copy_verified(source, output, temporary, digest):
        temporary.unlink(missing_ok=True)
        with source.open("rb") as incoming, temporary.open("xb") as outgoing:
            shutil.copyfileobj(incoming, outgoing, length=1024 * 1024)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        if _file_digest(temporary) != digest:
            raise OSError(f"La copie ne correspond pas à l’original.\n{output.name}")
        _replace_durably(temporary, output)

    def _copy_pending_settings(self, target, move):
        """Enregistre l'empreinte des préférences avant de remplacer leur copie."""
        pending = self.settings_path()
        if pending != self._pending_settings:
            return move

        digest = _file_digest(pending)
        if move.get("settings_digest") != digest:
            move = {**move, "settings_digest": digest}
            self._save(move=move)
        output = target / SETTINGS_FILE
        if not output.resolve().is_relative_to(target):
            raise OSError("Le fichier de réglages doit rester dans le dossier choisi.")
        self._copy_verified(pending, output, target / _COPY_FILE, digest)
        return move

    def _verify_copies(self, target, move):
        """Vérifie le dossier complet avant d'autoriser la première suppression."""
        expected = {}
        for name, relative, digest in move["files"]:
            source = Path(name)
            if self._regular(source) is None:
                if move["committed"]:
                    continue
            elif source.resolve() != source or _file_digest(source) != digest:
                raise OSError(f"Le fichier d’origine a changé. Anna conserve les originaux encore présents.\n{source}")
            expected[Path(relative)] = digest

        settings = Path(SETTINGS_FILE)
        if "settings_digest" in move and (not move["committed"] or settings in expected or self._pending_settings.is_file()):
            expected[settings] = move["settings_digest"]

        directories = {target, target.parent}
        for relative, digest in expected.items():
            copy = target / relative
            try:
                if (
                    not copy.resolve().is_relative_to(target) or not copy.is_file()
                    or _file_digest(copy, flush=True) != digest
                ):
                    raise OSError("Copie manquante ou différente.")
            except OSError as exc:
                raise OSError(
                    f"Le transfert n’a pas pu être confirmé pour {relative}. "
                    "Anna conserve les originaux encore présents."
                ) from exc
            directories.update(parent for parent in copy.parents if parent.is_relative_to(target))

        for directory in sorted(directories, key=lambda path: len(path.parts), reverse=True):
            _sync_directory(directory)
        return expected

    def _cancel_copy(self, target, files):
        """Annule une copie échouée si la destination est toujours accessible."""
        try:
            if not target.is_dir():
                return
            (target / _COPY_FILE).unlink(missing_ok=True)
            for name, relative, digest in files:
                output = target / relative
                if output.resolve().is_relative_to(target) and output.is_file() and _file_digest(output) == digest:
                    # Conserve la copie et le journal si l'original a disparu entre-temps.
                    if _file_digest(Path(name)) != digest:
                        return
                    output.unlink()
            self._prune(target, (target / entry[1] for entry in files))
            self._save(move=None)
        except OSError:
            # Le journal permet de reprendre si le support a été déconnecté.
            pass

    def _remove_sources(self, target, files, verified):
        failures = []
        for name, relative, digest in files:
            source = Path(name)
            try:
                if self._regular(source) is None:
                    continue
                copy = target / relative
                if (
                    source.resolve() != source or not copy.resolve().is_relative_to(target)
                    or Path(relative) not in verified or _file_digest(copy) != verified[Path(relative)]
                    or _file_digest(source) != digest
                ):
                    raise OSError("Fichier modifié pendant le transfert.")
                source.unlink()
            except OSError:
                failures.append(source)
        if failures:
            paths = "\n".join(str(path) for path in failures)
            raise OSError(f"Le nouveau dossier est actif. Le nettoyage reste à terminer pour ces fichiers.\n{paths}")
        # Laisse les dossiers d'origine en place. Seuls les fichiers inventoriés sont retirés.

    @staticmethod
    def _prune(root, paths):
        directories = {parent for path in paths for parent in path.parents if parent != root and parent.is_relative_to(root)}
        for directory in sorted(directories, key=lambda item: len(item.parts), reverse=True):
            try:
                directory.rmdir()
            except OSError:
                pass


storage = AppData()
