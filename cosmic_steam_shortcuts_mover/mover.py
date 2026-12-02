"""Núcleo do cosmic-steam-shortcuts-mover.

A grade *Applications* do COSMIC (cosmic-app-library) organiza os aplicativos
em grupos — as "pastas" visíveis no launcher. Esses grupos ficam em
``~/.config/cosmic/com.system76.CosmicAppLibrary/v1/groups``, no formato RON,
e cada grupo guarda uma lista de IDs de arquivos ``.desktop``.

O ID segue a mesma regra do COSMIC: o caminho relativo a ``applications`` com
``/`` substituído por ``-`` e sem o sufixo ``.desktop``. Por exemplo,
``steam-games/Balatro.desktop`` vira ``steam-games-Balatro``.

Este módulo descobre os atalhos da Steam e adiciona os IDs faltantes ao grupo
``Games``, sem mover arquivos e sem dependências de terceiros.
"""

from __future__ import annotations

import configparser
import logging
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

LOG = logging.getLogger("cosmic-steam-shortcuts-mover")

DEFAULT_GROUP = "Games"
DEFAULT_ICON = "folder-symbolic"

STEAM_URI_RE = re.compile(r"steam://(?:rungameid|run|install|open)/[0-9]+", re.IGNORECASE)
STEAM_ICON_RE = re.compile(r"steam_icon_[0-9]+", re.IGNORECASE)
STEAM_COMMENT_RE = re.compile(r"play this game on steam", re.IGNORECASE)

RON_STRING_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
RON_ESCAPE_RE = re.compile(r"\\(.)")


def default_config_path() -> Path:
    """Caminho do arquivo de grupos do COSMIC App Library."""
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")).expanduser()
    return config_home / "cosmic" / "com.system76.CosmicAppLibrary" / "v1" / "groups"


def default_sources() -> list[Path]:
    """Diretórios XDG de aplicativos do usuário."""
    data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")).expanduser()
    return [data_home / "applications"]


@dataclass
class Summary:
    """Resultado de uma execução."""

    added: list[str] = field(default_factory=list)
    already_present: int = 0
    group_created: bool = False
    backup: Path | None = None


@dataclass(frozen=True)
class Options:
    """Opções de execução do núcleo."""

    config: Path
    sources: list[Path]
    group: str = DEFAULT_GROUP
    icon: str = DEFAULT_ICON
    include: str | None = None
    exclude: str | None = None
    dry_run: bool = False
    backup: bool = True


def read_desktop_entry(path: Path) -> configparser.SectionProxy | None:
    """Lê a seção ``[Desktop Entry]`` de um arquivo .desktop."""
    parser = configparser.ConfigParser(
        interpolation=None,
        strict=False,
        comment_prefixes=("#",),
        inline_comment_prefixes=None,
        delimiters=("=",),
    )
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            parser.read_file(handle)
    except (OSError, configparser.Error) as exc:
        LOG.debug("Não foi possível ler %s: %s", path, exc)
        return None
    if not parser.has_section("Desktop Entry"):
        return None
    return parser["Desktop Entry"]


def is_steam_shortcut(entry: configparser.SectionProxy) -> bool:
    """Detecta se uma entrada .desktop pertence à Steam."""
    return bool(
        STEAM_URI_RE.search(entry.get("Exec", ""))
        or STEAM_ICON_RE.search(entry.get("Icon", ""))
        or STEAM_COMMENT_RE.search(entry.get("Comment", ""))
    )


def desktop_id(path: Path, source: Path) -> str:
    """Calcula o ID usado pelo COSMIC para um arquivo .desktop.

    O COSMIC pega o caminho após ``/applications/``, troca ``/`` por ``-`` e
    remove o sufixo ``.desktop``.
    """
    try:
        relative = path.resolve().relative_to(source.resolve())
    except ValueError:
        return path.stem
    parts = list(relative.parent.parts)
    name = relative.name
    if name.endswith(".desktop"):
        name = name[: -len(".desktop")]
    parts.append(name)
    return "-".join(parts)


def collect_shortcuts(
    sources: list[Path],
    include: str | None = None,
    exclude: str | None = None,
) -> list[tuple[str, Path]]:
    """Lista ``(id, caminho)`` dos atalhos Steam, sem duplicar IDs."""
    include_re = re.compile(include, re.IGNORECASE) if include else None
    exclude_re = re.compile(exclude, re.IGNORECASE) if exclude else None

    found: dict[str, Path] = {}
    for source in sources:
        if not source.is_dir():
            LOG.debug("Diretório de origem ignorado: %s", source)
            continue
        for path in sorted(source.rglob("*.desktop"), key=lambda item: str(item)):
            entry = read_desktop_entry(path)
            if entry is None or not is_steam_shortcut(entry):
                continue
            entry_id = desktop_id(path, source)
            if not entry_id:
                LOG.debug("ID vazio ignorado: %s", path)
                continue
            if include_re and not include_re.search(entry_id):
                continue
            if exclude_re and exclude_re.search(entry_id):
                continue
            found.setdefault(entry_id, path)
    return sorted(found.items())


def _skip_string(text: str, index: int) -> int:
    """Retorna o índice da aspas que fecha a string que começa em ``index``."""
    quote = text[index]
    index += 1
    while index < len(text):
        if text[index] == "\\":
            index += 2
            continue
        if text[index] == quote:
            return index
        index += 1
    raise ValueError("string RON não terminada")


def _find_matching(text: str, start: int, opener: str = "(", closer: str = ")") -> int:
    """Encontra o fechamento correspondente a ``text[start]``, ignorando strings."""
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char in ('"', "'"):
            index = _skip_string(text, index) + 1
            continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise ValueError(f"delimitador RON não fechado: {opener}{closer}")


def _group_spans(text: str) -> list[tuple[int, int]]:
    """Retorna os intervalos dos grupos ``(...)`` dentro da lista principal."""
    start = text.find("[")
    if start < 0:
        return []
    end = _find_matching(text, start, "[", "]")
    spans: list[tuple[int, int]] = []
    index = start + 1
    while index < end:
        char = text[index]
        if char in ('"', "'"):
            index = _skip_string(text, index) + 1
            continue
        if char == "(":
            close = _find_matching(text, index)
            spans.append((index, close + 1))
            index = close + 1
            continue
        index += 1
    return spans


def decode_ron_string(value: str) -> str:
    """Decodifica escapes básicos de strings RON."""
    mapping = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "'": "'", '"': '"', "\\": "\\"}

    def replace(match: re.Match[str]) -> str:
        char = match.group(1)
        return mapping.get(char, char)

    return RON_ESCAPE_RE.sub(replace, value)


def encode_ron_string(value: str) -> str:
    """Codifica uma string Python como string RON entre aspas duplas."""
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("'", "\\'")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _name_of(group_text: str) -> str | None:
    match = re.search(r"\bname\s*:\s*" + RON_STRING_RE.pattern, group_text)
    return decode_ron_string(match.group(1)) if match else None


def _appids_span(group_text: str) -> tuple[int, int] | None:
    """Retorna o intervalo do corpo da lista dentro de ``AppIds([...])``."""
    match = re.search(r"\bAppIds\s*\(\s*\[", group_text)
    if not match:
        return None
    open_bracket = group_text.index("[", match.start())
    close_bracket = _find_matching(group_text, open_bracket, "[", "]")
    return open_bracket + 1, close_bracket


def _indentation_of(body: str) -> str:
    """Detecta a indentação dos itens da lista a partir do primeiro item."""
    match = re.search(r"\n([ \t]*)\S", body)
    return match.group(1) if match else "            "


def update_group(text: str, group_name: str, ids: list[str], icon: str) -> tuple[str, list[str]]:
    """Adiciona ``ids`` ao grupo RON ``group_name``.

    Retorna o novo conteúdo e a lista de IDs efetivamente adicionados.
    """
    if not text.strip():
        text = "[\n]\n"

    added: list[str] = []
    for start, end in _group_spans(text):
        group_text = text[start:end]
        if _name_of(group_text) != group_name:
            continue
        span = _appids_span(group_text)
        if span is None:
            raise ValueError(f'grupo "{group_name}" não usa filtro AppIds')
        open_bracket, close_bracket = span
        body = group_text[open_bracket:close_bracket]
        existing = {decode_ron_string(match.group(1)) for match in RON_STRING_RE.finditer(body)}
        added = [entry_id for entry_id in ids if entry_id not in existing]
        if not added:
            return text, []

        indent = _indentation_of(body)
        head = body.rstrip()
        tail = body[len(head) :]
        additions = "".join(f"\n{indent}{encode_ron_string(entry_id)}," for entry_id in added)
        new_body = head + additions + tail
        absolute_start = start + open_bracket
        absolute_end = start + close_bracket
        return text[:absolute_start] + new_body + text[absolute_end:], added

    # Grupo não existe: cria um novo antes do ] final da lista.
    quoted = [encode_ron_string(entry_id) for entry_id in ids]
    lines = "".join(f"            {item},\n" for item in quoted)
    new_group = (
        f"    (\n"
        f"        name: {encode_ron_string(group_name)},\n"
        f"        icon: {encode_ron_string(icon)},\n"
        f"        filter: AppIds([\n{lines}        ]),\n"
        f"    ),\n"
    )
    root_close = _find_matching(text, text.index("["), "[", "]")
    return text[:root_close] + new_group + text[root_close:], ids


def _write_with_backup(path: Path, content: str, make_backup: bool) -> Path | None:
    """Escreve o arquivo de forma atômica, opcionalmente com backup."""
    path.parent.mkdir(parents=True, exist_ok=True)
    backup: Path | None = None
    if make_backup and path.exists():
        from datetime import datetime

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(f"{path.name}.bak-{stamp}")
        shutil.copy2(path, backup)

    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        delete=False,
    )
    try:
        with handle:
            handle.write(content)
        os.replace(handle.name, path)
    except BaseException:
        Path(handle.name).unlink(missing_ok=True)
        raise
    return backup


def run(options: Options) -> Summary:
    """Descobre atalhos Steam e atualiza o grupo do COSMIC Launcher."""
    shortcuts = collect_shortcuts(options.sources, options.include, options.exclude)
    ids = [entry_id for entry_id, _ in shortcuts]
    LOG.info("Atalhos Steam encontrados: %d", len(ids))

    if options.config.is_file():
        current = options.config.read_text(encoding="utf-8")
    else:
        current = "[\n]\n"
        LOG.info("Arquivo de grupos não existe; será criado: %s", options.config)

    updated, added = update_group(current, options.group, ids, options.icon)
    group_exists = any(
        _name_of(current[start:end]) == options.group for start, end in _group_spans(current)
    )
    summary = Summary(
        added=added,
        already_present=len(ids) - len(added),
        group_created=not group_exists,
    )

    if not added and not summary.group_created:
        LOG.info('Todos os atalhos já estão no grupo "%s".', options.group)
        return summary

    if options.dry_run:
        for entry_id in added:
            LOG.info("ADICIONAR  %s -> %s", entry_id, options.group)
        if summary.group_created:
            LOG.info('GRUPO      "%s" será criado', options.group)
        return summary

    summary.backup = _write_with_backup(options.config, updated, options.backup)
    for entry_id in added:
        LOG.info("ADICIONADO %s -> %s", entry_id, options.group)
    if summary.backup:
        LOG.info("Backup: %s", summary.backup)
    return summary
