"""Bounded, source-attributed historical evidence, never an Enhanced Prompt."""
from __future__ import annotations

from rag.retriever import load_stock_records


def format_retrieved_evidence(results: list[dict], max_chars: int = 12000) -> str:
    """Preserve full records or explicitly omit them; never slice dates/source IDs.

    Duplicate IDs retain their first occurrence. A budget too small for even the
    explicit omission marker raises ValueError instead of hiding truncation.
    """
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars <= 0:
        raise ValueError('max_chars must be a positive integer.')
    if not isinstance(results, list) or any(not isinstance(r, dict) for r in results):
        raise TypeError('results must be a list of retrieved dictionaries.')
    if not results:
        return ''
    approved = {r['ticker']: r for r in load_stock_records()}
    unique = []
    seen = set()
    for row in results:
        original = approved.get(row.get('ticker'))
        required = ['record_id', 'content', 'source', 'source_sha256', 'source_file', 'as_of_date']
        if original is None or any(row.get(k) != original[k] for k in required):
            raise ValueError('Evidence must match the generated historical record and provenance.')
        if row['record_id'] not in seen:
            seen.add(row['record_id']); unique.append(original)
    blocks = [f"[{r['record_id']}]\nTicker: {r['ticker']} | cutoff: {r['as_of_date']}\n"
              f"Source: {r['source']} | file: {r['source_file']} | SHA-256: {r['source_sha256']}\n"
              + r['content'] for r in unique]
    if len('\n\n'.join(blocks)) <= max_chars:
        return '\n\n'.join(blocks)
    for count in range(len(blocks) - 1, -1, -1):
        marker = '[TRUNCATED: omitted complete records: ' + ', '.join(r['ticker'] for r in unique[count:]) + ']'
        candidate = '\n\n'.join(blocks[:count] + [marker])
        if len(candidate) <= max_chars:
            return candidate
    raise ValueError('max_chars is too small for the explicit omission marker.')
