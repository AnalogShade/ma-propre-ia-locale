import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import unittest
from unittest.mock import MagicMock, patch
from agent_controller import AgentController

ctrl = AgentController()
ctrl.engine.get_response = MagicMock(return_value="Réponse de test")
ctrl.files.loaded_files = {"main.py": {"content": "print(1)", "numbered": "1: print(1)"}}
ctrl.files.last_file_load_success = True

with patch("planning_agent.PlanningAgent.generate_plan", return_value="<details><summary>📋 Plan</summary>Plan de test</details>") as mock_plan:
    with patch.object(ctrl.router, "process_intent", return_value={"handled": False, "action": "none", "message": "", "system_context": "", "semantic_intent": "CODE_MODIFICATION"}):
        res = ctrl.process_user_message_sync("Corrige le fichier main.py", status_callback=lambda x: None)
        print("Mock plan call count:", mock_plan.call_count)
        print("Content starts with plan:", res.get("content", "").startswith("<details><summary>📋 Plan</summary>Plan de test</details>"))
