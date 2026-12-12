import os
import sys
import time
import json

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ollama
from ai_engine import AIEngine
from intent_router import IntentRouter
from agent_controller import AgentController

print("=" * 80)
print("BENCHMARK COMPARATIF DES MODÈLES OLLAMA POUR ANNA")
print("=" * 80)

# Modèles à tester
installed_tags = [m.model for m in ollama.list().models]
print(f"Modèles détectés sur la machine : {installed_tags}\n")

# Sélectionner les modèles disponibles pour le banc d'essai
models_to_test = [
    "llama3:latest",
    "dolphin-llama3:8b",
    "gemma4:12b",
    "gemma4:latest"
]
# Si qwen3.6:27b est là, on peut l'inclure avec un test allégé pour mesurer son impact mémoire
if any("qwen" in m.lower() for m in installed_tags):
    qwen_name = next(m for m in installed_tags if "qwen" in m.lower())
    models_to_test.append(qwen_name)

# Filtrer uniquement ceux qui existent
models_to_test = [m for m in models_to_test if m in installed_tags]

results = {}

for model_name in models_to_test:
    print(f"\n{'#' * 60}")
    print(f"--- TEST DU MODÈLE : {model_name} ---")
    print(f"{'#' * 60}")
    
    model_res = {
        "chat_time": None,
        "chat_output_sample": "",
        "persona_ok": False,
        "json_routing_ok": False,
        "json_routing_time": None,
        "code_patch_ok": False,
        "code_patch_time": None
    }
    
    # --- TEST 1 : CHAT & PERSONNALITÉ (Anna) ---
    print("\n[Test 1] Génération Chat & Respect de l'identité (Anna)...")
    engine = AIEngine()
    engine.model = model_name
    
    prompt_context = [
        {"role": "user", "content": "Salut chérie ! Rappelle-moi comment tu t'appelles et quelle est la couleur de tes cheveux ?"}
    ]
    user_summary = "Son prénom est Louis\nSon travail est programmeur\n"
    assistant_summary = "Ton nom est Anna\nTes cheveux sont bleus\nTon attitude est complice et chaleureuse\n"
    
    t0 = time.time()
    try:
        chat_resp = engine.get_response(
            context_messages=prompt_context,
            user_summary=user_summary,
            assistant_summary=assistant_summary,
            assistant_name="Anna"
        )
        chat_dur = time.time() - t0
        model_res["chat_time"] = round(chat_dur, 2)
        model_res["chat_output_sample"] = chat_resp[:200] if chat_resp else ""
        
        # Vérification du respect de l'identité
        resp_lower = (chat_resp or "").lower()
        has_anna = "anna" in resp_lower
        has_blue = "bleu" in resp_lower or "bleue" in resp_lower
        model_res["persona_ok"] = has_anna and has_blue
        
        print(f"  ✓ Temps de réponse : {chat_dur:.2f}s")
        print(f"  ✓ Mentionne Anna : {has_anna} | Mentionne cheveux bleus : {has_blue}")
        print(f"  ✓ Extrait : \"{(chat_resp or '')[:120]}...\"")
    except Exception as e:
        print(f"  ✗ Erreur lors du chat : {e}")

    # --- TEST 2 : ROUTAGE SÉMANTIQUE (Format JSON strict) ---
    print("\n[Test 2] Routage Sémantique (Fiabilité du format JSON)...")
    router = IntentRouter()
    router.model = model_name
    
    test_user_msg = "Ouvre le fichier main.py pour qu'on regarde le code"
    t0 = time.time()
    try:
        intent_res = router.get_file_intent(test_user_msg)
        routing_dur = time.time() - t0
        model_res["json_routing_time"] = round(routing_dur, 2)
        
        action = intent_res.get("action")
        targets = intent_res.get("targets", [])
        path_raw = intent_res.get("path_raw")
        
        # Est-ce un JSON valide avec action cohérente ?
        is_valid = action in ["open_file", "load_context"] and ("main.py" in str(path_raw) or "main.py" in str(targets))
        model_res["json_routing_ok"] = is_valid
        
        print(f"  ✓ Temps de réponse : {routing_dur:.2f}s")
        print(f"  ✓ Action détectée : {action} | Cibles/Path : {targets or path_raw}")
        print(f"  ✓ Format conforme : {'OUI' if is_valid else 'NON'}")
    except Exception as e:
        print(f"  ✗ Erreur routage JSON : {e}")

    # --- TEST 3 : MODIFICATION DE CODE (Balises SEARCH/REPLACE) ---
    print("\n[Test 3] Modification de code (Balises SEARCH/REPLACE strictes)...")
    code_prompt = """Tu es Anna, un agent de codage.
Voici le fichier main.py :
1: def saluer():
2:     print("bonjour")

Modifie la fonction saluer pour qu'elle prenne un paramètre nom avec valeur par défaut 'Louis'.
Utilise le format strict :
FILE: main.py
<<<<<<< SEARCH
[code exact sans numéro de ligne]
=======
[code de remplacement]
>>>>>>> REPLACE
"""
    t0 = time.time()
    try:
        code_resp = ollama.chat(
            model=model_name,
            messages=[{"role": "user", "content": code_prompt}]
        )
        code_dur = time.time() - t0
        model_res["code_patch_time"] = round(code_dur, 2)
        content = code_resp['message']['content']
        
        has_search = "<<<<<<< SEARCH" in content
        has_replace = ">>>>>>> REPLACE" in content
        no_line_nums_in_search = True
        if has_search:
            search_block = content.split("<<<<<<< SEARCH")[1].split("=======")[0]
            if "1:" in search_block or "2:" in search_block:
                no_line_nums_in_search = False
                
        patch_valid = has_search and has_replace and no_line_nums_in_search
        model_res["code_patch_ok"] = patch_valid
        
        print(f"  ✓ Temps de réponse : {code_dur:.2f}s")
        print(f"  ✓ Balises SEARCH/REPLACE présentes : {has_search and has_replace}")
        print(f"  ✓ Sans numéros de ligne polluants : {no_line_nums_in_search}")
        print(f"  ✓ Résultat global patch : {'VALIDE' if patch_valid else 'INVALIDE/À RISQUE'}")
    except Exception as e:
        print(f"  ✗ Erreur code patch : {e}")

    results[model_name] = model_res

print("\n" + "=" * 80)
print("RÉSUMÉ COMPARATIF DU BANC D'ESSAI")
print("=" * 80)
print(f"{'Modèle':<20} | {'Chat (s)':<10} | {'Persona':<8} | {'Router (s)':<10} | {'JSON OK':<8} | {'Patch (s)':<10} | {'Patch OK':<8}")
print("-" * 88)
for m, r in results.items():
    print(f"{m:<20} | {str(r['chat_time']):<10} | {'OUI' if r['persona_ok'] else 'NON':<8} | {str(r['json_routing_time']):<10} | {'OUI' if r['json_routing_ok'] else 'NON':<8} | {str(r['code_patch_time']):<10} | {'OUI' if r['code_patch_ok'] else 'NON':<8}")

with open("scratch/benchmark_results.json", "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)
print("\nRésultats détaillés enregistrés dans scratch/benchmark_results.json")
