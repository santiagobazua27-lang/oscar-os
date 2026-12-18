"""Los archivos de texto tienen finales de línea de Linux (LF).

Un script con CRLF no arranca en Linux («/usr/bin/env: 'bash\\r': No such file or directory»),
aunque en Windows (Git Bash) funcione. Esta prueba lo impide.
"""
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".dev-home", ".dev-media", "__pycache__", ".git", "salida"}
BINARY = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff2", ".zst", ".pyc"}


class LineEndingsTests(unittest.TestCase):
    def test_no_crlf_in_text_files(self):
        bad = []
        for root, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                path = Path(root) / name
                if path.suffix.lower() in BINARY:
                    continue
                if b"\r\n" in path.read_bytes():
                    bad.append(str(path.relative_to(ROOT)))
        self.assertEqual(bad, [], "Archivos con CRLF (conviértelos a LF): " + ", ".join(bad[:20]))

    def test_scripts_start_with_a_clean_shebang(self):
        for rel in ("scripts/instalar.sh", "session/oscar-hyprland-session", "session/oscar-hyprland-start",
                    "session/oscar-session", "session/oscar-greeter-session", "session/oscar-configurar-inicio",
                    "iso/construir.sh", "iso/airootfs/usr/local/bin/oscar-live-setup"):
            first = (ROOT / rel).read_bytes().split(b"\n", 1)[0]
            self.assertTrue(first.startswith(b"#!/usr/bin/env bash") and not first.endswith(b"\r"), rel)


if __name__ == "__main__":
    unittest.main()
