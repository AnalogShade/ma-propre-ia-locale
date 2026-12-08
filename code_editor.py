import json
import os
from pathlib import Path

from app_data import storage

class CodeEditor:
    def __init__(self):
        """
        Initialise le gestionnaire d'édition et de création sécurisée de fichiers.
        """
        pass

    def parse_create_blocks(self, text, diagnostics=None):
        """
        Analyse le texte pour extraire les blocs de création de fichiers.
        Format attendu :
        FILE: nom_du_fichier.ext
        <<<<<<< CREATE
        contenu...
        >>>>>>> CREATE
        
        Retourne une liste de dictionnaires :
        [
            {
                "file_path": "nom_du_fichier.ext",
                "content": "contenu..."
            },
            ...
        ]
        """
        blocks = []
        if not text:
            return blocks

        if isinstance(diagnostics, dict):
            diagnostics["raw_markers_create"] = diagnostics.get("raw_markers_create", 0) + text.count("<<<<<<< CREATE")
            diagnostics["raw_markers_create_end"] = diagnostics.get("raw_markers_create_end", 0) + text.count(">>>>>>> CREATE")
            if "incomplete_blocks" not in diagnostics:
                diagnostics["incomplete_blocks"] = []
            
        lines = text.splitlines()
        current_file = None
        in_block = False
        block_content = []
        
        active_block_info = None
        
        for line_idx, line in enumerate(lines, 1):
            stripped = line.strip()
            
            # Détection de l'en-tête du fichier
            if stripped.startswith("FILE:"):
                # On nettoie le chemin (retrait des espaces, backticks, guillemets)
                current_file = stripped[5:].strip().strip('`"\'* ')
                continue
                
            # Détection du début du bloc de création
            if stripped.startswith("<<<<<<< CREATE"):
                if current_file:
                    in_block = True
                    block_content = []
                    active_block_info = {
                        "line_num": line_idx,
                        "file_path": current_file,
                        "state": "create",
                        "preview": ""
                    }
                continue
                
            # Détection de la fin du bloc de création
            if stripped.startswith(">>>>>>> CREATE"):
                if in_block and current_file:
                    block_id = f"ch_create_{len(blocks)}"
                    blocks.append({
                        "id": block_id,
                        "file_path": current_file,
                        "content": "\n".join(block_content)
                    })
                    in_block = False
                    current_file = None
                    active_block_info = None
                continue
                
            # Accumulation du contenu (on préserve les espaces de début de ligne d'origine)
            if in_block:
                block_content.append(line)
                if active_block_info and len(active_block_info["preview"]) < 100:
                    active_block_info["preview"] += (line + "\n")[:100 - len(active_block_info["preview"])]
                    
        if active_block_info and isinstance(diagnostics, dict):
            diagnostics["incomplete_blocks"].append(active_block_info)
            
        return blocks

    def has_placeholders(self, text, file_path=None):
        """
        Détecte la présence d'ellipses, résumés ou commentaires indiquant des omissions
        (ex: ..., [inchangé], [autres sections]) dans un bloc de texte.
        Si file_path est fourni et existe, on vérifie si ces éléments sont réellement
        présents littéralement dans le fichier d'origine.
        """
        import re
        from pathlib import Path
        
        # Motifs de placeholders ou d'omissions
        patterns = [
            r"\.\.\.",  # ...
            r"\[[^\]]*(?:inchang|autres\s+sections|placeholder|code\s+existant|suite)[^\]]*\]", # [inchangé], [autres sections], [placeholder], [code existant], etc.
            r"/\*\s*\.\.\.\s*\*/", # /* ... */
            r"//\s*\.\.\.",        # // ...
            r"<!--\s*\.\.\.\s*-->", # <!-- ... -->
            r"/\*\s*(?:inchang|autres\s+sections|placeholder)[^*]*\*/", # /* autres sections */
            r"//\s*(?:inchang|autres\s+sections|placeholder)", # // autres sections
            r"<!--\s*(?:inchang|autres\s+sections|placeholder).*?-->" # <!-- autres sections -->
        ]
        
        text_lower = text.lower()
        has_pattern = False
        matching_patterns = []
        for pattern in patterns:
            if re.search(pattern, text_lower) or re.search(pattern, text):
                has_pattern = True
                matching_patterns.append(pattern)
                
        if not has_pattern:
            return False
            
        # Si aucun fichier n'est fourni, on considère par défaut que c'est un placeholder
        if not file_path:
            return True
            
        try:
            path = Path(file_path)
            if not path.exists():
                return True
                
            with open(path, 'r', encoding='utf-8') as f:
                file_content = f.read()
                
            # Premier test simple : si le bloc entier est présent littéralement dans le fichier,
            # ce n'est pas une omission, c'est du code existant légitime.
            text_normalized = text.replace("\r\n", "\n")
            file_normalized = file_content.replace("\r\n", "\n")
            if text_normalized in file_normalized:
                return False
                
            # Deuxième test : si le bloc entier n'est pas présent littéralement, on vérifie
            # si CHAQUE ligne suspecte du bloc SEARCH existe littéralement dans le fichier.
            lines = text.splitlines()
            for line in lines:
                line_lower = line.lower()
                is_suspect = False
                for pattern in matching_patterns:
                    if re.search(pattern, line_lower) or re.search(pattern, line):
                        is_suspect = True
                        break
                
                if is_suspect:
                    stripped_line = line.strip()
                    file_lines = [fl.strip() for fl in file_content.splitlines()]
                    if stripped_line not in file_lines:
                        # La ligne suspecte n'est pas dans le fichier d'origine, c'est un placeholder
                        return True
                        
            # Si toutes les lignes suspectes ont été trouvées, ce sont des éléments légitimes du fichier
            return False
            
        except Exception as e:
            # En cas d'erreur de lecture, par sécurité, on considère qu'il y a placeholder
            print(f"  [DEBUG EDITOR] Erreur lors de la validation du placeholder : {e}")
            return True

    def parse_search_replace_blocks(self, text, working_dir=None, diagnostics=None):
        """
        Analyse le texte pour extraire les blocs de modification de fichiers.
        Format attendu :
        FILE: nom_du_fichier.ext
        <<<<<<< SEARCH
        code existant...
        =======
        nouveau code...
        >>>>>>> REPLACE
        
        Retourne une liste de dictionnaires :
        [
            {
                "file_path": "nom_du_fichier.ext",
                "search_content": "code existant...",
                "replace_content": "nouveau code...",
                "invalid": bool,
                "error_message": str
            },
            ...
        ]
        """
        blocks = []
        if not text:
            return blocks

        if isinstance(diagnostics, dict):
            diagnostics["raw_markers_file"] = diagnostics.get("raw_markers_file", 0) + text.count("FILE:")
            diagnostics["raw_markers_search"] = diagnostics.get("raw_markers_search", 0) + text.count("<<<<<<< SEARCH")
            diagnostics["raw_markers_sep"] = diagnostics.get("raw_markers_sep", 0) + text.count("=======")
            diagnostics["raw_markers_replace"] = diagnostics.get("raw_markers_replace", 0) + text.count(">>>>>>> REPLACE")
            if "incomplete_blocks" not in diagnostics:
                diagnostics["incomplete_blocks"] = []
            if "rejected_blocks" not in diagnostics:
                diagnostics["rejected_blocks"] = []
            
        import json
        lines = text.splitlines()
        current_file = None
        state = "seeking"  # "seeking", "search", "replace"
        search_lines = []
        replace_lines = []
        
        active_block_info = None
        
        for line_idx, line in enumerate(lines, 1):
            stripped = line.strip()
            
            # Détection de l'en-tête du fichier
            if state == "seeking" and stripped.startswith("FILE:"):
                current_file = stripped[5:].strip().strip('`"\'* ')
                continue
                
            # Détection du début du bloc SEARCH
            if stripped.startswith("<<<<<<< SEARCH"):
                if current_file:
                    state = "search"
                    search_lines = []
                    replace_lines = []
                    active_block_info = {
                        "line_num": line_idx,
                        "file_path": current_file,
                        "state": "search",
                        "search_preview": "",
                        "replace_preview": ""
                    }
                continue
                
            # Détection de la séparation =======
            if state == "search" and stripped.startswith("======="):
                state = "replace"
                if active_block_info:
                    active_block_info["state"] = "replace"
                continue
                
            # Détection de la fin du bloc REPLACE
            if state == "replace" and stripped.startswith(">>>>>>> REPLACE"):
                if current_file:
                    search_str = "\n".join(search_lines)
                    replace_str = "\n".join(replace_lines)
                    
                    # Résolution du chemin absolu du fichier pour validation contextuelle
                    abs_path = current_file
                    if working_dir and current_file:
                        from pathlib import Path
                        try:
                            p = Path(current_file)
                            if not p.is_absolute():
                                abs_path = str((Path(working_dir) / p).resolve())
                        except Exception as path_err:
                            print(f"  [DEBUG EDITOR] Erreur de résolution de chemin : {path_err}")
                    
                    invalid = False
                    error_msg = ""
                    if self.has_placeholders(search_str, file_path=abs_path):
                        invalid = True
                        error_msg = (
                            "Rejeté : Le bloc SEARCH contient des ellipses, résumés ou placeholders "
                            "(comme '...', 'inchangé', 'autres sections'). Le bloc SEARCH doit être "
                            "une copie exacte, complète et continue du code à remplacer."
                        )
                        if isinstance(diagnostics, dict):
                            diagnostics["rejected_blocks"].append({
                                "file_path": current_file,
                                "line_num": active_block_info["line_num"] if active_block_info else line_idx,
                                "reason": error_msg,
                                "search_content": search_str[:200] + "..." if len(search_str) > 200 else search_str
                            })
                        
                    block_id = f"ch_edit_{len(blocks)}"
                    blocks.append({
                        "id": block_id,
                        "file_path": current_file,
                        "search_content": search_str,
                        "replace_content": replace_str,
                        "invalid": invalid,
                        "error_message": error_msg
                    })
                state = "seeking"
                current_file = None
                active_block_info = None
                continue
                
            # Accumulation du contenu selon l'état actuel (préservation des espaces)
            if state == "search":
                search_lines.append(line)
                if active_block_info and len(active_block_info["search_preview"]) < 100:
                    active_block_info["search_preview"] += (line + "\n")[:100 - len(active_block_info["search_preview"])]
            elif state == "replace":
                replace_lines.append(line)
                if active_block_info and len(active_block_info["replace_preview"]) < 100:
                    active_block_info["replace_preview"] += (line + "\n")[:100 - len(active_block_info["replace_preview"])]
                
        if active_block_info and isinstance(diagnostics, dict):
            diagnostics["incomplete_blocks"].append(active_block_info)
            
        return blocks

    def _create_backup(self, file_path):
        """
        Crée une copie de sauvegarde temporaire (.bak) du fichier ciblé.
        """
        try:
            path = Path(file_path)
            if not path.exists():
                return False
                
            backup_path = path.with_suffix(path.suffix + ".bak")
            import shutil
            shutil.copy2(path, backup_path)
            return True
        except Exception as e:
            print(f"  [DEBUG EDITOR] Erreur lors de la création de la sauvegarde pour {file_path} : {e}")
            return False

    def _restore_backup(self, file_path):
        """
        Restaure le fichier d'origine depuis sa sauvegarde (.bak) et supprime le fichier de sauvegarde.
        """
        try:
            path = Path(file_path)
            backup_path = path.with_suffix(path.suffix + ".bak")
            
            if not backup_path.exists():
                return False
                
            import shutil
            if path.exists():
                os.remove(path)
            shutil.move(backup_path, path)
            return True
        except Exception as e:
            print(f"  [DEBUG EDITOR] Erreur lors de la restauration de la sauvegarde pour {file_path} : {e}")
            return False

    def _delete_backup(self, file_path):
        """
        Supprime le fichier de sauvegarde (.bak) temporaire devenu inutile.
        """
        try:
            path = Path(file_path)
            backup_path = path.with_suffix(path.suffix + ".bak")
            if backup_path.exists():
                os.remove(backup_path)
                return True
            return False
        except Exception as e:
            print(f"  [DEBUG EDITOR] Erreur lors de la suppression de la sauvegarde pour {file_path} : {e}")
            return False

    def apply_edit(self, file_path, search_text, replace_text):
        """
        Applique une modification Search & Replace sécurisée sur le disque.
        Crée une sauvegarde .bak et effectue un rollback automatique en cas d'erreur.
        
        Retourne un tuple (success, message).
        """
        try:
            path = Path(file_path).resolve()
            if not path.exists():
                return False, f"Le fichier '{file_path}' n'existe pas."
                
            # Sécurité stricte anti-placeholders dans SEARCH
            if self.has_placeholders(search_text, file_path=path):

                return False, (
                    "La modification est refusée car le bloc SEARCH contient des ellipses, "
                    "des résumés ou des commentaires d'omission (comme '...', 'inchangé', 'autres sections'). "
                    "Le bloc SEARCH doit correspondre exactement et en continu au code réel à remplacer."
                )
                
            # Lire le contenu actuel
            with open(path, 'r', encoding='utf-8', newline='') as f:
                original_content = f.read()
                
            # Détection et normalisation des fins de ligne du fichier
            newline_char = "\n"
            if "\r\n" in original_content:
                newline_char = "\r\n"
                
            original_lines = original_content.splitlines()
            search_lines = search_text.splitlines()
            replace_lines = replace_text.splitlines()
            
            # --- CASCADE DE RECHERCHE ---
            new_content = None
            applied_level = None
            
            # NIVEAU 1 : Match Exact
            exact_count = original_content.count(search_text)
            if exact_count == 1:
                new_content = original_content.replace(search_text, replace_text, 1)
                applied_level = 1
            elif exact_count > 1:
                return False, "Le bloc de code à remplacer (SEARCH) est ambigu car il a été trouvé plusieurs fois exactement dans le fichier. Modification annulée."
            
            # NIVEAU 2 : Normalisation des Fins de Ligne
            if new_content is None:
                search_normalized_ends = search_text.replace("\r\n", "\n").replace("\n", newline_char)
                replace_normalized_ends = replace_text.replace("\r\n", "\n").replace("\n", newline_char)
                
                exact_count_l2 = original_content.count(search_normalized_ends)
                if exact_count_l2 == 1:
                    new_content = original_content.replace(search_normalized_ends, replace_normalized_ends, 1)
                    applied_level = 2
                elif exact_count_l2 > 1:
                    return False, "Le bloc de code à remplacer (SEARCH) est ambigu car il a été trouvé plusieurs fois après normalisation des fins de ligne. Modification annulée."
            
            # NIVEAU 3 : Match Contigu sans espaces ni indentation
            if new_content is None:
                import difflib
                
                def normalize_l3(line):
                    return "".join(line.split())
                    
                non_empty_orig = [(idx, normalize_l3(line)) for idx, line in enumerate(original_lines) if line.strip()]
                non_empty_search = [(idx, normalize_l3(line)) for idx, line in enumerate(search_lines) if line.strip()]
                
                if not non_empty_search:
                    return False, "Le bloc de code à remplacer (SEARCH) est vide. Modification annulée."
                    
                search_len = len(non_empty_search)
                orig_len = len(non_empty_orig)
                matched_starts = []
                
                for start_idx in range(orig_len - search_len + 1):
                    match = True
                    for offset in range(search_len):
                        if non_empty_orig[start_idx + offset][1] != non_empty_search[offset][1]:
                            match = False
                            break
                    if match:
                        matched_starts.append(start_idx)
                        
                if len(matched_starts) == 1:
                    first_orig_idx = non_empty_orig[matched_starts[0]][0]
                    last_orig_idx = non_empty_orig[matched_starts[0] + search_len - 1][0]
                    new_content_lines = original_lines[:first_orig_idx] + replace_lines + original_lines[last_orig_idx + 1:]
                    new_content = newline_char.join(new_content_lines)
                    applied_level = 3
                elif len(matched_starts) > 1:
                    return False, "Le bloc de code à remplacer (SEARCH) est ambigu car il correspond à plusieurs emplacements différents dans le fichier. Modification annulée."
            
            # NIVEAU 4 : Normalisation Unicode et Typographique
            if new_content is None:
                import unicodedata
                
                def normalize_l4(line):
                    if not line:
                        return ""
                    # Unicode NFC
                    line = unicodedata.normalize('NFC', line)
                    # Apostrophes
                    line = line.replace('’', "'").replace('`', "'").replace('‘', "'")
                    # Espaces insécables
                    line = line.replace('\xa0', ' ').replace('\u2007', ' ').replace('\u202F', ' ')
                    # Suppression des espaces blancs pour la comparaison
                    return "".join(line.split())
                
                non_empty_orig_l4 = [(idx, normalize_l4(line)) for idx, line in enumerate(original_lines) if line.strip()]
                non_empty_search_l4 = [(idx, normalize_l4(line)) for idx, line in enumerate(search_lines) if line.strip()]
                
                search_len_l4 = len(non_empty_search_l4)
                orig_len_l4 = len(non_empty_orig_l4)
                matched_starts_l4 = []
                
                for start_idx in range(orig_len_l4 - search_len_l4 + 1):
                    match = True
                    for offset in range(search_len_l4):
                        if non_empty_orig_l4[start_idx + offset][1] != non_empty_search_l4[offset][1]:
                            match = False
                            break
                    if match:
                        matched_starts_l4.append(start_idx)
                        
                if len(matched_starts_l4) == 1:
                    first_orig_idx = non_empty_orig_l4[matched_starts_l4[0]][0]
                    last_orig_idx = non_empty_orig_l4[matched_starts_l4[0] + search_len_l4 - 1][0]
                    new_content_lines = original_lines[:first_orig_idx] + replace_lines + original_lines[last_orig_idx + 1:]
                    new_content = newline_char.join(new_content_lines)
                    applied_level = 4
                elif len(matched_starts_l4) > 1:
                    return False, "Le bloc de code à remplacer (SEARCH) est ambigu après normalisation typographique. Modification annulée."
            
            # NIVEAU 5 (Historique) : Détection de bloc non-contigu (omissions de lignes)
            if new_content is None:
                norm_orig_only = [val for _, val in non_empty_orig]
                norm_search_only = [val for _, val in non_empty_search]
                
                matcher = difflib.SequenceMatcher(None, norm_search_only, norm_orig_only)
                matching_blocks = matcher.get_matching_blocks()
                
                total_matched_lines = sum(size for _, _, size in matching_blocks)
                
                if total_matched_lines == len(norm_search_only):
                    # On a trouvé toutes les lignes du bloc SEARCH dans le fichier, mais pas de façon contiguë.
                    start_orig_idx = matching_blocks[0].b
                    end_orig_idx = matching_blocks[-2].b + matching_blocks[-2].size - 1
                    
                    matched_orig_indices = set()
                    for match in matching_blocks[:-1]:
                        for offset in range(match.size):
                            matched_orig_indices.add(match.b + offset)
                            
                    skipped_orig_indices = [idx for idx in range(start_orig_idx, end_orig_idx + 1) if idx not in matched_orig_indices]
                    
                    def is_comment_or_whitespace(line):
                        s = line.strip()
                        if not s:
                            return True
                        if s.startswith('#') or s.startswith('//'):
                            return True
                        if s.startswith('/*') or s.endswith('*/') or s.startswith('*'):
                            return True
                        if s.startswith('<!--') or s.endswith('-->') or s.startswith('<!'):
                            return True
                        return False
                        
                    skipped_lines = [original_lines[non_empty_orig[idx][0]] for idx in skipped_orig_indices]
                    if all(is_comment_or_whitespace(line) for line in skipped_lines):
                        first_orig_idx = non_empty_orig[start_orig_idx][0]
                        last_orig_idx = non_empty_orig[end_orig_idx][0]
                        new_content_lines = original_lines[:first_orig_idx] + replace_lines + original_lines[last_orig_idx + 1:]
                        new_content = newline_char.join(new_content_lines)
                        applied_level = 5
                    else:
                        return False, (
                            "Le bloc de code à remplacer (SEARCH) semble contenir des omissions ou des lignes sautées.\n"
                            "Anna a probablement omis des sections de code inchangées pour économiser de la place.\n"
                            "Par mesure de sécurité pour éviter de corrompre votre fichier, la modification est refusée.\n"
                            "Conseil : Veuillez demander à Anna de découper ses modifications en blocs SEARCH/REPLACE plus petits et contigus."
                        )
                else:
                    return False, "Le bloc de code à remplacer (SEARCH) n'a pas été trouvé dans le fichier. Modification annulée."
            
            # Créer la sauvegarde de sécurité
            if not self._create_backup(path):
                return False, "Impossible de créer la sauvegarde de sécurité (.bak). Écriture annulée."
                
            try:
                # Écrire sur le disque
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(new_content)
                    
                # Supprimer la sauvegarde temporaire devenue inutile
                self._delete_backup(path)
                return True, "La modification a été appliquée avec succès."
            except Exception as write_error:
                # Rollback en cas d'erreur d'écriture physique
                self._restore_backup(path)
                return False, f"Erreur d'écriture sur le disque : {write_error}. Le fichier original a été restauré."
                
        except Exception as e:
            return False, f"Une erreur inattendue est survenue : {e}"

    def create_file(self, file_path, content, working_dir=None):
        """
        Crée un nouveau fichier sur le disque après validation de sécurité du chemin.
        
        Retourne un tuple (success, message).
        """
        try:
            path = Path(file_path)
            
            # Résolution du chemin absolu
            if not path.is_absolute() and working_dir:
                resolved_path = (Path(working_dir) / path).resolve()
            else:
                resolved_path = path.resolve()
                
            # Vérification de sécurité : interdire l'écriture hors du working_dir
            if working_dir:
                working_dir_path = Path(working_dir).resolve()
                try:
                    # Sur Python >= 3.9, is_relative_to est parfait
                    if not resolved_path.is_relative_to(working_dir_path):
                        return False, "Accès refusé : Impossible de créer un fichier en dehors du répertoire de travail."
                except AttributeError:
                    # Rétrocompatibilité Python < 3.9
                    try:
                        resolved_path.relative_to(working_dir_path)
                    except ValueError:
                        return False, "Accès refusé : Impossible de créer un fichier en dehors du répertoire de travail."
            
            # Vérifier si le dossier parent existe, sinon le créer
            resolved_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Écriture atomique sécurisée avec backup préalable si le fichier existait déjà
            had_previous = resolved_path.exists()
            if had_previous:
                self._create_backup(resolved_path)

            tmp_path = resolved_path.with_name(f".{resolved_path.name}.tmp")
            try:
                with open(tmp_path, 'w', encoding='utf-8', newline='') as f:
                    f.write(content)
                import os
                os.replace(tmp_path, resolved_path)
                if had_previous:
                    self._delete_backup(resolved_path)
            except Exception as write_err:
                if tmp_path.exists():
                    try:
                        import os
                        os.remove(tmp_path)
                    except Exception:
                        pass
                if had_previous:
                    self._restore_backup(resolved_path)
                return False, f"Erreur lors de l'écriture sécurisée : {write_err}"
                
            return True, f"Le fichier '{resolved_path.name}' a été créé avec succès."
            
        except Exception as e:
            return False, f"Erreur lors de la création du fichier : {e}"

    def start_session(self, working_dir, create_blocks, edit_blocks):
        """
        Enregistre la session d’édition dans le dossier de données d’Anna.
        """
        if not working_dir:
            return
            
        import time
        
        # Obtenir un identifiant de session unique basé sur le temps
        session_id = f"session_{int(time.time())}"
        
        # Construire les métadonnées pour chaque bloc
        files_data = {}
        
        for block in create_blocks:
            file_path = block.get("file_path", "inconnu")
            if file_path not in files_data:
                files_data[file_path] = {"changes": []}
                
            files_data[file_path]["changes"].append({
                "change_id": block.get("id"),
                "type": "create",
                "state": "PROPOSED",
                "content": block.get("content", ""),
                "error_message": None
            })
            
        for block in edit_blocks:
            file_path = block.get("file_path", "inconnu")
            if file_path not in files_data:
                files_data[file_path] = {"changes": []}
                
            files_data[file_path]["changes"].append({
                "change_id": block.get("id"),
                "type": "edit",
                "state": "FAILED" if block.get("invalid") else "PROPOSED",
                "search_content": block.get("search_content", ""),
                "replace_content": block.get("replace_content", ""),
                "error_message": block.get("error_message") if block.get("invalid") else None
            })
            
        session_data = {
            "session_id": session_id,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "files": files_data
        }
        
        try:
            with storage.lock:
                session_file = storage.path(storage.session_name(working_dir), write=True)
                session_file.parent.mkdir(parents=True, exist_ok=True)
                with session_file.open('w', encoding='utf-8', newline='') as f:
                    json.dump(session_data, f, ensure_ascii=False, indent=2)
            print(f"  [SESSION] Session {session_id} créée dans {session_file}")
        except Exception as e:
            print(f"  [DEBUG EDITOR] Erreur lors de l'écriture du fichier de session : {e}")

    def update_change_state(self, working_dir, change_id, state, error_message=None):
        """
        Met à jour l'état d'un changement unitaire dans le fichier de session.
        """
        if not working_dir:
            return False
            
        try:
            with storage.lock:
                session_file = storage.path(storage.session_name(working_dir), write=True)
                source = session_file
                if not source.exists() and Path(working_dir).resolve() != storage.project:
                    source = Path(working_dir) / ".anna" / "changes_session.json"
                if not source.exists():
                    return False
                with source.open(encoding='utf-8') as f:
                    session_data = json.load(f)
                for file_info in session_data.get("files", {}).values():
                    for change in file_info.get("changes", []):
                        if change.get("change_id") != change_id:
                            continue
                        change["state"] = state
                        if error_message is not None:
                            change["error_message"] = error_message
                        session_file.parent.mkdir(parents=True, exist_ok=True)
                        with session_file.open('w', encoding='utf-8', newline='') as f:
                            json.dump(session_data, f, ensure_ascii=False, indent=2)
                        return True
            return False
        except Exception as e:
            print(f"  [DEBUG EDITOR] Erreur lors de la mise à jour de la session : {e}")
            return False
