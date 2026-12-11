import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "component" / "pc" / "persistence.py"


class PersistenceCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plugin_dir = self.root / "data" / "plugins" / "trpg_plugin"
        self.plugin_dir.mkdir(parents=True)
        self.target = self.root / "data" / "plugin_data" / "trpg_plugin" / "player_data"

    def _settings(self, plugin_dir=None, content=None):
        path = (plugin_dir or self.plugin_dir) / "data" / "settings" / "groups" / "123.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content or {"enabled": False}), encoding="utf-8")
        return path

    def _run(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.plugin_dir)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_settings_only_migration_is_verified_and_idempotent(self):
        original = self._settings()

        first = self._run()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("0 份可读取的人物卡 JSON", first.stdout)
        self.assertIn("1 份可读取的设置 JSON", first.stdout)
        migrated = self.target / "settings" / "groups" / "123.json"
        self.assertEqual(migrated.read_bytes(), original.read_bytes())
        self.assertTrue(original.exists())

        second = self._run()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("持久目录已包含旧数据", second.stdout)
        self.assertEqual(migrated.read_bytes(), original.read_bytes())

    def test_card_and_settings_migrate_together(self):
        self._settings()
        card_path = self.plugin_dir / "chara_data" / "42" / "24" / "card.json"
        card_path.parent.mkdir(parents=True)
        card = {"id": "24", "name": "Ada", "attributes": {"STR": 60}}
        card_path.write_text(json.dumps(card), encoding="utf-8")

        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 份可读取的人物卡 JSON", result.stdout)
        self.assertIn("1 份可读取的设置 JSON", result.stdout)
        self.assertEqual(
            json.loads((self.target / "chara_data" / "42" / "24" / "card.json").read_text(encoding="utf-8")),
            card,
        )

    def test_no_readable_data_still_fails_without_creating_target(self):
        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("未找到可读取的人物卡或群设置 JSON", result.stderr)
        self.assertFalse(self.target.exists())

    def test_unrelated_or_invalid_settings_json_does_not_count_as_data(self):
        cases = {
            "unrelated layout": ("archive/groups/123.json", '{"enabled": false}'),
            "unknown kind": ("other/123.json", '{"enabled": false}'),
            "malformed json": ("groups/123.json", "not json"),
            "non-object json": ("groups/123.json", '["enabled"]'),
        }
        for label, (relative, content) in cases.items():
            with self.subTest(label=label):
                settings = self.plugin_dir / "data" / "settings" / relative
                settings.parent.mkdir(parents=True, exist_ok=True)
                settings.write_text(content, encoding="utf-8")
                result = self._run()
                self.assertEqual(result.returncode, 2)
                self.assertIn("未找到可读取的人物卡或群设置 JSON", result.stderr)
                self.assertFalse(self.target.exists())
                settings.unlink()

    def test_settings_mismatch_is_preserved_and_rejected(self):
        source = self._settings(content={"enabled": False})
        target_settings = self.target / "settings" / "groups" / "123.json"
        target_settings.parent.mkdir(parents=True)
        target_settings.write_text('{"enabled": true}', encoding="utf-8")

        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("持久目录与旧数据有差异", result.stderr)
        self.assertEqual(json.loads(source.read_text(encoding="utf-8")), {"enabled": False})
        self.assertEqual(json.loads(target_settings.read_text(encoding="utf-8")), {"enabled": True})

    def test_non_directory_target_is_not_overwritten(self):
        self._settings()
        self.target.parent.mkdir(parents=True)
        self.target.write_text("keep", encoding="utf-8")

        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
