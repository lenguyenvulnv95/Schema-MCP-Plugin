# -*- coding: utf-8 -*-
"""Smoke tests. Run with:  python -I tests/test_smoke.py

Uses a throw-away fake Windows profile (USERPROFILE/APPDATA/LOCALAPPDATA), so it
never touches your real Claude configuration.
"""
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="schema_mcp_test_"))
HOME = TMP / "home"
LOCAL = HOME / "AppData" / "Local"
ROAM = HOME / "AppData" / "Roaming"
for p in (LOCAL, ROAM):
    p.mkdir(parents=True)
os.environ["USERPROFILE"] = str(HOME)
os.environ["HOME"] = str(HOME)
os.environ["LOCALAPPDATA"] = str(LOCAL)
os.environ["APPDATA"] = str(ROAM)

spec = importlib.util.spec_from_file_location("schema_manager", ROOT / "schema_manager.py")
sm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm)

PKG = LOCAL / "Packages" / "Claude_test"
CFG = PKG / "LocalCache" / "Local" / "Claude-3p" / "claude_desktop_config.json"
SKILLS = PKG / "LocalCache" / "Local" / "Claude-3p" / "local-agent-mode-sessions" / "skills-plugin" / "a" / "b" / "skills"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class SmokeTests(unittest.TestCase):
    def setUp(self):
        write(CFG, json.dumps({"mcpServers": {
            "ast-grep": {"command": "cmd.exe", "args": ["/c", "definitely-not-a-real-tool-xyz", "-y"]},
            "github": {"command": str(HOME / "missing" / "github-mcp-server.exe"), "args": ["stdio"]},
            "remote": {"type": "http", "url": "http://127.0.0.1:1/mcp"},
        }}))
        write(HOME / ".claude" / "settings.json", json.dumps({"enabledPlugins": {"demo@demo": True}}))
        write(SKILLS / "docx" / "SKILL.md", "---\nname: docx\ndescription: Word docs\n---\nbody")
        write(SKILLS / "custom-one" / "SKILL.md",
              "---\nname: custom-one\ndescription: >\n  Does a custom thing\n  across two lines\n---\nbody")
        sm.STORE_FILE.unlink(missing_ok=True)

    def test_scan_detects_everything(self):
        d = sm.scan_all()
        self.assertEqual({m["name"] for m in d["mcps"]}, {"ast-grep", "github", "remote"})
        self.assertEqual([p["name"] for p in d["plugins"]], ["demo@demo"])
        names = {s["name"] for s in d["skills"]}
        self.assertEqual(names, {"docx", "custom-one"})

    def test_every_skill_has_bilingual_purpose(self):
        for s in sm.scan_skills():
            for key in ("purpose", "usage"):
                self.assertTrue(s[key]["en"].strip(), (s["name"], key, "en"))
                self.assertTrue(s[key]["vi"].strip(), (s["name"], key, "vi"))
        custom = next(s for s in sm.scan_skills() if s["name"] == "custom-one")
        self.assertIn("custom thing", custom["purpose"]["en"])  # folded YAML parsed

    def test_all_builtin_skill_descriptions_exist(self):
        for name, meta in sm.KNOWN_SKILLS.items():
            for key in ("purpose", "usage"):
                self.assertTrue(meta[key]["en"] and meta[key]["vi"], (name, key))

    def test_environment_checks(self):
        by = {m["name"]: m["env"] for m in sm.scan_all()["mcps"]}
        self.assertEqual(by["ast-grep"]["status"], "missing_tool")
        self.assertEqual(by["ast-grep"]["tool"], "definitely-not-a-real-tool-xyz")  # not cmd.exe
        self.assertEqual(by["github"]["status"], "missing_file")
        self.assertTrue(by["github"]["canFixPath"])
        self.assertEqual(by["remote"]["status"], "http")

    def test_mcp_toggle_roundtrip_with_backup(self):
        item = f"mcp::{CFG}::github"
        sm.toggle_item(item, False)
        self.assertNotIn("github", json.loads(CFG.read_text(encoding="utf-8"))["mcpServers"])
        self.assertTrue(list(sm.BACKUP_DIR.glob("claude_desktop_config.json.*.bak")))
        sm.toggle_item(item, True)
        self.assertIn("github", json.loads(CFG.read_text(encoding="utf-8"))["mcpServers"])

    def test_skill_toggle_roundtrip(self):
        d = SKILLS / "docx"
        r = sm.toggle_item(f"skill::{d}", False)
        self.assertEqual(r["code"], "skill_off")
        self.assertFalse((d / "SKILL.md").exists())
        self.assertTrue((d / "SKILL.md.disabled").exists())
        off = next(s for s in sm.scan_skills() if s["name"] == "docx")
        self.assertFalse(off["enabled"])  # still detected while OFF
        sm.toggle_item(f"skill::{d}", True)
        self.assertTrue((d / "SKILL.md").exists())
        self.assertFalse((d / "SKILL.md.disabled").exists())

    def test_plugin_toggle(self):
        sm.toggle_item("plugin::demo@demo", False)
        data = json.loads((HOME / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertFalse(data["enabledPlugins"]["demo@demo"])

    def test_path_traversal_is_rejected(self):
        evil = TMP / "evil.json"
        write(evil, "{}")
        with self.assertRaises(sm.AppError):
            sm.toggle_item(f"mcp::{evil}::x", False)
        with self.assertRaises(sm.AppError):
            sm.toggle_item(f"skill::{TMP}", False)
        with self.assertRaises(sm.AppError):
            sm.update_mcp_command_path(f"mcp::{evil}::x", str(evil))

    def test_update_path(self):
        exe = TMP / "fake.exe"
        exe.write_bytes(b"MZ")
        sm.update_mcp_command_path(f"mcp::{CFG}::github", str(exe))
        cmd = json.loads(CFG.read_text(encoding="utf-8"))["mcpServers"]["github"]["command"]
        self.assertEqual(cmd, str(exe))
        with self.assertRaises(sm.AppError):
            sm.update_mcp_command_path(f"mcp::{CFG}::github", str(TMP / "nope.exe"))

    def test_i18n_keys_match(self):
        html = sm.HTML_PAGE
        block = re.search(r"const I18N = \{(.*?)\n\};", html, re.S).group(1)
        # A key is `name: "` ; words inside strings are followed by `{` or text.
        key_re = r'(?:^|,)[ \t]*([a-z_0-9]+):\s*"'
        en = set(re.findall(key_re, block.split("  vi: {")[0], re.M))
        vi = set(re.findall(key_re, block.split("  vi: {")[1], re.M))
        en.discard("en"); vi.discard("vi")
        self.assertEqual(en - vi, set(), "keys missing in Vietnamese")
        self.assertEqual(vi - en, set(), "keys missing in English")
        used = set(re.findall(r'data-i18n="([a-z_0-9]+)"', html))
        self.assertEqual(used - en, set(), "data-i18n keys without translation")

    def test_error_codes_are_translated(self):
        html = sm.HTML_PAGE
        src = (ROOT / "schema_manager.py").read_text(encoding="utf-8")
        for code in set(re.findall(r'AppError\("([a-z_]+)"', src)):
            self.assertIn(f"{code}:", html, f"{code} has no UI translation")


if __name__ == "__main__":
    unittest.main(verbosity=2)
