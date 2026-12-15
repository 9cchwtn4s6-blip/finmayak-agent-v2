"""SQLite-backed cosine search over the small public knowledge corpus."""

import hashlib
import json
import math
import re
import sqlite3
import threading
from pathlib import Path
from typing import Callable

from knowledge import CORPUS_VERSION, PASSAGES, Passage

INDEX_PATH = Path(__file__).with_name("logs") / "knowledge_vectors.sqlite3"
INDEX_LOCK = threading.Lock()

Embedding = tuple[float, ...]
SPARSE_MODEL = "char-trigrams-v1"


def text_vectors(texts: list[str], _model: str) -> list[list[float]]:
    """Represent text by counted character trigrams; no trained model or network call."""
    vectors = []
    for text in texts:
        counts = [0.0] * 512
        words = re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))
        for word in words:
            padded = f"^{word}$"
            for i in range(len(padded) - 2):
                gram = padded[i:i + 3].encode()
                bucket = int.from_bytes(hashlib.blake2s(gram, digest_size=2).digest(), "big") % len(counts)
                counts[bucket] += 1
        vectors.append([math.sqrt(value) for value in counts])
    return vectors


def _unit(values: list[float]) -> Embedding:
    if not values or len(values) > 8192 or any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
        raise ValueError("Повреждён вектор базы знаний")
    length = math.hypot(*values)
    if not 0 < length < math.inf:
        raise ValueError("Нулевая или недопустимая длина вектора")
    return tuple(value / length for value in values)


def _document_vectors(
    model: str, embed: Callable[[list[str], str], list[list[float]]],
) -> dict[str, Embedding]:
    # Store vectors for public documents only. The query vector stays in memory.
    with INDEX_LOCK:
        INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(INDEX_PATH, timeout=1)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS corpus (key TEXT PRIMARY KEY, vectors TEXT NOT NULL)")
            key = f"{CORPUS_VERSION}:{model}"
            row = db.execute("SELECT vectors FROM corpus WHERE key=?", (key,)).fetchone()
            if row:
                cached = json.loads(row[0])
                if isinstance(cached, dict) and set(cached) == {p.id for p in PASSAGES}:
                    return {name: _unit(value) for name, value in cached.items()}
            vectors = embed([f"{p.title}. {p.text}" for p in PASSAGES], model)
            if len(vectors) != len(PASSAGES):
                raise ValueError("Облако вернуло неполный индекс")
            data = {part.id: _unit(vector) for part, vector in zip(PASSAGES, vectors, strict=True)}
            with db:
                db.execute("DELETE FROM corpus")
                db.execute("INSERT INTO corpus VALUES (?, ?)", (key, json.dumps(data)))
            return data
        finally:
            db.close()


def rank_passages(
    question: str, candidates: tuple[Passage, ...], model: str,
    embed: Callable[[list[str], str], list[list[float]]],
) -> tuple[Passage, ...]:
    index = _document_vectors(model, embed)
    query = _unit(embed([question], model)[0])
    ranked = []
    for pos, part in enumerate(candidates):
        vector = index[part.id]
        if len(query) != len(vector):
            raise ValueError("Размерность поискового вектора не совпадает с индексом")
        # A small prior retains explicit term matches when the semantic ranks are close.
        score = sum(a * b for a, b in zip(query, vector, strict=True)) - .035 * pos
        ranked.append((score, part))
    return tuple(part for _, part in sorted(ranked, key=lambda item: -item[0]))
