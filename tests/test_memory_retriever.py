import unittest
import sys
import os

# Ajouter le chemin racine du projet pour les imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory_retriever import MemoryRetriever, extract_keywords
from config import CORE_MEMORY_IDS

class TestMemoryRetriever(unittest.TestCase):
    def setUp(self):
        self.retriever = MemoryRetriever()
        # Mock des sources de mémoire
        self.memory_sources = {
            "user_profile": {
                "nom": "Morgan",
                "prénom": "Morgan",
                "goûts": "musique et peinture",
                "linguistic_preference": "Morgan préfère le tutoiement"
            },
            "assistant_profile": {
                "nom": "Anna",
                "cheveux": "bleus",
                "couleur_cheveux": "bleus"
            },
            "facts": {
                "jardinage": {
                    "value": "Morgan aime le jardinage le week-end.",
                    "count": 2
                },
                "vaisselle": {
                    "value": "Morgan a fait la vaisselle hier soir.",
                    "count": 1
                },
                "tres_frequent": {
                    "value": "Un fait répété très souvent par l'utilisateur.",
                    "count": 10  # Doit être plafonné à 5
                }
            }
        }

    def test_extract_keywords(self):
        # Test de la tokenisation et du filtrage
        text = "Bonjour Morgan ! Est-ce que tu as fini de faire la vaisselle ?"
        kw = extract_keywords(text)
        # Morgan et vaisselle doivent être conservés. "tu", "est", "de", "la", "faire" doivent être filtrés.
        self.assertIn("morgan", kw)
        self.assertIn("vaisselle", kw)
        self.assertNotIn("tu", kw)
        self.assertNotIn("est", kw)
        self.assertNotIn("la", kw)

    def test_normalize_memories(self):
        # Test que les profils et faits sont correctement normalisés
        fiches = self.retriever._normalize_memories(self.memory_sources)
        ids = [f["id"] for f in fiches]
        
        # Vérifier la présence des IDs attendus
        self.assertIn("user_profile_nom", ids)
        self.assertIn("assistant_profile_cheveux", ids)
        self.assertIn("long_term_facts_jardinage", ids)
        
        # Vérifier le plafonnement de count à 5 pour l'importance
        tres_frequent_fiche = next(f for f in fiches if f["id"] == "long_term_facts_tres_frequent")
        self.assertEqual(tres_frequent_fiche["importance"], 5)
        
        # Vérifier la présence des tags générés
        nom_fiche = next(f for f in fiches if f["id"] == "user_profile_nom")
        self.assertIn("morgan", nom_fiche["tags"])
        self.assertIn("user", nom_fiche["tags"])

    def test_retrieve_core_memory(self):
        # Vérifier que les fiches CORE permanentes sont toujours incluses
        res = self.retriever.retrieve("Salut !", self.memory_sources)
        injected_ids = [f["id"] for f in res.injected_facts]
        
        for cid in CORE_MEMORY_IDS:
            self.assertIn(cid, injected_ids)

    def test_retrieve_scoring_relevance(self):
        res = self.retriever.retrieve("As-tu envie de faire du jardinage ?", self.memory_sources)
        injected_ids = [f["id"] for f in res.injected_facts]
        
        self.assertIn("long_term_facts_jardinage", injected_ids)

        detail = next(d for d in res.debug_details if d["id"] == "long_term_facts_jardinage")
        # Le score combine le tag, le texte de la fiche et son importance.
        self.assertEqual(detail["score"], 7)

    def test_guardrail_no_lexical_no_importance(self):
        # S'il n'y a aucun mot-clé correspondant, aucun fait non-CORE ne doit être injecté,
        # même s'il a une importance élevée (comme "tres_frequent" qui a count=10 -> importance=5).
        res = self.retriever.retrieve("La météo de demain sera-t-elle pluvieuse ?", self.memory_sources)
        injected_ids = [f["id"] for f in res.injected_facts]
        
        # Seulement les fiches CORE permanentes doivent être là
        dynamic_injected = [fid for fid in injected_ids if fid not in CORE_MEMORY_IDS]
        self.assertEqual(len(dynamic_injected), 0)

    def test_dialogue_recall_requires_distinctive_terms_or_a_named_subject(self):
        self.memory_sources["user_profile"].update({
            "atelier": "Bonjour partenaire. Je répare un télescope.",
            "lecture": "Bonjour partenaire. Je lis des romans historiques.",
            "voyages": "Bonjour partenaire. J’aime les îles.",
        })

        greeting = self.retriever.retrieve("Bonjour partenaire !", self.memory_sources, include_continuity=True)
        self.assertEqual({fact["id"] for fact in greeting.injected_facts}, set(CORE_MEMORY_IDS))

        detail = self.retriever.retrieve("Et le télescope ?", self.memory_sources, include_continuity=True)
        self.assertIn("user_profile_atelier", {fact["id"] for fact in detail.injected_facts})

        self.memory_sources["facts"].update({
            "atlas_materiaux": {"value": "Pour Atlas, nous utiliserons du bois."},
            "atlas_calendrier": {"value": "Le projet Atlas commence la semaine prochaine."},
        })
        named = self.retriever.retrieve("Parle-moi d’Atlas", self.memory_sources, include_continuity=True)
        self.assertTrue(
            {"long_term_facts_atlas_materiaux", "long_term_facts_atlas_calendrier"}
            <= {fact["id"] for fact in named.injected_facts}
        )

if __name__ == "__main__":
    unittest.main()
