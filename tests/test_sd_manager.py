import sys
import os
import unittest
from unittest.mock import patch, MagicMock
import tempfile
import shutil

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sd_manager
from image_settings_manager import ImageSettingsManager

class TestSDManager(unittest.TestCase):
    def setUp(self):
        sd_manager._sd_process = None
        sd_manager._started_by_anna = False

    def tearDown(self):
        sd_manager._sd_process = None
        sd_manager._started_by_anna = False

    def test_initial_state(self):
        self.assertFalse(sd_manager.is_started_by_anna())
        self.assertIsNone(sd_manager._sd_process)

    def test_find_sd_script_in_dir(self):
        temp_dir = tempfile.mkdtemp()
        try:
            bat_path = os.path.join(temp_dir, "webui.bat")
            with open(bat_path, "w") as f:
                f.write("@echo off\n")

            script_path, working_dir = sd_manager.find_sd_script(temp_dir)
            self.assertEqual(script_path, bat_path)
            self.assertEqual(working_dir, os.path.abspath(temp_dir))
        finally:
            shutil.rmtree(temp_dir)

    def test_started_by_anna_protection_refuses_kill_on_external_instance(self):
        """
        RÈGLE DE SÉCURITÉ CRITIQUE :
        Si l'instance n'a PAS été lancée par Anna (_started_by_anna == False),
        stop_sd() ne doit JAMAIS tenter de tuer le processus.
        """
        mock_proc = MagicMock()
        mock_proc.pid = 9999
        sd_manager._sd_process = mock_proc
        sd_manager._started_by_anna = False  # Instance externe !

        with patch("subprocess.run") as mock_subproc:
            sd_manager.stop_sd(mock_proc)
            mock_subproc.assert_not_called()
            mock_proc.terminate.assert_not_called()
            mock_proc.kill.assert_not_called()

    def test_cleanup_on_exit_only_triggers_if_started_by_anna(self):
        """
        cleanup_on_exit ne doit rien faire si l'instance est externe.
        """
        mock_proc = MagicMock()
        sd_manager._sd_process = mock_proc
        sd_manager._started_by_anna = False

        with patch.object(sd_manager, "stop_sd") as mock_stop:
            sd_manager.cleanup_on_exit()
            mock_stop.assert_not_called()

        # En revanche, si lancé par Anna :
        sd_manager._started_by_anna = True
        with patch.object(sd_manager, "stop_sd") as mock_stop:
            sd_manager.cleanup_on_exit()
            mock_stop.assert_called_once_with(mock_proc)

    def test_start_sd_if_needed_detects_already_running(self):
        """
        Si SD est déjà actif, start_sd_if_needed retourne None et marque _started_by_anna = False.
        """
        with patch.object(sd_manager, "is_sd_running", return_value=True):
            proc = sd_manager.start_sd_if_needed()
            self.assertIsNone(proc)
            self.assertFalse(sd_manager.is_started_by_anna())

    def test_image_settings_manager_new_fields(self):
        """
        Vérifie la persistance et les accesseurs des nouvelles options de cycle de vie.
        """
        temp_dir = tempfile.mkdtemp()
        try:
            settings_path = os.path.join(temp_dir, "test_settings.json")
            mgr = ImageSettingsManager(settings_file=settings_path)

            # Valeurs par défaut
            self.assertTrue(mgr.auto_start)
            self.assertEqual(mgr.launch_mode, "on_demand")
            self.assertEqual(mgr.extra_args, "")

            # Modifications
            mgr.set_auto_start(False)
            mgr.set_launch_mode("on_startup")
            mgr.set_extra_args("--medvram --xformers")

            self.assertFalse(mgr.auto_start)
            self.assertEqual(mgr.launch_mode, "on_startup")
            self.assertEqual(mgr.extra_args, "--medvram --xformers")
        finally:
            shutil.rmtree(temp_dir)

if __name__ == "__main__":
    unittest.main()
