import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.config import ConfigurationError, load_settings


class EnvironmentConfigurationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name) / "project"
        self.project.mkdir()
        self.source = Path(directory.name) / "demo.env"
        self.source.write_text("LLM_API_KEY=fake-key\nLLM_MODEL=ignored\n", encoding="utf-8")
        self.local = self.project / ".env.local"
        self.local.write_text(
            f"LLM_ENABLED=true\nAI_SECRETS_FILE={self.source.as_posix()}\n",
            encoding="utf-8",
        )

    def test_development_resolves_external_key_without_mutating_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = load_settings(self.project)
            self.assertEqual(settings.llm_api_key, "fake-key")
            self.assertEqual(settings.llm_model, "gpt-6-sol")
            self.assertNotIn("fake-key", repr(settings))
            self.assertNotIn("LLM_API_KEY", os.environ)

    def test_process_environment_takes_priority(self):
        self.source.unlink()
        with patch.dict(os.environ, {"LLM_API_KEY": "runtime-key", "LLM_MODEL": "runtime-model"}, clear=True):
            settings = load_settings(self.project)
        self.assertEqual(settings.llm_api_key, "runtime-key")
        self.assertEqual(settings.llm_model, "runtime-model")

    def test_production_and_vercel_do_not_open_local_files(self):
        for runtime in ({"APP_ENV": "production"}, {"VERCEL": "1"}):
            with self.subTest(runtime=runtime), patch.dict(os.environ, runtime, clear=True):
                with patch("backend.config._read_env") as read:
                    self.assertFalse(load_settings(self.project).llm_enabled)
                    read.assert_not_called()

    def test_missing_source_fails_only_when_needed(self):
        self.source.unlink()
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ConfigurationError, "Cannot read"):
                load_settings(self.project)
        with patch.dict(os.environ, {"LLM_ENABLED": "false"}, clear=True):
            self.assertFalse(load_settings(self.project).llm_enabled)

    def test_local_secret_is_rejected(self):
        self.local.write_text("LLM_API_KEY=invalid-location\n", encoding="utf-8")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ConfigurationError, "outside"):
                load_settings(self.project)
