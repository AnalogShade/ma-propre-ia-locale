import os
import sys
import difflib
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_ROOT))

from agent_controller import AgentController

def test_scenario(ctrl, test_name, file_name, file_initial_content, user_prompt):
    print("\n" + "=" * 70)
    print(f"SCENARIO : {test_name}")
    print("=" * 70)
    
    test_dir = ctrl.files.working_dir
    target_file = Path(test_dir) / file_name
    target_file.write_text(file_initial_content, encoding="utf-8")
    
    # Recharger le fichier
    ctrl.files.load_file(file_name)
    
    print(f"Fichier créé : {file_name} ({len(file_initial_content.splitlines())} lignes)")
    print(f"Prompt utilisateur : '{user_prompt}'")
    
    res = ctrl.process_user_message_sync(user_prompt)
    
    edit_blocks = res.get("edit_blocks", [])
    print(f"Blocs de modification détectés : {len(edit_blocks)}")
    
    if not edit_blocks:
        print("[ÉCHEC DÉTECTION] Aucun bloc SEARCH/REPLACE généré par Anna !")
        print("Réponse brute (500 premiers caractères) :")
        print(res.get("content", "")[:500])
        return False
        
    for i, eb in enumerate(edit_blocks):
        print(f"\n--- Analyse du Bloc #{i+1} pour {eb.get('file_path')} ---")
        search_txt = eb.get("search_content", "")
        replace_txt = eb.get("replace_content", "")
        
        # 1. Test présence exacte
        exact = search_txt in file_initial_content
        print(f"1. Présence exacte dans le fichier : {exact}")
        
        # 2. Test apply_edit
        ok, msg = ctrl.editor.apply_edit(target_file, search_txt, replace_txt)
        print(f"2. Résultat apply_edit : {ok} -> {msg}")
        
        # 3. Diff si échec
        if not ok or not exact:
            print("\n3. Analyse des divergences entre SEARCH et le fichier :")
            # Trouver la section la plus proche dans le fichier
            orig_lines = file_initial_content.splitlines(keepends=True)
            search_lines = [l + "\n" for l in search_txt.splitlines()]
            
            matcher = difflib.SequenceMatcher(None, [l.strip() for l in search_lines], [l.strip() for l in orig_lines])
            best_match = matcher.find_longest_match(0, len(search_lines), 0, len(orig_lines))
            
            print(f"  Meilleure correspondance trouvée aux lignes {best_match.b+1} à {best_match.b + best_match.size} du fichier.")
            print("  --- Diff détaillé (ndiff) ---")
            diff = list(difflib.ndiff(
                [l.rstrip('\r\n') for l in orig_lines[max(0, best_match.b - 2): min(len(orig_lines), best_match.b + best_match.size + 2)]],
                [l.rstrip('\r\n') for l in search_lines]
            ))
            for d in diff:
                if d.startswith('- ') or d.startswith('+ ') or d.startswith('? '):
                    print(f"    {d}")
                    
    return True

def main():
    ctrl = AgentController()
    test_dir = WORKSPACE_ROOT / "scratch" / "test_bug_reproduce"
    test_dir.mkdir(parents=True, exist_ok=True)
    ctrl.files.set_working_dir(test_dir)
    
    # SCENARIO 1 : Fonction moyenne avec commentaires et indentation standard
    code_shop = """class ShoppingCart:
    def __init__(self):
        self.items = []
        self.discount = 0.0

    def add_item(self, name, price, quantity=1):
        # Ajout d'un article au panier
        self.items.append({
            'name': name,
            'price': price,
            'quantity': quantity
        })

    def calculate_total(self):
        total = 0
        for item in self.items:
            total += item['price'] * item['quantity']
        # Application de la remise globale
        if self.discount > 0:
            total = total * (1 - self.discount)
        return total

    def clear(self):
        self.items = []
"""
    test_scenario(
        ctrl,
        "Scénario 1 : Ajout de condition dans une fonction existante",
        "cart.py",
        code_shop,
        "Dans cart.py, modifie calculate_total pour que si le total dépasse 100 euros, une remise automatique de 10% soit appliquée même si self.discount est à 0."
    )
    
    # SCENARIO 2 : Code avec Tabulations réelles (\t)
    code_tabs = (
        "function formatUser(user) {\n"
        "\t// Formate les données utilisateur\n"
        "\tconst fullName = user.firstName + ' ' + user.lastName;\n"
        "\tconst email = user.email.toLowerCase();\n"
        "\treturn {\n"
        "\t\tname: fullName,\n"
        "\t\temail: email\n"
        "\t};\n"
        "}\n"
    )
    test_scenario(
        ctrl,
        "Scénario 2 : Fichier avec Tabulations réelles",
        "user.js",
        code_tabs,
        "Dans user.js, modifie formatUser pour ajouter un champ 'displayName' qui contient '@' suivi du prénom."
    )

    # SCENARIO 3 : Fichier avec du code compact / guillemets / ponctuation
    code_api = """const axios = require('axios');

async function fetchUserData(userId) {
    try {
        const response = await axios.get("https://api.example.com/users/" + userId);
        return response.data;
    } catch (err) {
        console.error("Erreur de récupération :", err);
        return null;
    }
}
"""
    test_scenario(
        ctrl,
        "Scénario 3 : Modification de gestion d'erreur avec guillemets mixtes",
        "api.js",
        code_api,
        "Dans api.js, modifie fetchUserData pour qu'en cas d'erreur, elle renvoie un objet { error: true, message: err.message } au lieu de null."
    )

if __name__ == "__main__":
    main()
