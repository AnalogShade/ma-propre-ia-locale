import os
import sys
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_ROOT))

from agent_controller import AgentController

ctrl = AgentController()
test_dir = WORKSPACE_ROOT / "scratch" / "test_numbered_reproduce"
test_dir.mkdir(parents=True, exist_ok=True)
ctrl.files.set_working_dir(test_dir)

# Fichier Python avec quelques fonctions
test_code = """def get_discount(price, customer_type):
    if customer_type == 'VIP':
        return price * 0.20
    elif customer_type == 'REGULAR':
        return price * 0.05
    return 0.0

def process_order(price, customer_type):
    discount = get_discount(price, customer_type)
    final_price = price - discount
    return final_price
"""

target_file = test_dir / "discount.py"
target_file.write_text(test_code, encoding="utf-8")
ctrl.files.load_file("discount.py")

print("Fichier discount.py créé.")

# Test A : Requête implicite qui déclenche semantic_intent="CHAT"
prompt_implicit = "Corrige le bug dans la fonction de calcul de remise pour que les membres GOLD aient 15% de réduction."
print(f"\n--- TEST REQUÊTE IMPLICITE ---")
print(f"Prompt : {prompt_implicit}")

res_implicit = ctrl.process_user_message_sync(prompt_implicit)
print(f"Type retourné : {res_implicit.get('type')}")
edit_blocks = res_implicit.get("edit_blocks", [])
print(f"Blocs EDIT : {len(edit_blocks)}")
for b in edit_blocks:
    print("FILE:", b.get("file_path"))
    print("SEARCH:\n" + repr(b.get("search_content")))
    print("REPLACE:\n" + repr(b.get("replace_content")))
    ok, msg = ctrl.editor.apply_edit(target_file, b.get("search_content"), b.get("replace_content"))
    print(f"apply_edit: {ok} -> {msg}")

if not edit_blocks:
    print("Réponse textuelle d'Anna :")
    print(res_implicit.get("content", "")[:600])

# Test B : Fichier présent mais NON chargé dans loaded_files
ctrl.files.close_all_files()
print(f"\n--- TEST FICHIER NON CHARGÉ DANS LOADED_FILES ---")
prompt_unloaded = "Dans discount.py, ajoute une remise de 25% pour PLATINUM."
print(f"Fichiers ouverts avant : {list(ctrl.files.loaded_files.keys())}")
print(f"Prompt : {prompt_unloaded}")

res_unloaded = ctrl.process_user_message_sync(prompt_unloaded)
print(f"Fichiers ouverts après : {list(ctrl.files.loaded_files.keys())}")
edit_blocks_b = res_unloaded.get("edit_blocks", [])
print(f"Blocs EDIT : {len(edit_blocks_b)}")
for b in edit_blocks_b:
    print("FILE:", b.get("file_path"))
    print("SEARCH:\n" + repr(b.get("search_content")))
    print("REPLACE:\n" + repr(b.get("replace_content")))
    ok, msg = ctrl.editor.apply_edit(target_file, b.get("search_content"), b.get("replace_content"))
    print(f"apply_edit: {ok} -> {msg}")
