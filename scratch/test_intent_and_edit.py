import os
import sys
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_ROOT))

from agent_controller import AgentController

ctrl = AgentController()
queries = [
    "Corrige le bug dans la fonction de calcul",
    "Peux-tu regarder app.js et arranger le problème ?",
    "Il y a une erreur dans script.js, résous-la",
    "Dans main.py, le total est faux, corrige-le",
    "Change la couleur de fond en bleu dans style.css",
    "La fonction toggleTask ne fonctionne pas correctement, peux-tu la réparer ?"
]

print(f"Modèle actif : {ctrl.engine.model}")
for q in queries:
    intent = ctrl.router.get_file_intent(q)
    print(f"Query: {q}")
    print(f"  -> Action: {intent.get('action')}, Semantic: {intent.get('semantic_intent')}, Targets: {intent.get('targets')}")
