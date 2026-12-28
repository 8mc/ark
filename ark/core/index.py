"""Offline full-text (BM25) and vector (TF-IDF cosine) search index.

No external search engine, no embeddings API, no network. A searchable
civilization fits in a single JSON file.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

_CJK = re.compile(r"[\u3400-\u9fff]+")
_WORD = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
STOPWORDS = frozenset({"的", "了", "和", "是", "在", "与", "及", "the", "of", "and", "a", "to", "in"})


def tokenize(text: str) -> list[str]:
    """Chinese bigram + Latin word tokenizer, designed for zero-dependency use."""
    tokens: list[str] = []
    for chunk in _CJK.findall(text.lower()):
        # Unigrams make single-character queries possible; bigrams carry
        # the discriminative power of Chinese word boundaries.
        for char in chunk:
            if char not in STOPWORDS:
                tokens.append(char)
        for i in range(len(chunk) - 1):
            bigram = chunk[i:i + 2]
            if bigram not in STOPWORDS:
                tokens.append(bigram)
    for word in _WORD.findall(text.lower()):
        if word not in STOPWORDS and len(word) > 1:
            tokens.append(word)
    return tokens


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    body: str
    tags: tuple[str, ...] = field(default_factory=tuple)
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "title": self.title, "body": self.body,
            "tags": list(self.tags), "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Document:
        return cls(
            id=data["id"], title=data["title"], body=data.get("body", ""),
            tags=tuple(data.get("tags", [])), metadata=data.get("metadata", {}),
        )

    def searchable_text(self) -> str:
        return " ".join([self.title, self.title, " ".join(self.tags), self.body])


@dataclass(frozen=True)
class SearchHit:
    doc_id: str
    title: str
    score: float
    bm25: float
    similarity: float
    snippet: str

    def to_dict(self) -> dict:
        return {
            "doc_id": self.doc_id, "title": self.title, "score": round(self.score, 6),
            "bm25": round(self.bm25, 6), "similarity": round(self.similarity, 6),
            "snippet": self.snippet,
        }


class SearchIndex:
    """BM25 + TF-IDF hybrid index with persistence."""

    def __init__(self, documents: Iterable[Document] = (), k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.documents: dict[str, Document] = {}
        self._tfs: dict[str, Counter] = {}
        self._lengths: dict[str, int] = {}
        self._postings: dict[str, dict[str, int]] = defaultdict(dict)
        self._idf: dict[str, float] = {}
        self._vectors: dict[str, dict[str, float]] = {}
        self._norms: dict[str, float] = {}
        for doc in documents:
            self.add(doc)
        self._rebuild_stats()

    def add(self, doc: Document) -> None:
        self.documents[doc.id] = doc
        tf = Counter(tokenize(doc.searchable_text()))
        self._tfs[doc.id] = tf
        self._lengths[doc.id] = sum(tf.values())
        for term, freq in tf.items():
            self._postings[term][doc.id] = freq
        self._rebuild_stats()

    def _rebuild_stats(self) -> None:
        n = len(self.documents)
        if n == 0:
            self._idf = {}
            self._vectors = {}
            self._norms = {}
            return
        avgdl = sum(self._lengths.values()) / n
        self._idf = {
            term: math.log(1 + (n - len(postings) + 0.5) / (len(postings) + 0.5))
            for term, postings in self._postings.items()
        }
        self._vectors = {}
        self._norms = {}
        for doc_id, tf in self._tfs.items():
            vec = {term: (1 + math.log(freq)) * self._idf[term]
                   for term, freq in tf.items() if term in self._idf}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self._vectors[doc_id] = vec
            self._norms[doc_id] = norm

    def _bm25(self, query_terms: list[str], doc_id: str) -> float:
        n = len(self.documents)
        if n == 0:
            return 0.0
        avgdl = sum(self._lengths.values()) / n
        dl = self._lengths[doc_id]
        tf = self._tfs[doc_id]
        score = 0.0
        for term in query_terms:
            freq = tf.get(term, 0)
            if freq == 0:
                continue
            idf = self._idf.get(term, 0.0)
            denom = freq + self.k1 * (1 - self.b + self.b * dl / avgdl)
            score += idf * (freq * (self.k1 + 1)) / denom
        return score

    def _cosine(self, query_vec: dict[str, float], qnorm: float, doc_id: str) -> float:
        vec = self._vectors[doc_id]
        if len(query_vec) > len(vec):
            query_vec, vec = vec, query_vec
        dot = sum(value * vec.get(term, 0.0) for term, value in query_vec.items())
        return dot / (qnorm * self._norms[doc_id])

    def _snippet(self, doc: Document, query_terms: list[str], width: int = 110) -> str:
        body = doc.body
        lower = body.lower()
        pos = min((lower.find(t) for t in query_terms if lower.find(t) >= 0), default=0)
        start = max(0, pos - 24)
        chunk = body[start:start + width].replace("\n", " ")
        return ("…" if start > 0 else "") + chunk + ("…" if start + width < len(body) else "")

    def search(self, query: str, limit: int = 10) -> list[SearchHit]:
        terms = tokenize(query)
        if not terms or not self.documents:
            return []
        qtf = Counter(terms)
        qvec = {t: (1 + math.log(f)) * self._idf.get(t, 0.0) for t, f in qtf.items()}
        qnorm = math.sqrt(sum(v * v for v in qvec.values())) or 1.0
        candidates = set()
        for term in terms:
            candidates.update(self._postings.get(term, {}))
        hits: list[SearchHit] = []
        for doc_id in candidates:
            bm25 = self._bm25(terms, doc_id)
            sim = self._cosine(qvec, qnorm, doc_id)
            doc = self.documents[doc_id]
            hits.append(SearchHit(
                doc_id=doc_id, title=doc.title,
                score=0.7 * bm25 + 0.3 * sim * 12.0,
                bm25=bm25, similarity=sim,
                snippet=self._snippet(doc, terms),
            ))
        hits.sort(key=lambda h: (-h.score, h.doc_id))
        return hits[:limit]

    def similar(self, doc_id: str, limit: int = 5) -> list[SearchHit]:
        if doc_id not in self._vectors:
            return []
        qvec = self._vectors[doc_id]
        qnorm = self._norms[doc_id]
        hits = []
        for other in self.documents:
            if other == doc_id:
                continue
            sim = self._cosine(qvec, qnorm, other)
            if sim > 0:
                doc = self.documents[other]
                hits.append(SearchHit(other, doc.title, sim, 0.0, sim,
                                      self._snippet(doc, tokenize(doc.title))))
        hits.sort(key=lambda h: (-h.similarity, h.doc_id))
        return hits[:limit]

    def to_dict(self) -> dict:
        return {"k1": self.k1, "b": self.b, "documents": [d.to_dict() for d in self.documents.values()]}

    @classmethod
    def from_dict(cls, data: dict) -> SearchIndex:
        return cls(
            [Document.from_dict(d) for d in data.get("documents", [])],
            k1=float(data.get("k1", 1.5)), b=float(data.get("b", 0.75)),
        )

    def save(self, path: Path | str) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path | str) -> SearchIndex:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
