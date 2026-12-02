"""Testes do núcleo do mover (usam apenas a biblioteca padrão)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cosmic_steam_shortcuts_mover.mover import (
    Options,
    collect_shortcuts,
    decode_ron_string,
    desktop_id,
    encode_ron_string,
    is_steam_shortcut,
    read_desktop_entry,
    run,
    update_group,
)

SAMPLE_CONFIG = """[
    (
        name: "Games",
        icon: "folder-symbolic",
        filter: AppIds([
            "Balatro",
            "Baldur\\'s Gate 3",
        ]),
    ),
    (
        name: "Media",
        icon: "folder-symbolic",
        filter: AppIds([
            "mpv",
        ]),
    ),
]
"""


def desktop(name: str, app_id: int = 12345) -> str:
    return (
        "[Desktop Entry]\n"
        f"Name={name}\n"
        "Comment=Play this game on Steam\n"
        f"Exec=steam steam://rungameid/{app_id}\n"
        f"Icon=steam_icon_{app_id}\n"
        "Terminal=false\n"
        "Type=Application\n"
        "Categories=Game;\n"
    )


class MoverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "applications"
        (self.source / "steam-games").mkdir(parents=True)
        self.config = self.root / "groups"

    def write_desktop(self, relative: str, name: str) -> Path:
        path = self.source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(desktop(name), encoding="utf-8")
        return path

    def test_detects_steam_shortcuts(self) -> None:
        path = self.write_desktop("Balatro.desktop", "Balatro")
        entry = read_desktop_entry(path)
        self.assertIsNotNone(entry)
        self.assertTrue(is_steam_shortcut(entry))

    def test_ignores_other_desktop_files(self) -> None:
        path = self.source / "Firefox.desktop"
        path.write_text("[Desktop Entry]\nName=Firefox\nExec=firefox %u\nType=Application\n")
        entry = read_desktop_entry(path)
        self.assertIsNotNone(entry)
        self.assertFalse(is_steam_shortcut(entry))
        self.assertEqual(collect_shortcuts([self.source]), [])

    def test_desktop_id_follows_cosmic_rule(self) -> None:
        root_id = desktop_id(self.write_desktop("Balatro.desktop", "Balatro"), self.source)
        nested_id = desktop_id(
            self.write_desktop("steam-games/Hollow Knight.desktop", "Hollow Knight"), self.source
        )
        self.assertEqual(root_id, "Balatro")
        self.assertEqual(nested_id, "steam-games-Hollow Knight")

    def test_collect_is_recursive_and_deduplicated(self) -> None:
        self.write_desktop("Balatro.desktop", "Balatro")
        self.write_desktop("steam-games/Hollow Knight.desktop", "Hollow Knight")
        self.assertEqual(
            [entry_id for entry_id, _ in collect_shortcuts([self.source])],
            ["Balatro", "steam-games-Hollow Knight"],
        )

    def test_collect_filters(self) -> None:
        self.write_desktop("Balatro.desktop", "Balatro")
        self.write_desktop("Hollow Knight.desktop", "Hollow Knight")
        self.assertEqual(
            [entry_id for entry_id, _ in collect_shortcuts([self.source], include="^Balatro")],
            ["Balatro"],
        )
        self.assertEqual(
            [entry_id for entry_id, _ in collect_shortcuts([self.source], exclude="hollow")],
            ["Balatro"],
        )

    def test_ron_string_roundtrip(self) -> None:
        value = "Baldur's Gate \"3\"\\remastered"
        self.assertEqual(decode_ron_string(encode_ron_string(value)[1:-1]), value)

    def test_update_existing_group(self) -> None:
        updated, added = update_group(SAMPLE_CONFIG, "Games", ["Balatro", "Hollow Knight"], "x")
        self.assertEqual(added, ["Hollow Knight"])
        self.assertIn('"Hollow Knight",', updated)
        self.assertEqual(updated.count('"Balatro",'), 1)
        self.assertIn('name: "Media"', updated)

    def test_update_is_idempotent_and_handles_escapes(self) -> None:
        updated, added = update_group(SAMPLE_CONFIG, "Games", ["Rock'n Roll"], "x")
        self.assertEqual(added, ["Rock'n Roll"])
        self.assertIn('"Rock\\\'n Roll",', updated)
        again, added_again = update_group(updated, "Games", ["Rock'n Roll"], "x")
        self.assertEqual(added_again, [])
        self.assertEqual(again, updated)

    def test_creates_group_when_missing(self) -> None:
        updated, added = update_group(SAMPLE_CONFIG, "Games 2", ["Balatro"], "folder-symbolic")
        self.assertEqual(added, ["Balatro"])
        self.assertIn('name: "Games 2"', updated)
        self.assertIn('icon: "folder-symbolic"', updated)
        self.assertIn('"Balatro",', updated)

    def test_rejects_group_without_appids(self) -> None:
        config = '[\n    (\n        name: "Games",\n        filter: Categories(categories: ["Game"], exclude: [], include: []),\n    ),\n]\n'
        with self.assertRaises(ValueError):
            update_group(config, "Games", ["Balatro"], "x")

    def test_run_updates_config_with_backup(self) -> None:
        self.config.write_text(SAMPLE_CONFIG, encoding="utf-8")
        self.write_desktop("Balatro.desktop", "Balatro")
        self.write_desktop("Hollow Knight.desktop", "Hollow Knight")

        summary = run(Options(self.config, [self.source]))
        self.assertEqual(summary.added, ["Hollow Knight"])
        self.assertIn('"Hollow Knight",', self.config.read_text(encoding="utf-8"))
        self.assertIsNotNone(summary.backup)
        self.assertTrue(summary.backup.is_file())

    def test_dry_run_changes_nothing(self) -> None:
        self.config.write_text(SAMPLE_CONFIG, encoding="utf-8")
        self.write_desktop("Hollow Knight.desktop", "Hollow Knight")
        summary = run(Options(self.config, [self.source], dry_run=True))
        self.assertEqual(summary.added, ["Hollow Knight"])
        self.assertEqual(self.config.read_text(encoding="utf-8"), SAMPLE_CONFIG)
        self.assertIsNone(summary.backup)

    def test_run_creates_missing_config(self) -> None:
        self.write_desktop("Balatro.desktop", "Balatro")
        summary = run(Options(self.config, [self.source]))
        self.assertTrue(summary.group_created)
        self.assertIn('name: "Games"', self.config.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
