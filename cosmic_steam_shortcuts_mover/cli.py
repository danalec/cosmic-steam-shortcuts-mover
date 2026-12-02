"""CLI do script manual (uma execução) e opções compartilhadas com o daemon."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .mover import DEFAULT_GROUP, DEFAULT_ICON, Options, Summary, default_config_path, default_sources, run

LOG = logging.getLogger("cosmic-steam-shortcuts-mover")


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    """Adiciona as opções usadas tanto pelo script manual quanto pelo daemon."""
    parser.add_argument(
        "--config",
        type=Path,
        default=default_config_path(),
        help="arquivo de grupos do COSMIC App Library (padrão: $XDG_CONFIG_HOME/cosmic/.../groups)",
    )
    parser.add_argument(
        "--source",
        type=Path,
        action="append",
        dest="sources",
        help="diretório com atalhos .desktop (padrão: $XDG_DATA_HOME/applications); pode repetir",
    )
    parser.add_argument(
        "--group", default=DEFAULT_GROUP, help=f"nome da pasta/grupo (padrão: {DEFAULT_GROUP})"
    )
    parser.add_argument(
        "--icon",
        default=DEFAULT_ICON,
        help=f"ícone se o grupo precisar ser criado (padrão: {DEFAULT_ICON})",
    )
    parser.add_argument(
        "--include", metavar="REGEX", help="só adicionar IDs cujo nome casa com a expressão regular"
    )
    parser.add_argument(
        "--exclude", metavar="REGEX", help="ignorar IDs cujo nome casa com a expressão regular"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="mostrar o que seria feito sem alterar o config"
    )
    parser.add_argument(
        "--no-backup", action="store_true", help="não criar cópia .bak do arquivo de grupos"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="exibir detalhes de depuração")
    parser.add_argument("-q", "--quiet", action="store_true", help="exibir apenas o resumo final")


def options_from_args(args: argparse.Namespace) -> Options:
    """Constrói as opções do núcleo a partir dos argumentos parseados."""
    sources = [path.expanduser() for path in args.sources] if args.sources else default_sources()
    return Options(
        config=args.config.expanduser(),
        sources=sources,
        group=args.group,
        icon=args.icon,
        include=args.include,
        exclude=args.exclude,
        dry_run=args.dry_run,
        backup=not args.no_backup,
    )


def configure_logging(verbose: bool, quiet: bool) -> None:
    """Configura o logging compartilhado pelos dois scripts."""
    if verbose:
        level = logging.DEBUG
    elif quiet:
        level = logging.WARNING
    else:
        level = logging.INFO
    logging.basicConfig(
        level=level,
        format="%(levelname)-8s %(message)s" if verbose else "%(message)s",
        stream=sys.stdout,
    )


def describe(options: Options) -> None:
    """Exibe as opções efetivas no início da execução."""
    LOG.info("Config: %s", options.config)
    LOG.info("Origens: %s", ", ".join(str(path) for path in options.sources))
    LOG.info('Grupo: "%s"', options.group)
    if options.dry_run:
        LOG.info("Modo simulação: nenhum arquivo será alterado.")


def build_parser() -> argparse.ArgumentParser:
    """Parser do script manual (uma execução)."""
    parser = argparse.ArgumentParser(
        prog="cosmic-steam-shortcuts-mover",
        description="Adiciona de uma vez os atalhos Steam ao grupo 'Games' do COSMIC Launcher.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Exemplos:\n"
            "  cosmic-steam-shortcuts-mover --dry-run\n"
            "  cosmic-steam-shortcuts-mover -v\n"
            "  cosmic-steam-shortcuts-mover --group Jogos\n"
        ),
    )
    add_common_arguments(parser)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def print_summary(summary: Summary) -> None:
    """Imprime o resumo final de uma execução."""
    extra = " (grupo criado)" if summary.group_created else ""
    print(
        f"\nResumo: adicionados: {len(summary.added)}{extra}, "
        f"já presentes: {summary.already_present}."
    )


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada do script manual. Retorna o código de saída."""
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose, args.quiet)
    options = options_from_args(args)
    describe(options)

    try:
        summary = run(options)
    except (ValueError, OSError) as exc:
        LOG.error("%s", exc)
        return 2

    if not summary.added and not summary.group_created and not summary.already_present:
        LOG.info("Nenhum atalho da Steam encontrado.")
    print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
