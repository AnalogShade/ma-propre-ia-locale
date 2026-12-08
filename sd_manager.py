import os
import sys
import subprocess
import shutil
import urllib.request
import urllib.error
import json
import time
import atexit
import socket

DEFAULT_SD_URL = "http://127.0.0.1:7860"
DEFAULT_SD_PORT = 7860

_sd_process = None
_started_by_anna = False

def _log(msg):
    """Affiche le message sur la console et l'écrit dans les diagnostics si disponible."""
    print(msg)
    try:
        from config import log_diagnostic
        log_diagnostic(msg)
    except Exception:
        pass

def is_port_occupied(port=DEFAULT_SD_PORT):
    """Vérifie par socket TCP si un service écoute sur le port spécifié."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        try:
            s.connect(("127.0.0.1", port))
            return True
        except Exception:
            return False

def check_sd_api(api_url=DEFAULT_SD_URL, timeout=1.0):
    """
    Vérifie si l'API de Stable Diffusion répond sur l'endpoint /sdapi/v1/sd-models.
    Retourne un tuple (responds_ok, status_msg).
    """
    url = f"{api_url.rstrip('/')}/sdapi/v1/sd-models"
    try:
        req = urllib.request.Request(url, method="GET")
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=timeout) as response:
            duration = time.time() - t0
            if response.status == 200:
                return True, f"Stable Diffusion actif ({duration:.2f}s)"
            return False, f"Code HTTP inattendu : {response.status}"
    except urllib.error.URLError as e:
        if isinstance(e.reason, socket.timeout):
            return False, "Stable Diffusion ne répond pas (timeout de l'API)"
        return False, f"Stable Diffusion indisponible ({e.reason})"
    except Exception as e:
        return False, f"Erreur de connexion Stable Diffusion : {e}"

def is_sd_running(api_url=DEFAULT_SD_URL):
    """Indique si l'API de Stable Diffusion est active et accessible."""
    running, _ = check_sd_api(api_url=api_url, timeout=1.0)
    return running

def is_started_by_anna():
    """Retourne True uniquement si l'instance actuelle a été lancée par Anna."""
    global _started_by_anna
    return _started_by_anna

def find_sd_script(install_dir=None):
    """
    Recherche le script de démarrage (webui-user.bat, webui.bat ou run.bat)
    dans le dossier spécifié ou dans les emplacements d'installation classiques.
    Retourne un tuple (script_path, working_dir) ou (None, None).
    """
    candidates_scripts = ["webui-user.bat", "webui.bat", "run.bat"]

    # 1. Vérification dans le dossier configuré par l'utilisateur
    if install_dir and os.path.exists(install_dir) and os.path.isdir(install_dir):
        for script_name in candidates_scripts:
            full_path = os.path.join(install_dir, script_name)
            if os.path.isfile(full_path):
                return full_path, os.path.abspath(install_dir)

    # 2. Emplacements standards sous Windows
    search_paths = []
    if sys.platform == "win32":
        user_profile = os.environ.get("USERPROFILE", "")
        for drive in ["C:", "D:", "E:"]:
            search_paths.append(os.path.join(drive, "\\stable-diffusion-webui"))
            search_paths.append(os.path.join(drive, "\\sd-webui"))
            search_paths.append(os.path.join(drive, "\\stable-diffusion-webui-forge"))
        if user_profile:
            search_paths.append(os.path.join(user_profile, "stable-diffusion-webui"))
            search_paths.append(os.path.join(user_profile, "Documents", "stable-diffusion-webui"))

    for path in search_paths:
        if os.path.exists(path) and os.path.isdir(path):
            for script_name in candidates_scripts:
                full_path = os.path.join(path, script_name)
                if os.path.isfile(full_path):
                    return full_path, os.path.abspath(path)

    return None, None

def start_sd_if_needed(install_dir=None, extra_args="", timeout_seconds=90, callback_progress=None):
    """
    Démarre Stable Diffusion en mode silencieux et headless (--nowebui --api)
    si aucun service n'est déjà actif sur le port 7860.

    RÈGLE DE SÉCURITÉ :
    - Si un serveur tourne déjà : retourne None et marque _started_by_anna = False.
    - Si Anna démarre le serveur : retourne le processus Popen et marque _started_by_anna = True.
    """
    global _sd_process, _started_by_anna

    # 1. Vérification si déjà actif
    if is_sd_running():
        _log("[SD] Stable Diffusion déjà actif. Utilisation de l'instance existante (non gérée par Anna).")
        _started_by_anna = False
        return None

    if is_port_occupied(DEFAULT_SD_PORT):
        # Port occupé, vérification d'attente courte au cas où le serveur est en cours de boot
        api_ok, _ = check_sd_api(timeout=2.0)
        if api_ok:
            _log("[SD] Stable Diffusion actif sur le port 7860. Instance existante conservée.")
            _started_by_anna = False
            return None
        _log(f"[SD] Avertissement: Le port {DEFAULT_SD_PORT} est occupé par un autre processus.")
        return None

    # 2. Localisation du script de démarrage
    script_path, working_dir = find_sd_script(install_dir)
    if not script_path or not working_dir:
        _log("[SD] Impossible de localiser l'installation de Stable Diffusion (webui.bat introuvable).")
        return None

    _log(f"[SD] Démarrage automatique de Stable Diffusion (Headless) via : {script_path}")

    # 3. Préparation des arguments et variables d'environnement
    # --api active l'API REST, --nowebui désactive l'interface navigateur
    mandatory_args = ["--api", "--nowebui"]
    if extra_args:
        mandatory_args.extend(extra_args.strip().split())

    env = os.environ.copy()
    existing_args = env.get("COMMANDLINE_ARGS", "")
    all_cmd_args = f"{existing_args} {' '.join(mandatory_args)}".strip()
    env["COMMANDLINE_ARGS"] = all_cmd_args

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW

    cmd = ["cmd.exe", "/c", script_path] + mandatory_args if sys.platform == "win32" else [script_path] + mandatory_args

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=working_dir,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags
        )
    except Exception as e:
        _log(f"[SD] Échec lors du lancement du processus Stable Diffusion : {e}")
        return None

    # Anna est bien le créateur de ce processus
    _sd_process = proc
    _started_by_anna = True
    register_cleanup(proc)

    # 4. Attente active de disponibilité de l'API
    start_time = time.time()
    _log("[SD] Attente de la disponibilité de l'API Stable Diffusion...")

    while time.time() - start_time < timeout_seconds:
        elapsed = time.time() - start_time
        if callback_progress:
            try:
                callback_progress(elapsed, timeout_seconds)
            except Exception:
                pass

        api_ok, _ = check_sd_api(timeout=1.0)
        if api_ok:
            _log(f"[SD] Stable Diffusion opérationnel en {elapsed:.1f} secondes.")
            return proc

        # Vérification si le processus est mort prématurément
        if proc.poll() is not None:
            _log(f"[SD] Le processus s'est arrêté de façon inattendue avec le code {proc.returncode}.")
            _sd_process = None
            _started_by_anna = False
            return None

        time.sleep(1.0)

    _log(f"[SD] Timeout de {timeout_seconds}s dépassé. Arrêt du processus...")
    stop_sd(proc, force=True)
    return None

def stop_sd(proc=None, force=False):
    """
    Arrête proprement le processus Stable Diffusion lancé par Anna.

    NUANCE CRITIQUE :
    Si l'instance n'a PAS été démarrée par Anna (_started_by_anna == False)
    et que 'force' n'est pas activé, la fonction refuse d'arrêter le processus.
    """
    global _sd_process, _started_by_anna

    target_proc = proc if proc is not None else _sd_process

    if target_proc is None:
        return

    if not _started_by_anna and not force:
        _log("[SD] Arrêt ignoré : l'instance de Stable Diffusion n'a pas été lancée par Anna.")
        return

    _log(f"[SD] Fermeture du serveur Stable Diffusion lancé par Anna (PID: {target_proc.pid})...")
    try:
        if sys.platform == "win32":
            # Sous Windows, le script .bat a généré un arbre de processus python.exe.
            # taskkill avec /T (tree) et /F (force) est indispensable pour libérer la VRAM.
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(target_proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=True
                )
                _log("[SD] Arbre de processus Stable Diffusion nettoyé avec succès via taskkill.")
            except Exception as e:
                _log(f"[SD] Échec de taskkill ({e}), repli sur terminate()...")
                target_proc.terminate()
                target_proc.wait(timeout=3.0)
        else:
            target_proc.terminate()
            try:
                target_proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                target_proc.kill()
                target_proc.wait()
    except Exception as e:
        _log(f"[SD] Erreur lors de l'arrêt du processus Stable Diffusion : {e}")
    finally:
        if target_proc == _sd_process:
            _sd_process = None
            _started_by_anna = False

def register_cleanup(proc):
    """Enregistre le processus pour un nettoyage garanti à la fermeture."""
    global _sd_process, _started_by_anna
    _sd_process = proc
    _started_by_anna = True
    atexit.register(cleanup_on_exit)

def cleanup_on_exit():
    """Callback atexit appelé lors de la fermeture d'Anna."""
    global _sd_process, _started_by_anna
    if _started_by_anna and _sd_process is not None:
        stop_sd(_sd_process)
        _sd_process = None
        _started_by_anna = False

def initialize_auto_start():
    """
    Vérifie les réglages utilisateur et démarre Stable Diffusion au lancement d'Anna
    uniquement si le mode 'on_startup' est sélectionné.
    """
    try:
        from image_settings_manager import ImageSettingsManager
        settings = ImageSettingsManager()
        if settings.auto_start and settings.launch_mode == "on_startup":
            _log("[SD] Initialisation du démarrage automatique au lancement d'Anna...")
            import threading
            threading.Thread(
                target=start_sd_if_needed,
                kwargs={
                    "install_dir": settings.install_dir,
                    "extra_args": settings.extra_args
                },
                daemon=True
            ).start()
    except Exception as e:
        _log(f"[SD] Avertissement: Impossible d'initialiser le démarrage automatique : {e}")
