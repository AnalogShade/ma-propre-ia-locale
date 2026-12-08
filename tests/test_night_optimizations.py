import os
import sys
import unittest
from unittest.mock import MagicMock, patch
import tempfile
import shutil
from pathlib import Path

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ai_engine import AIEngine
from agent_controller import AgentController
from code_editor import CodeEditor

class TestNightOptimizations(unittest.TestCase):
    def setUp(self):
        self.ctrl = AgentController()
        self.editor = CodeEditor()

    def test_strip_thinking_tags(self):
        """Vérifie le nettoyage universel des balises <think> dans AIEngine."""
        raw_text = "<think>Analysons la demande de Louis...\nÉtape 1: vérifier les données.</think>Bonjour Louis ! Comment vas-tu ?"
        cleaned = AIEngine.strip_thinking(raw_text)
        self.assertEqual(cleaned, "Bonjour Louis ! Comment vas-tu ?")
        self.assertNotIn("<think>", cleaned)
        self.assertNotIn("</think>", cleaned)

        # Cas d'un texte normal sans balise
        normal_text = "Salut Anna, voici mon fichier."
        self.assertEqual(AIEngine.strip_thinking(normal_text), normal_text)

        # Cas d'un bloc non fermé (coupure en cours de réflexion)
        cut_text = "<think>Pensée interrompue par un timeout"
        self.assertEqual(AIEngine.strip_thinking(cut_text), "")

    def test_memory_anti_pollution_on_code_patches(self):
        """Vérifie que l'historique conversationnel ne stocke pas les blocs de code volumineux."""
        self.ctrl.engine.get_response = MagicMock(return_value=(
            "Voici la modification demandée :\n\n"
            "FILE: calcul.py\n"
            "<<<<<<< SEARCH\n"
            "def add(a, b):\n"
            "    return a\n"
            "=======\n"
            "def add(a, b):\n"
            "    return a + b\n"
            ">>>>>>> REPLACE\n\n"
            "Dis-moi si cela te convient !"
        ))

        with patch.object(self.ctrl.router, 'process_intent', return_value={
            "handled": False,
            "action": "none",
            "message": "",
            "system_context": "",
            "semantic_intent": "CODE_MODIFICATION"
        }):
            res = self.ctrl.process_user_message_sync("Corrige la fonction add")

        # 1. Le résultat retourné pour l'interface UI contient bien les balises et le patch
        self.assertIn("<<<<<<< SEARCH", res.get("content", ""))
        self.assertIn("def add(a, b):", res.get("content", ""))

        # 2. En revanche, l'historique de discussion court terme (data/history.json) est assaini
        last_saved = self.ctrl.memory.history[-1]["content"]
        self.assertNotIn("<<<<<<< SEARCH", last_saved)
        self.assertNotIn(">>>>>>> REPLACE", last_saved)
        self.assertIn("[Proposition de modification de code]", last_saved)
        self.assertIn("Dis-moi si cela te convient !", last_saved)

    def test_fast_path_memory_fact_extraction(self):
        """Vérifie que les messages triviaux ne déclenchent pas d'appel LLM inutile."""
        self.assertFalse(self.ctrl._should_extract_facts("ok"))
        self.assertFalse(self.ctrl._should_extract_facts("merci"))
        self.assertFalse(self.ctrl._should_extract_facts("salut"))
        self.assertFalse(self.ctrl._should_extract_facts("fais-le"))
        self.assertFalse(self.ctrl._should_extract_facts("d'accord"))

        # Messages contenant des déclarations personnelles (doivent être analysés)
        self.assertTrue(self.ctrl._should_extract_facts("Je préfère utiliser Python 3.13 pour ce projet"))
        self.assertTrue(self.ctrl._should_extract_facts("Mon prénom est Louis et j'aime la programmation"))
        self.assertTrue(self.ctrl._should_extract_facts("Anna, tes cheveux bleus sont superbes"))

    def test_atomic_create_file_with_backup_and_rollback(self):
        """Vérifie la création atomique et la restauration .bak en cas d'échec."""
        temp_dir = tempfile.mkdtemp()
        try:
            target_file = os.path.join(temp_dir, "test_file.txt")

            # Création initiale
            success, msg = self.editor.create_file(target_file, "Contenu original v1", working_dir=temp_dir)
            self.assertTrue(success)
            with open(target_file, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), "Contenu original v1")

            # Écrasement normal
            success, msg = self.editor.create_file(target_file, "Contenu mis a jour v2", working_dir=temp_dir)
            self.assertTrue(success)
            with open(target_file, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), "Contenu mis a jour v2")
            # Le backup .bak doit avoir été nettoyé
            self.assertFalse(os.path.exists(target_file + ".bak"))

            # Simulation d'un crash pendant le remplacement atomique (rollback automatique)
            with patch("os.replace", side_effect=OSError("Disque verrouillé")):
                fail_success, fail_msg = self.editor.create_file(target_file, "Contenu corrompu", working_dir=temp_dir)
                self.assertFalse(fail_success)
                self.assertIn("Erreur lors de l'écriture sécurisée", fail_msg)
                # Le fichier original doit avoir été restauré à v2
                with open(target_file, "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), "Contenu mis a jour v2")

        finally:
            shutil.rmtree(temp_dir)

if __name__ == "__main__":
    unittest.main()
