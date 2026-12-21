"""Frontend ES Modules smoke checks: imports, DOM IDs, Keychain hygiene, CSS & jsc syntax."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent.parent
JSC_PATH = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc")


class TestFrontendSmoke(unittest.TestCase):
    def test_es_modules_imports_dom_ids_and_security(self) -> None:
        html_path = ROOT / "static" / "index.html"
        css_path = ROOT / "static" / "styles.css"
        js_dir = ROOT / "static" / "js"

        html = html_path.read_text(encoding="utf-8")
        css = css_path.read_text(encoding="utf-8")
        html_ids = set(re.findall(r'id="([^"]+)"', html))

        self.assertIn('<script type="module" src="/static/js/main.js"></script>', html)
        self.assertIn('[data-theme="dark"]', css)
        self.assertIn(":focus-visible", css)

        js_files = sorted(js_dir.rglob("*.js"))
        self.assertGreaterEqual(len(js_files), 12)

        for jf in js_files:
            src = jf.read_text(encoding="utf-8")
            # Every relative ES import must resolve to an existing file
            for imp in re.findall(r'from\s+"([^"]+)"', src):
                target = (jf.parent / imp).resolve()
                self.assertTrue(target.is_file(), f"Broken ES import {imp} in {jf}")

            # Every static $("id") lookup must exist in index.html
            for dom_id in re.findall(r'\$\("([^"$]+)"\)', src):
                if dom_id.startswith("question-card-"):
                    continue
                self.assertIn(dom_id, html_ids, f"Missing DOM id #{dom_id} referenced in {jf}")

        # Verify savePreferences does not serialize plaintext API keys to localStorage
        settings_src = (js_dir / "views" / "settings.js").read_text(encoding="utf-8")
        save_prefs_block = settings_src.split("export function savePreferences()", 1)[1].split("export async function migrateLegacyPlaintextKeys", 1)[0]
        self.assertNotIn("wereadApiKey", save_prefs_block)
        self.assertNotIn("aiApiKey", save_prefs_block)
        self.assertNotIn("rememberKeys", save_prefs_block)

    def test_jsc_es_module_syntax_on_macos(self) -> None:
        if not JSC_PATH.is_file():
            self.skipTest("JavaScriptCore jsc helper not present on this platform")
        js_files = sorted((ROOT / "static" / "js").rglob("*.js"))
        for jf in js_files:
            proc = subprocess.run(
                [str(JSC_PATH), "--dumpException", "--ignoreUncaughtExceptions", "-m", str(jf)],
                capture_output=True,
                text=True,
            )
            combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
            self.assertEqual(proc.returncode, 0, f"jsc failed for {jf}: {combined}")
            self.assertNotIn("SyntaxError", combined, f"SyntaxError in {jf}: {combined}")
