"""Daemon que aplica os atalhos Steam automaticamente ao grupo do COSMIC.

Fica rodando em segundo plano e verifica periodicamente se apareceram novos
arquivos ``.desktop`` (a Steam os recria ao instalar/lançar jogos). Quando
isso acontece, chama o mesmo núcleo usado pelo script manual.
"""

from __future__ import annotations

import argparse
import signal
import sys
import time

from . import __version__
from .cli import add_common_arguments, configure_logging, describe, options_from_args
from .mover import Options, run


def _signature(options: Options) -> tuple[tuple[str, int, int], ...]:
    """Snapshot dos arquivos .desktop monitorados (caminho, mtime, tamanho)."""
    files: list[tuple[str, int, int]] = []
    for source in options.sources:
        if not source.is_dir():
            continue
        for path in source.rglob("*.desktop"):
            try:
                stat = path.stat()
            except OSError:
                continue
            files.append((str(path), stat.st_mtime_ns, stat.st_size))
    return tuple(sorted(files))


def build_parser() -> argparse.ArgumentParser:
    """Parser do daemon automático."""
    parser = argparse.ArgumentParser(
        prog="cosmic-steam-shortcuts-mover-watch",
        description=(
            "Monitora novos atalhos Steam e os adiciona automaticamente ao grupo "
            "'Games' do COSMIC Launcher."
        ),
    )
    add_common_arguments(parser)
    parser.add_argument(
        "--interval",
        type=float,
        default=10.0,
        metavar="SEGUNDOS",
        help="intervalo entre verificações (padrão: 10)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada do daemon. Retorna o código de saída ao ser encerrado."""
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose, args.quiet)
    options = options_from_args(args)
    describe(options)

    if args.interval <= 0:
        print("Erro: --interval deve ser maior que zero.", file=sys.stderr)
        return 2

    stopping = False

    def request_stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    last_signature: tuple[tuple[str, int, int], ...] | None = None
    print(
        f"Monitorando {', '.join(str(path) for path in options.sources)} "
        f"a cada {args.interval:g}s. Ctrl+C para encerrar."
    )

    while not stopping:
        try:
            current = _signature(options)
            if current != last_signature:
                summary = run(options)
                if summary.added or summary.group_created:
                    print(
                        f"Atualizado: {len(summary.added)} atalho(s) no grupo "
                        f'"{options.group}".'
                    )
                last_signature = current
        except (ValueError, OSError) as exc:
            print(f"Erro: {exc}")
            last_signature = None

        deadline = time.monotonic() + args.interval
        while not stopping and time.monotonic() < deadline:
            time.sleep(min(0.5, deadline - time.monotonic()))

    print("Daemon encerrado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
