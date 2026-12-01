"""Part 6 — GraphRAG: answer by walking the knowledge graph, not by ranking chunks.

    seeds     entities/symbols named in the question  +  pages BM25 likes best
    expand    breadth-first walk up to `hops`, skipping structural edges and hub nodes
    textualize  typed facts  "head -[REL]-> tail  (source; evidence)"  + best chunk per reached page

Global/community summaries (Edge et al., 2024) are a stretch goal; this is the *local* variant.

    python -m kb.graph_rag "Can I use the 3D view together with map mode?"
    python -m kb.graph_rag --related "map mode"
"""
from __future__ import annotations

import argparse
import re
from collections import deque
from functools import lru_cache

from . import llm
from .flat_rag import generate
from .graph_build import canon, load
from .retriever import get_retriever, tokenize

SKIP_RELATIONS = {"IN_SECTION", "NEXT", "MEMBER_OF"}   # structural: they connect everything to everything
HUB_DEGREE = 40                                        # do not expand *through* nodes busier than this
MAX_FACTS = 40
MAX_PAGES = 6


@lru_cache(maxsize=1)
def graph():
    return load()


def _label(g, n: str) -> str:
    return g.nodes[n].get("label", n)


# --------------------------------------------------------------------------- seeds
def _label_in_question(label: str, question: str) -> bool:
    lab = canon(label)
    q = canon(question)
    if not lab:
        return False
    parts = lab.split()
    if len(parts) == 1:
        if len(lab) < 4:
            return False
        return re.search(rf"(?<![a-z0-9.]){re.escape(lab)}(?![a-z0-9.])", q) is not None
    return lab in q


def seeds(question: str, g=None, k_pages: int = 3) -> list[str]:
    """Return seed node ids for the question, most specific first, no duplicates:
      1. every Symbol / Entity node whose canonical label occurs in the question
         (match whole words; for single-word labels require length >= 4 to avoid noise),
      2. the pages of the top-`k_pages` BM25 chunks for the question ("page:<slug>").
    """
    g = g or graph()
    skip_types = {"Page", "Section", "Object"}
    candidates: list[tuple[int, str]] = []
    for n, d in g.nodes(data=True):
        if d.get("type") in skip_types:
            continue
        label = d.get("label") or ""
        if _label_in_question(label, question):
            candidates.append((-len(canon(label)), n))
    candidates.sort()
    out: list[str] = []
    seen: set[str] = set()
    for _, n in candidates:
        if n not in seen:
            seen.add(n)
            out.append(n)
    for c in get_retriever().search(question, k_pages):
        pid = f"page:{c['slug']}"
        if pid in g and pid not in seen:
            seen.add(pid)
            out.append(pid)
    return out


# --------------------------------------------------------------------------- expand
def expand(g, start: list[str], hops: int = 2) -> tuple[set[str], list[tuple]]:
    """Breadth-first walk from the seeds over edges in BOTH directions (g.out_edges and
    g.in_edges), up to `hops` steps. Ignore edges whose relation is in SKIP_RELATIONS.
    A node with total degree > HUB_DEGREE may be reached but is not expanded further
    (seeds are always expanded). Returns (visited nodes, list of traversed edges as
    (u, v, data) tuples, each edge once)."""
    seed_set = {n for n in start if n in g}
    visited: set[str] = set(seed_set)
    edges_out: list[tuple] = []
    seen_edge: set[tuple] = set()
    q: deque[tuple[str, int]] = deque((n, 0) for n in seed_set)

    while q:
        node, depth = q.popleft()
        if depth >= hops:
            continue
        if node not in seed_set and g.degree(node) > HUB_DEGREE:
            continue
        incident = list(g.out_edges(node, data=True)) + list(g.in_edges(node, data=True))
        for u, v, d in incident:
            rel = d.get("relation")
            if rel in SKIP_RELATIONS:
                continue
            key = (u, v, rel, d.get("layer"), d.get("source"), d.get("evidence", ""))
            if key in seen_edge:
                continue
            seen_edge.add(key)
            edges_out.append((u, v, d))
            nbr = v if u == node else u
            if nbr not in visited:
                visited.add(nbr)
                q.append((nbr, depth + 1))
    return visited, edges_out


# --------------------------------------------------------------------------- textualize
def _edge_score(d: dict, question_tokens: set[str], g, u, v) -> float:
    """Prefer semantic (llm) edges and edges whose endpoints share words with the question."""
    words = set(tokenize(_label(g, u) + " " + _label(g, v)))
    return {"llm": 3.0, "derived": 1.0}.get(d.get("layer"), 0.5) + len(words & question_tokens)


def textualize(g, question: str, nodes: set[str], edges: list[tuple]) -> tuple[str, list[str]]:
    """Turn the subgraph into LLM context. Returns (context text, page slugs used).

    * Facts: keep llm-layer and RELATED/LINKS_TO/MENTIONS edges, rank them with _edge_score,
      keep the top MAX_FACTS, one line each:
          Chart.layout -[REQUIRES]-> chart.load   [graph-nexus-api-chart-layout] "evidence..."
      (llm edges carry an evidence quote; other edges just the source slug).
    * Passages: for the reached pages (page:<slug> nodes), rank them by how many kept facts
      cite them, keep MAX_PAGES, and add the best BM25 chunk *from that page* for the question.
      Format passages as "[slug] text" so generate() can cite them.
    """
    from collections import Counter

    keep_rel = {"RELATED", "LINKS_TO", "MENTIONS"}
    qtoks = set(tokenize(question))
    candidates = [
        (u, v, d) for u, v, d in edges
        if d.get("layer") == "llm" or d.get("relation") in keep_rel
    ]
    candidates.sort(key=lambda t: -_edge_score(t[2], qtoks, g, t[0], t[1]))
    kept = candidates[:MAX_FACTS]

    cite: Counter[str] = Counter()
    fact_lines: list[str] = []
    for u, v, d in kept:
        src = str(d.get("source") or "")
        slug = src[5:] if src.startswith("page:") else src
        if slug and slug not in ("api", "derived", "similar"):
            cite[slug] += 1
        line = f"{_label(g, u)} -[{d.get('relation')}]-> {_label(g, v)}  [{src}]"
        ev = d.get("evidence")
        if ev:
            line += f' "{ev}"'
        fact_lines.append(line)

    reached = [n[5:] for n in nodes if n.startswith("page:")]
    reached.sort(key=lambda s: (-cite.get(s, 0), s))
    top_pages = reached[:MAX_PAGES]

    retr = get_retriever()
    # Prefer earlier BM25 hits for the question when picking a chunk per page
    ranked = retr.search(question, k=min(80, max(20, len(retr.chunks))))
    best_chunk: dict[str, dict] = {}
    for c in ranked:
        slug = c["slug"]
        if slug in top_pages and slug not in best_chunk:
            best_chunk[slug] = c
    # Fallback: first chunk on that page from the index
    if len(best_chunk) < len(top_pages):
        for c in retr.chunks:
            slug = c["slug"]
            if slug in top_pages and slug not in best_chunk:
                best_chunk[slug] = c

    passages = [f"[{s}] {best_chunk[s]['text']}" for s in top_pages if s in best_chunk]
    parts = []
    if fact_lines:
        parts.append("Facts:\n" + "\n".join(fact_lines))
    if passages:
        parts.append("Passages:\n" + "\n\n".join(passages))
    return "\n\n".join(parts), top_pages


# --------------------------------------------------------------------------- answer
def answer(question: str, hops: int = 2, hybrid: bool = False) -> dict:
    """GraphRAG answer. hybrid=True also appends the flat-RAG top-4 chunks (graph + text)."""
    g = graph()
    start = seeds(question, g)
    nodes, edges = expand(g, start, hops)
    context, pages = textualize(g, question, nodes, edges)
    if hybrid:
        extra = [c for c in get_retriever().search(question, 4) if c["slug"] not in pages]
        context += "\n\n" + "\n\n".join(f"[{c['slug']}] {c['text']}" for c in extra)
        pages += list(dict.fromkeys(c["slug"] for c in extra))
    return {"answer": generate(question, context), "pages": pages, "seeds": start[:10],
            "subgraph": {"nodes": len(nodes), "edges": len(edges)},
            "context_tokens": llm.approx_tokens(context)}


def related(entity: str, g=None) -> list[str]:
    """Every semantic (llm-layer) edge touching an entity, for exploration in class."""
    g = g or graph()
    key = canon(entity)
    nodes = [n for n, d in g.nodes(data=True) if canon(d.get("label", "")) == key]
    out = []
    for n in nodes:
        for u, v, d in list(g.out_edges(n, data=True)) + list(g.in_edges(n, data=True)):
            if d.get("layer") == "llm":
                out.append(f"{_label(g, u)} -[{d['relation']}]-> {_label(g, v)}  [{d['source']}]")
    return sorted(set(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--related")
    ap.add_argument("--hybrid", action="store_true")
    args = ap.parse_args()
    if args.related:
        print("\n".join(related(args.related)) or "(no semantic edges: did you build with the LLM layer?)")
    else:
        q = " ".join(args.question) or "Can I use the 3D view together with map mode?"
        out = answer(q, hybrid=args.hybrid)
        print(out["answer"], "\n\npages:", ", ".join(out["pages"]))
        print("seeds:", out["seeds"], "| subgraph:", out["subgraph"])
