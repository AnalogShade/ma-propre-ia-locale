import os
import sys
import json
import time

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory_manager import MemoryManager
from memory_retriever import MemoryRetriever, extract_keywords
from agent_controller import AgentController
from config import CORE_MEMORY_IDS, MAX_RETRIEVED_FACTS, MIN_MEMORY_SCORE

print("=" * 80)
print("DIAGNOSTIC COMPLET DU SYSTÈME DE MÉMOIRE & CONVERSATION D'ANNA")
print("=" * 80)

# 1. État actuel des fichiers de données
print("\n--- 1. ÉTAT DES FICHIERS DE DONNÉES EN MÉMOIRE ---")
mem = MemoryManager()
print(f"• Messages dans l'historique court terme (data/history.json) : {len(mem.history)}")
print(f"• Champs profil utilisateur (data/user_profile.json) : {len(mem.user_profile)}")
for k, v in list(mem.user_profile.items())[:5]:
    print(f"    - {k} : {v}")
print(f"• Champs profil assistant (data/assistant_profile.json) : {len(mem.assistant_profile)}")
for k, v in mem.assistant_profile.items():
    print(f"    - {k} : {v}")
print(f"• Faits à long terme (data/long_term_facts.json) : {len(mem.facts)}")
confirmed_facts = [f for f in mem.facts.values() if f.get('count', 1) > 1]
print(f"    - Faits confirmés (count > 1) : {len(confirmed_facts)}")
for k, v in list(mem.facts.items())[:5]:
    print(f"    - [{k}] (count: {v.get('count')}) : {v.get('value')}")

# 2. Test de l'algorithme MemoryRetriever (Sélectivité)
print("\n--- 2. TEST DE SÉLECTIVITÉ DU RETRIEVER (MemoryRetriever) ---")
retriever = MemoryRetriever()
memory_sources = {
    "user_profile": mem.user_profile,
    "assistant_profile": mem.assistant_profile,
    "facts": mem.facts
}

test_queries = [
    "Bonjour Anna, comment tu t'appelles et quelle est ta personnalité ?",
    "Rappelle-moi quel est mon travail et sur quoi je programme ?",
    "Qu'est-ce qu'on a décidé pour le modèle de Speech To Text ?",
    "Quel temps fait-il aujourd'hui dehors ?"
]

for q in test_queries:
    print(f"\nRequête test : \"{q}\"")
    retrieved = retriever.retrieve(q, memory_sources)
    print(f"  • Mots-clés extraits : {retrieved.keywords_detected}")
    print(f"  • Faits injectés : {len(retrieved.injected_facts)} (Core: {len([f for f in retrieved.injected_facts if f['id'] in CORE_MEMORY_IDS])}, Dynamiques: {len([f for f in retrieved.injected_facts if f['id'] not in CORE_MEMORY_IDS])})")
    print(f"  • Faits ignorés (filtrés) : {retrieved.ignored_count}")
    if retrieved.debug_details:
        print("  • Détails des faits dynamiques retenus :")
        for d in retrieved.debug_details[:3]:
            print(f"      - {d['id']} (score {d['score']}) -> {d['reasons']}")
    else:
        print("  • Aucun fait dynamique (seuls les core memories sont injectés)")

# 3. Test du mécanisme de compression du contexte
print("\n--- 3. TEST DE LA GESTION DE FENÊTRE & COMPRESSION DE CONTEXTE ---")
compressed_file = "data/compressed_context.txt"
if os.path.exists(compressed_file):
    with open(compressed_file, "r", encoding="utf-8") as f:
        comp_text = f.read()
    print(f"• Tampon compressé présent : OUI ({len(comp_text)} caractères, ~{len(comp_text.split())} mots)")
    print("• Aperçu du tampon actuel :")
    for line in comp_text.splitlines()[:6]:
        print(f"    {line}")
else:
    print("• Tampon compressé présent : NON (aucun fichier)")

# 4. Simulation de rétention d'information sur plusieurs tours
print("\n--- 4. SIMULATION DE CONVERSATION MULTI-TOURS (Tenue de contexte) ---")
print("Vérification : que voit le LLM au tour 1, au tour 5, et au tour 15 ?")
ctrl = AgentController()
context_size = ctrl.settings.get_setting("history_context_size", 10)
print(f"• Taille de la fenêtre de discussion active : {context_size} derniers messages")

# Test d'élagage en mode CHAT vs CODE
msg_chat = "Salut Anna, dis-moi ce que tu penses de notre projet."
mode_chat, reason_chat = ctrl.detect_working_mode(msg_chat, "none", semantic_intent="CHAT")
print(f"• Détection mode message 1 : Mode={mode_chat} ({reason_chat})")

msg_code = "Ajoute une fonction de tri dans main.py"
ctrl.files.loaded_files = {"main.py": {"content": "def main(): pass", "numbered": "1: def main(): pass"}}
mode_code, reason_code = ctrl.detect_working_mode(msg_code, "load_context", semantic_intent="CODE_MODIFICATION")
print(f"• Détection mode message 2 : Mode={mode_code} ({reason_code})")

print("\n" + "=" * 80)
print("DIAGNOSTIC MÉMOIRE TERMINÉ")
print("=" * 80)
