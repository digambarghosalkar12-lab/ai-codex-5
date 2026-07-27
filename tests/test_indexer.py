from pathlib import Path

from aicodex.indexer import (
    build_index,
    index_summary,
    retrieve_relevant_context,
    search_index,
)


def test_incremental_index_tracks_symbols_and_imports(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    source = project / "app.py"
    source.write_text("import json\n\nclass Worker:\n    pass\n")

    first = build_index(project)
    second = build_index(project)

    assert first.files == 1
    assert first.symbols == 1
    assert first.imports == 1
    assert first.updated_files == 1
    assert second.updated_files == 0
    assert search_index(project, "Worker")[0]["path"] == "app.py"
    assert "class Worker" in index_summary(project)


def test_index_removes_deleted_files(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    source = project / "gone.py"
    source.write_text("def removed():\n    pass\n")
    build_index(project)
    source.unlink()

    stats = build_index(project)

    assert stats.files == 0
    assert search_index(project, "removed") == []


def test_retrieval_prioritizes_objective_related_file(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    (project / "billing.py").write_text(
        "def calculate_invoice_total(items):\n    return sum(items)\n"
    )
    (project / "unrelated.py").write_text("def render_avatar():\n    return None\n")
    build_index(project)
    monkeypatch.setattr(
        "aicodex.indexer._ollama_embed",
        lambda _texts: (_ for _ in ()).throw(RuntimeError("not installed")),
    )
    results = retrieve_relevant_context(
        project,
        "Fix invoice total calculation in billing",
    )
    assert results[0]["path"] == "billing.py"
    assert "calculate_invoice_total" in results[0]["snippet"]


def test_embedding_model_adds_semantic_file_relevance(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    (project / "tokens.py").write_text(
        "def issue_credential():\n    return 'opaque'\n"
    )
    (project / "colors.py").write_text(
        "def palette():\n    return ['red', 'blue']\n"
    )
    build_index(project)

    def fake_embed(texts: list[str]) -> list[list[float]]:
        vectors = [[1.0, 0.0]]
        for text in texts[1:]:
            vectors.append(
                [1.0, 0.0] if "issue_credential" in text else [0.0, 1.0]
            )
        return vectors

    monkeypatch.setattr("aicodex.indexer._ollama_embed", fake_embed)
    results = retrieve_relevant_context(
        project,
        "Protect user sessions",
    )
    assert results[0]["path"] == "tokens.py"
