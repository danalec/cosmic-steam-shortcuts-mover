"""Testes do corretor de IDs vazios."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cosmic_steam_shortcuts_mover import mover
from cosmic_steam_shortcuts_mover.fixer import run_fix

CONFIG = """[
    (
        name: "Games",
        icon: "folder-symbolic",
        filter: AppIds([
        ]),
    ),
]
"""

JAPANESE_GAME = """[Desktop Entry]
Name=ボクらの消しゴム落とし新学期
Comment=Play this game on Steam
Exec=steam steam://rungameid/2071020
Icon=steam_icon_2071020
Terminal=false
Type=Application
Categories=Game;
"""


class FixerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "applications"
        self.source.mkdir()
        self.config = self.root / "groups"
        self.config.write_text(CONFIG, encoding="utf-8")
        self.options = mover.Options(self.config, [self.source])

    def test_fixes_empty_id_and_updates_group(self) -> None:
        (self.source / ".desktop").write_text(JAPANESE_GAME, encoding="utf-8")
        summary = run_fix(self.options)

        self.assertEqual(len(summary.renamed), 1)
        self.assertEqual(summary.added, ["steam_2071020"])
        self.assertTrue((self.source / "steam_2071020.desktop").is_file())
        self.assertFalse((self.source / ".desktop").exists())
        self.assertIn('"steam_2071020",', self.config.read_text(encoding="utf-8"))
        self.assertIsNotNone(summary.backup)

    def test_dry_run_changes_nothing(self) -> None:
        path = self.source / ".desktop"
        path.write_text(JAPANESE_GAME, encoding="utf-8")
        summary = run_fix(mover.Options(self.config, [self.source], dry_run=True))
        self.assertEqual(len(summary.renamed), 1)
        self.assertTrue(path.is_file())
        self.assertEqual(self.config.read_text(encoding="utf-8"), CONFIG)

    def test_avoids_name_collision(self) -> None:
        (self.source / ".desktop").write_text(JAPANESE_GAME, encoding="utf-8")
        (self.source / "steam_2071020.desktop").write_text(JAPANESE_GAME, encoding="utf-8")
        summary = run_fix(self.options)
        self.assertEqual(summary.renamed[0][1].name, "steam_2071020-2.desktop")

    def test_nothing_to_fix(self) -> None:
        (self.source / "Balatro.desktop").write_text(JAPANESE_GAME, encoding="utf-8")
        summary = run_fix(self.options)
        self.assertEqual(summary.renamed, [])
        self.assertEqual(self.config.read_text(encoding="utf-8"), CONFIG)


if __name__ == "__main__":
    unittest.main()
