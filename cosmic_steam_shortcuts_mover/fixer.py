"""Corrige atalhos Steam cujo ID gerado pelo COSMIC fica vazio.

O caso concreto é um arquivo chamado literalmente ``.desktop``: o COSMIC remove
o sufixo ``.desktop`` do caminho e o ID resultante é ``""``. Este script
renomeia o arquivo para ``steam_<appid>.desktop`` (usando o ID da URL da Steam)
e adiciona o novo ID ao grupo do launcher.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .cli import add_common_arguments, configure_logging, describe, options_from_args
from . import mover

STEAM_APPID_RE = re.compile(r"steam://rungameid/([0-9]+)", re.IGNORECASE)
INVALID_FILENAME_RE = re.compile(r"[^\w\- .()]", re.UNICODE)


@dataclass
class FixSummary:
    """Resultado da correção."""

    renamed: list[tuple[Path, Path]] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    backup: Path | None = None


def suggested_id(entry: object, path: Path) -> str:
    """Sugere um ID estável para o atalho que estava com ID vazio."""
    exec_line = entry.get("Exec", "")  # type: ignore[attr-defined]
    match = STEAM_APPID_RE.search(exec_line)
    if match:
        return f"steam_{match.group(1)}"

    name = entry.get("Name", path.stem)  # type: ignore[attr-defined]
    cleaned = INVALID_FILENAME_RE.sub("", str(name)).strip()[:80]
    return cleaned or "steam-shortcut"


def unique_target(path: Path, base: str) -> Path:
    """Escolhe um nome de arquivo livre dentro da mesma pasta."""
    candidate = path.with_name(f"{base}.desktop")
    if not candidate.exists():
        return candidate
    index = 2
    while True:
        candidate = path.with_name(f"{base}-{index}.desktop")
        if not candidate.exists():
            return candidate
        index += 1


def find_empty_id_shortcuts(sources: list[Path]) -> list[tuple[Path, Path, object]]:
    """Lista ``(arquivo, origem, entrada)`` dos atalhos com ID vazio."""
    found: list[tuple[Path, Path, object]] = []
    for source in sources:
        if not source.is_dir():
            continue
        for path in sorted(source.rglob("*.desktop")):
            if mover.desktop_id(path, source):
                continue
            entry = mover.read_desktop_entry(path)
            if entry is not None and mover.is_steam_shortcut(entry):
                found.append((path, source, entry))
    return found


def run_fix(options: mover.Options) -> FixSummary:
    """Renomeia os atalhos com ID vazio e atualiza o grupo do launcher."""
    summary = FixSummary()
    for path, _source, entry in find_empty_id_shortcuts(options.sources):
        base = suggested_id(entry, path)
        destination = unique_target(path, base)
        if not options.dry_run:
            path.rename(destination)
        summary.renamed.append((path, destination))

    if not summary.renamed:
        return summary

    result = mover.run(options)
    summary.added = result.added
    summary.backup = result.backup
    return summary


def build_parser() -> argparse.ArgumentParser:
    """Parser do script corretor."""
    parser = argparse.ArgumentParser(
        prog="cosmic-steam-shortcuts-fixer",
        description="Renomeia atalhos Steam com ID vazio e os adiciona ao grupo do COSMIC.",
    )
    add_common_arguments(parser)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada do script corretor."""
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose, args.quiet)
    options = options_from_args(args)
    describe(options)

    try:
        summary = run_fix(options)
    except (ValueError, OSError) as exc:
        print(f"Erro: {exc}")
        return 2

    for old, new in summary.renamed:
        verb = "RENOMEAR" if options.dry_run else "RENOMEADO"
        print(f"{verb} {old.name} -> {new.name}")

    if not summary.renamed:
        print("Nenhum atalho com ID vazio encontrado.")
    else:
        print(
            f"\nResumo: renomeados: {len(summary.renamed)}, "
            f"adicionados ao grupo: {len(summary.added)}."
        )
        if summary.backup:
            print(f"Backup: {summary.backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
