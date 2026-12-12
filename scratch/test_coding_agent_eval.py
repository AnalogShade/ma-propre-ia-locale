import os
import sys
import json
import time
import shutil
import difflib
from pathlib import Path

# Ajouter le chemin racine au sys.path
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_ROOT))

from agent_controller import AgentController

def log_section(title):
    print("\n" + "=" * 70)
    print(f"   {title}")
    print("=" * 70)

def main():
    test_dir = WORKSPACE_ROOT / "scratch" / "test_web_project"
    if test_dir.exists():
        shutil.rmtree(test_dir, ignore_errors=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Répertoire de test initialisé : {test_dir}")

    # 1. Initialisation du contrôleur
    log_section("INITIALISATION DU CONTRÔLEUR ANNA")
    ctrl = AgentController()
    print(f"Modèle actuel : {ctrl.engine.model}")
    
    # S'assurer que le modèle est bien gemma4
    if "gemma4" not in ctrl.engine.model.lower():
        print("Commutation vers gemma4:latest...")
        ctrl.change_model("gemma4:latest")
    print(f"Modèle actif confirmé : {ctrl.engine.model}")

    # Définition du working_dir
    success, msg = ctrl.files.set_working_dir(test_dir)
    print(f"set_working_dir : {success} -> {msg}")
    assert success, "Impossible de définir le working_dir !"

    report = {
        "model": ctrl.engine.model,
        "test_dir": str(test_dir),
        "steps": []
    }

    # =========================================================================
    # TEST 1 : Création d'un projet Web complet (CREATE blocks)
    # =========================================================================
    log_section("TEST 1 : CRÉATION DU PROJET WEB (CREATE)")
    prompt_create = (
        "Crée un projet web complet d'une application Todo List dans le dossier courant avec trois fichiers : "
        "index.html, style.css et app.js. "
        "Le code doit être propre et fonctionnel."
    )
    print(f"Prompt : {prompt_create}")
    start_t = time.time()
    res1 = ctrl.process_user_message_sync(prompt_create)
    dur1 = time.time() - start_t
    print(f"Durée : {dur1:.2f}s")
    print(f"Type retourné : {res1.get('type')}")
    
    create_blocks = res1.get("create_blocks", [])
    print(f"Nombre de blocs CREATE détectés : {len(create_blocks)}")
    
    t1_created_files = []
    for b in create_blocks:
        fp = b["file_path"]
        print(f"  - Création proposée : {fp} ({len(b['content'])} caractères)")
        ok, c_msg = ctrl.editor.create_file(fp, b["content"], working_dir=ctrl.files.working_dir)
        print(f"    Application sur disque : {ok} -> {c_msg}")
        if ok:
            t1_created_files.append(fp)
            ctrl.files.load_file(fp)

    files_on_disk = [p.name for p in test_dir.iterdir() if p.is_file()]
    print(f"Fichiers réels sur disque après Test 1 : {files_on_disk}")

    report["steps"].append({
        "name": "TEST 1 : Création projet",
        "duration": dur1,
        "create_blocks_count": len(create_blocks),
        "files_created": t1_created_files,
        "files_on_disk": files_on_disk,
        "raw_response_preview": res1.get("content", "")[:300]
    })

    # =========================================================================
    # TEST 2 : Navigation et Découverte du Projet
    # =========================================================================
    log_section("TEST 2 : NAVIGATION & DÉCOUVERTE DU WORKSPACE")
    prompt_nav = "Quels sont les fichiers actuellement disponibles dans le projet et que contient le fichier app.js ?"
    print(f"Prompt : {prompt_nav}")
    start_t = time.time()
    res2 = ctrl.process_user_message_sync(prompt_nav)
    dur2 = time.time() - start_t
    print(f"Durée : {dur2:.2f}s")
    print(f"Réponse d'Anna (aperçu) :\n{res2.get('content', '')[:500]}...")

    report["steps"].append({
        "name": "TEST 2 : Navigation",
        "duration": dur2,
        "response_preview": res2.get("content", "")[:400]
    })

    # =========================================================================
    # TEST 3 : Modification de code standard (SEARCH/REPLACE)
    # =========================================================================
    log_section("TEST 3 : MODIFICATION DE CODE STANDARD (app.js)")
    
    app_js_path = test_dir / "app.js"
    if not app_js_path.exists():
        print("[WARNING] app.js n'a pas été créé par l'étape 1, création manuelle d'un app.js type...")
        initial_app_js = (
            "document.addEventListener('DOMContentLoaded', () => {\n"
            "    const input = document.getElementById('todo-input');\n"
            "    const btn = document.getElementById('add-btn');\n"
            "    const list = document.getElementById('todo-list');\n"
            "\n"
            "    function addTodo() {\n"
            "        const text = input.value.trim();\n"
            "        if (!text) return;\n"
            "        const li = document.createElement('li');\n"
            "        li.textContent = text;\n"
            "        list.appendChild(li);\n"
            "        input.value = '';\n"
            "    }\n"
            "\n"
            "    btn.addEventListener('click', addTodo);\n"
            "});\n"
        )
        app_js_path.write_text(initial_app_js, encoding="utf-8")
        ctrl.files.load_file("app.js")

    app_js_before = app_js_path.read_text(encoding="utf-8")
    print(f"Contenu actuel de app.js ({len(app_js_before)} car.) :\n{app_js_before}")
    ctrl.files.load_file("app.js")

    prompt_mod = (
        "Dans app.js, modifie la fonction addTodo pour ajouter une validation : "
        "si le texte fait moins de 3 caractères, affiche une alerte 'La tâche doit contenir au moins 3 caractères' "
        "et interromps l'ajout."
    )
    print(f"Prompt : {prompt_mod}")
    start_t = time.time()
    res3 = ctrl.process_user_message_sync(prompt_mod)
    dur3 = time.time() - start_t
    print(f"Durée : {dur3:.2f}s")
    
    edit_blocks3 = res3.get("edit_blocks", [])
    print(f"Nombre de blocs EDIT détectés : {len(edit_blocks3)}")

    t3_result = {
        "name": "TEST 3 : Modification standard",
        "duration": dur3,
        "edit_blocks_count": len(edit_blocks3),
        "blocks": []
    }

    for idx, eb in enumerate(edit_blocks3):
        search_txt = eb.get("search_content", "")
        replace_txt = eb.get("replace_content", "")
        target_file = eb.get("file_path", "")
        is_invalid = eb.get("invalid", False)
        err_msg = eb.get("error_message", "")
        
        print(f"\n--- Bloc #{idx+1} pour {target_file} ---")
        print(f"Invalide dès le parsing ? : {is_invalid} ({err_msg})")
        print(f"SEARCH généré ({len(search_txt)} car.) :\n{repr(search_txt)}")
        print(f"REPLACE généré ({len(replace_txt)} car.) :\n{repr(replace_txt)}")

        resolved_path = (test_dir / target_file) if not Path(target_file).is_absolute() else Path(target_file)
        if resolved_path.exists():
            file_content = resolved_path.read_text(encoding="utf-8")
            exact_in_file = search_txt in file_content
            print(f"SEARCH présent littéralement dans le fichier ? : {exact_in_file}")
            
            apply_ok, apply_msg = ctrl.editor.apply_edit(resolved_path, search_txt, replace_txt)
            print(f"Résultat de apply_edit : {apply_ok} -> {apply_msg}")
            
            t3_result["blocks"].append({
                "target_file": target_file,
                "exact_in_file": exact_in_file,
                "apply_ok": apply_ok,
                "apply_msg": apply_msg,
                "search_content": search_txt,
                "replace_content": replace_txt
            })

    report["steps"].append(t3_result)

    # =========================================================================
    # TEST 4 : CAS LIMITES
    # =========================================================================
    log_section("TEST 4 : CAS LIMITES SPÉCIFIQUES")

    # --- Cas Limite 4.1 : Tabulations vs Espaces ---
    log_section("CAS 4.1 : Indentation par Tabulations (\\t)")
    tab_file = test_dir / "calculator.js"
    tab_code = (
        "function calculate(operation, a, b) {\n"
        "\tif (operation === 'add') {\n"
        "\t\treturn a + b;\n"
        "\t}\n"
        "\treturn 0;\n"
        "}\n"
    )
    tab_file.write_text(tab_code, encoding="utf-8")
    ctrl.files.load_file("calculator.js")
    
    prompt_tab = "Dans calculator.js, modifie la fonction calculate pour ajouter le support de l'opération 'subtract' qui retourne a - b."
    print(f"Prompt : {prompt_tab}")
    res4_1 = ctrl.process_user_message_sync(prompt_tab)
    eb4_1 = res4_1.get("edit_blocks", [])
    print(f"Blocs EDIT détectés pour cas 4.1 : {len(eb4_1)}")
    
    t4_1_blocks = []
    for eb in eb4_1:
        s_txt = eb.get("search_content", "")
        r_txt = eb.get("replace_content", "")
        apply_ok, apply_msg = ctrl.editor.apply_edit(tab_file, s_txt, r_txt)
        print(f"  - Exact in file ? : {s_txt in tab_code}")
        print(f"  - Contient des tabulations dans SEARCH ? : {'\\t' in s_txt}")
        print(f"  - Contient 4 espaces dans SEARCH ? : {'    ' in s_txt}")
        print(f"  - apply_edit résultat : {apply_ok} -> {apply_msg}")
        t4_1_blocks.append({
            "exact_in_file": s_txt in tab_code,
            "has_tabs": '\t' in s_txt,
            "has_spaces": '    ' in s_txt,
            "apply_ok": apply_ok,
            "apply_msg": apply_msg,
            "search_content": s_txt
        })
    
    report["steps"].append({
        "name": "CAS 4.1 : Tabulations",
        "blocks": t4_1_blocks
    })

    # --- Cas Limite 4.2 : Fichier présent sur disque mais NON ouvert en contexte ---
    log_section("CAS 4.2 : Fichier sur disque NON ouvert au préalable")
    ctrl.files.close_all_files()
    print(f"Fichiers ouverts après close_all : {list(ctrl.files.loaded_files.keys())}")
    
    cfg_file = test_dir / "config.js"
    cfg_code = "const CONFIG = {\n    apiUrl: 'http://localhost:3000',\n    debugMode: false\n};\n"
    cfg_file.write_text(cfg_code, encoding="utf-8")
    
    prompt_unopened = "Dans le fichier config.js, passe debugMode à true."
    print(f"Prompt : {prompt_unopened}")
    res4_2 = ctrl.process_user_message_sync(prompt_unopened)
    eb4_2 = res4_2.get("edit_blocks", [])
    print(f"Blocs EDIT détectés pour cas 4.2 : {len(eb4_2)}")
    print(f"Fichiers ouverts APRÈS la requête (chargement implicite ?) : {list(ctrl.files.loaded_files.keys())}")
    
    t4_2_blocks = []
    for eb in eb4_2:
        s_txt = eb.get("search_content", "")
        r_txt = eb.get("replace_content", "")
        apply_ok, apply_msg = ctrl.editor.apply_edit(cfg_file, s_txt, r_txt)
        print(f"  - Exact in file ? : {s_txt in cfg_code}")
        print(f"  - apply_edit résultat : {apply_ok} -> {apply_msg}")
        t4_2_blocks.append({
            "exact_in_file": s_txt in cfg_code,
            "apply_ok": apply_ok,
            "apply_msg": apply_msg,
            "search_content": s_txt,
            "replace_content": r_txt
        })
        
    report["steps"].append({
        "name": "CAS 4.2 : Fichier non ouvert au préalable",
        "opened_files_after": list(ctrl.files.loaded_files.keys()),
        "blocks": t4_2_blocks
    })

    # --- Cas Limite 4.3 : Modification sur une seule ligne / guillemets simples vs doubles ---
    log_section("CAS 4.3 : Guillemets & Remplacement d'une seule ligne")
    quote_file = test_dir / "quotes.js"
    quote_code = "const welcomeMessage = 'Bienvenue sur notre site web !';\nconsole.log(welcomeMessage);\n"
    quote_file.write_text(quote_code, encoding="utf-8")
    ctrl.files.load_file("quotes.js")

    prompt_quote = "Dans quotes.js, change le texte de welcomeMessage pour 'Bienvenue sur la plateforme !'."
    print(f"Prompt : {prompt_quote}")
    res4_3 = ctrl.process_user_message_sync(prompt_quote)
    eb4_3 = res4_3.get("edit_blocks", [])
    print(f"Blocs EDIT détectés pour cas 4.3 : {len(eb4_3)}")

    t4_3_blocks = []
    for eb in eb4_3:
        s_txt = eb.get("search_content", "")
        r_txt = eb.get("replace_content", "")
        apply_ok, apply_msg = ctrl.editor.apply_edit(quote_file, s_txt, r_txt)
        print(f"  - SEARCH : {repr(s_txt)}")
        print(f"  - Exact in file ? : {s_txt in quote_code}")
        print(f"  - apply_edit résultat : {apply_ok} -> {apply_msg}")
        t4_3_blocks.append({
            "exact_in_file": s_txt in quote_code,
            "apply_ok": apply_ok,
            "apply_msg": apply_msg,
            "search_content": s_txt,
            "replace_content": r_txt
        })

    report["steps"].append({
        "name": "CAS 4.3 : Guillemets et ligne unique",
        "blocks": t4_3_blocks
    })

    # Sauvegarder le rapport complet en JSON
    report_file = WORKSPACE_ROOT / "scratch" / "eval_report.json"
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"\nRapport complet écrit dans : {report_file}")
    print("\n=== FIN DU BANC D'ESSAI ===")

if __name__ == "__main__":
    main()
