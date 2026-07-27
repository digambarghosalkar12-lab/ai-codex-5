from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .paths import ensure_app_dirs


IGNORED_DIRECTORIES = {
    ".git",
    ".build",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "vendor",
}
MAX_INDEX_FILE_BYTES = 1_000_000
MAX_RETRIEVAL_SCAN_BYTES = 12_000_000
MAX_SEMANTIC_FILES = 200
EMBEDDING_MODEL = "nomic-embed-text"

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".swift": "Swift",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
}

SYMBOL_PATTERNS = {
    "Python": re.compile(r"^\s*(?:async\s+)?(def|class)\s+([A-Za-z_]\w*)", re.M),
    "JavaScript": re.compile(
        r"^\s*(?:export\s+)?(?:async\s+)?(function|class)\s+([A-Za-z_$][\w$]*)",
        re.M,
    ),
    "TypeScript": re.compile(
        r"^\s*(?:export\s+)?(?:async\s+)?(function|class|interface|type|enum)\s+([A-Za-z_$][\w$]*)",
        re.M,
    ),
    "Swift": re.compile(
        r"^\s*(?:public\s+|private\s+|internal\s+)?(func|class|struct|enum|protocol|actor)\s+([A-Za-z_]\w*)",
        re.M,
    ),
    "Go": re.compile(r"^\s*(func|type)\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)", re.M),
    "Rust": re.compile(
        r"^\s*(?:pub\s+)?(fn|struct|enum|trait|impl)\s+([A-Za-z_]\w*)",
        re.M,
    ),
}

IMPORT_PATTERNS = {
    "Python": re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", re.M),
    "JavaScript": re.compile(r"(?:from\s+|require\()[\"']([^\"']+)", re.M),
    "TypeScript": re.compile(r"(?:from\s+|require\()[\"']([^\"']+)", re.M),
    "Swift": re.compile(r"^\s*import\s+([A-Za-z_]\w*)", re.M),
    "Go": re.compile(r"^\s*import\s+(?:\(\s*)?[\"']([^\"']+)", re.M),
    "Rust": re.compile(r"^\s*(?:use|mod)\s+([^;]+)", re.M),
}


@dataclass(frozen=True)
class IndexStats:
    files: int
    symbols: int
    imports: int
    updated_files: int


def _database_path(root: Path) -> Path:
    project_id = hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:16]
    directory = ensure_app_dirs()["projects"] / project_id
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory / "index.sqlite3"


def _connect(root: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(_database_path(root))
    connection.executescript(
        """
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS files (
            path TEXT PRIMARY KEY,
            mtime_ns INTEGER NOT NULL,
            size INTEGER NOT NULL,
            language TEXT,
            content_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS symbols (
            path TEXT NOT NULL,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            line INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS symbols_name ON symbols(name);
        CREATE TABLE IF NOT EXISTS imports (
            path TEXT NOT NULL,
            target TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS imports_target ON imports(target);
        """
    )
    return connection


def _project_files(root: Path) -> Iterable[Path]:
    for current, directories, names in os.walk(root):
        directories[:] = [
            name
            for name in directories
            if name not in IGNORED_DIRECTORIES and not name.startswith(".")
        ]
        for name in names:
            path = Path(current) / name
            try:
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or path.stat().st_size > MAX_INDEX_FILE_BYTES
                ):
                    continue
            except OSError:
                continue
            yield path


def build_index(root: Path) -> IndexStats:
    root = root.resolve()
    connection = _connect(root)
    existing = {
        row[0]: (int(row[1]), int(row[2]))
        for row in connection.execute("SELECT path, mtime_ns, size FROM files")
    }
    seen: set[str] = set()
    updated = 0
    for path in _project_files(root):
        relative = str(path.relative_to(root))
        seen.add(relative)
        stat = path.stat()
        if existing.get(relative) == (stat.st_mtime_ns, stat.st_size):
            continue
        suffix = path.suffix.lower()
        language = LANGUAGES.get(suffix)
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        digest = hashlib.sha256(raw).hexdigest()
        with connection:
            connection.execute("DELETE FROM symbols WHERE path = ?", (relative,))
            connection.execute("DELETE FROM imports WHERE path = ?", (relative,))
            connection.execute(
                """
                INSERT INTO files(path, mtime_ns, size, language, content_hash)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    mtime_ns=excluded.mtime_ns,
                    size=excluded.size,
                    language=excluded.language,
                    content_hash=excluded.content_hash
                """,
                (relative, stat.st_mtime_ns, stat.st_size, language, digest),
            )
            if language in SYMBOL_PATTERNS:
                for match in SYMBOL_PATTERNS[language].finditer(text):
                    line = text.count("\n", 0, match.start()) + 1
                    connection.execute(
                        "INSERT INTO symbols(path, name, kind, line) VALUES (?, ?, ?, ?)",
                        (relative, match.group(2), match.group(1), line),
                    )
            if language in IMPORT_PATTERNS:
                for match in IMPORT_PATTERNS[language].finditer(text):
                    target = next(
                        (group for group in match.groups() if group),
                        "",
                    )
                    if target:
                        connection.execute(
                            "INSERT INTO imports(path, target) VALUES (?, ?)",
                            (relative, target),
                        )
        updated += 1

    removed = set(existing) - seen
    with connection:
        for relative in removed:
            connection.execute("DELETE FROM files WHERE path = ?", (relative,))
            connection.execute("DELETE FROM symbols WHERE path = ?", (relative,))
            connection.execute("DELETE FROM imports WHERE path = ?", (relative,))

    files = connection.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    symbols = connection.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
    imports = connection.execute("SELECT COUNT(*) FROM imports").fetchone()[0]
    connection.close()
    return IndexStats(files, symbols, imports, updated)


def search_index(root: Path, query: str, limit: int = 50) -> list[dict[str, object]]:
    connection = _connect(root.resolve())
    pattern = f"%{query}%"
    rows = connection.execute(
        """
        SELECT 'symbol', path, name, kind, line
        FROM symbols WHERE name LIKE ?
        UNION ALL
        SELECT 'import', path, target, 'import', 0
        FROM imports WHERE target LIKE ?
        LIMIT ?
        """,
        (pattern, pattern, limit),
    ).fetchall()
    connection.close()
    return [
        {
            "type": row[0],
            "path": row[1],
            "name": row[2],
            "kind": row[3],
            "line": row[4],
        }
        for row in rows
    ]


def index_summary(root: Path, limit: int = 120) -> str:
    connection = _connect(root.resolve())
    symbols = connection.execute(
        "SELECT path, name, kind, line FROM symbols ORDER BY path, line LIMIT ?",
        (limit,),
    ).fetchall()
    imports = connection.execute(
        "SELECT path, target FROM imports ORDER BY path LIMIT ?",
        (limit,),
    ).fetchall()
    connection.close()
    parts = ["## Indexed symbols"]
    parts.extend(f"{path}:{line} {kind} {name}" for path, name, kind, line in symbols)
    parts.append("\n## Indexed imports")
    parts.extend(f"{path} -> {target}" for path, target in imports)
    return "\n".join(parts)


_STOP_WORDS = {
    "about", "after", "agent", "change", "code", "create", "from", "have",
    "into", "make", "project", "should", "that", "this", "with", "work",
}


def retrieve_relevant_context(
    root: Path,
    objective: str,
    *,
    limit: int = 10,
    char_limit: int = 20_000,
) -> list[dict[str, object]]:
    """Return bounded lexical snippets related to the task objective."""
    tokens = {
        token.casefold()
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_-]{2,}", objective)
        if token.casefold() not in _STOP_WORDS
    }
    if not tokens:
        return []
    connection = _connect(root.resolve())
    rows = connection.execute(
        "SELECT path, size, language FROM files WHERE language IS NOT NULL "
        "ORDER BY size ASC, path ASC"
    ).fetchall()
    symbol_rows = connection.execute(
        "SELECT path, name FROM symbols"
    ).fetchall()
    connection.close()
    symbols_by_path: dict[str, list[str]] = {}
    for path, name in symbol_rows:
        symbols_by_path.setdefault(str(path), []).append(str(name))

    semantic_scores = _semantic_file_scores(
        root,
        objective,
        rows,
        symbols_by_path,
    )
    scanned = 0
    ranked: list[tuple[int, str, str]] = []
    for relative, size, _language in rows:
        size = int(size)
        if scanned + size > MAX_RETRIEVAL_SCAN_BYTES:
            continue
        scanned += size
        path = root / str(relative)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        folded = text.casefold()
        path_folded = str(relative).casefold()
        symbol_text = " ".join(symbols_by_path.get(str(relative), [])).casefold()
        score = 0
        first: int | None = None
        for token in tokens:
            occurrences = min(folded.count(token), 8)
            score += occurrences
            if token in path_folded:
                score += 8
            if token in symbol_text:
                score += 5
            position = folded.find(token)
            if position >= 0 and (first is None or position < first):
                first = position
        score += semantic_scores.get(str(relative), 0)
        if score <= 0:
            continue
        center = first or 0
        start = max(0, center - 300)
        end = min(len(text), start + 1_800)
        snippet = text[start:end]
        ranked.append((score, str(relative), snippet))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    output: list[dict[str, object]] = []
    used = 0
    for score, path, snippet in ranked[:limit]:
        remaining = char_limit - used
        if remaining <= 0:
            break
        bounded = snippet[:remaining]
        output.append({"path": path, "score": score, "snippet": bounded})
        used += len(bounded)
    return output


def _semantic_file_scores(
    root: Path,
    objective: str,
    rows: list[tuple[object, ...]],
    symbols_by_path: dict[str, list[str]],
) -> dict[str, int]:
    """Rank a bounded file set with the optional local embedding model."""
    documents: list[str] = []
    paths: list[str] = []
    for relative, size, _language in rows:
        if len(paths) >= MAX_SEMANTIC_FILES:
            break
        if int(size) > MAX_INDEX_FILE_BYTES:
            continue
        path = root / str(relative)
        try:
            text = path.read_text(encoding="utf-8")[:2_000]
        except (OSError, UnicodeDecodeError):
            continue
        paths.append(str(relative))
        documents.append(
            f"Path: {relative}\n"
            f"Symbols: {' '.join(symbols_by_path.get(str(relative), []))}\n"
            f"{text}"
        )
    if not documents:
        return {}
    try:
        vectors = _ollama_embed([objective, *documents])
    except RuntimeError:
        return {}
    query = vectors[0]
    ranked = sorted(
        (
            (_cosine_similarity(query, vector), path)
            for path, vector in zip(paths, vectors[1:])
        ),
        reverse=True,
    )[: min(20, len(paths))]
    return {
        path: max(1, 20 - rank)
        for rank, (_similarity, path) in enumerate(ranked)
    }


def _ollama_embed(texts: list[str]) -> list[list[float]]:
    payload = json.dumps(
        {"model": EMBEDDING_MODEL, "input": texts}
    ).encode()
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/embed",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            value = json.load(response)
    except (
        OSError,
        urllib.error.URLError,
        json.JSONDecodeError,
        TimeoutError,
    ) as error:
        raise RuntimeError(f"Embedding request failed: {error}") from error
    embeddings = value.get("embeddings") if isinstance(value, dict) else None
    if not isinstance(embeddings, list) or len(embeddings) != len(texts):
        raise RuntimeError("Embedding model returned an invalid response")
    try:
        return [[float(item) for item in vector] for vector in embeddings]
    except (TypeError, ValueError) as error:
        raise RuntimeError("Embedding model returned invalid vectors") from error


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)
