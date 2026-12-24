# AI feature 7: Similar past issues

**Pass mark:** right match in top 3 for >=80% of queries.
**Latest score:** see [ai/SCORES.md](../../ai/SCORES.md)

## What it does
Finds similar past issues using a local embedding model and cosine similarity. It makes no Groq call and asks for no API key.
Entry point: `ai.services.find_similar_past_issues` (feature key `similar_past_issues`). When persisted it writes an `AIRun` with model equal to the embedder model name, an input hash, a prompt version (`similar_past_issues.v1`), empty raw output and latency; it does not create an `AISuggestion` because this is a read-only lookup.

## Input
`SimilarPastIssuesInput` (`ai/schemas.py`):

- `query`: required non-empty issue description
- `candidates`: list of `SimilarIssueCandidate` items, each with `issue_id`, required `title`, optional `description` and optional pre-computed `embedding` (list of floats)
- `top_k`: integer >=1, default 3

`ai.embeddings.rank_similar_issues` embeds any candidate with no `embedding` as `title + "\n\n" + description` (`issue_text`), computes cosine similarity between the query vector and each candidate vector, and sorts by score descending with `issue_id` ascending as a tie-breaker. Candidates with an embedding of the wrong length or a zero vector score 0. Matches are returned in `SimilarIssuesResult`: `matches` of `{issue_id, score}`, scores rounded to 6 decimals, limited to `top_k`.

## Output schema
`SimilarIssuesResult`:

- `matches`: list of `SimilarIssueMatch` with `issue_id` (int) and `score` (float); possibly empty if no candidates

## Embedding model and index
- Default model: `BAAI/bge-small-en-v1.5` via `fastembed` (`EMBEDDING_MODEL` can override it; `FASTEMBED_CACHE_PATH` can override the cache directory). The model loads lazily on first use so importing the app or running unrelated tests does not download anything.
- Vector size: 384, matching `issues.embedding vector(384)` in `docs/erd.dbml`.
- Query embedding uses `query_embed`; document/candidate embeddings use `passage_embed`.
- Planned database index: pgvector HNSW with `vector_cosine_ops` on `issues.embedding` (no training step, supports incremental inserts/updates). Backend owns the `issues` table and migration; this AI module currently ranks supplied candidates in Python and does not itself create the issue schema or index.
- Expected lifecycle: backend creates/updates the `issues.embedding` when an issue is created or its title/description changes, with an on-demand backfill for rows where the embedding is null; the similarity query embeds the query locally and compares against those vectors. Application code must not read `ai/eval/answer_keys/`.

## Test set and answer key
Test set: `ai/eval/test_sets/similar_past_issues.json`: 7 past issues (`issue_id` 101-107: duplicate payments, leaver access, unapproved vendors, segregation of duties, payment before approval, access review, split purchase orders) and 7 queries `sq-01`..`sq-07`, each with an `expected_issue_id`. Answer key: `ai/eval/answer_keys/similar_past_issues.json` maps each query id to the expected issue id.
Scoring in `ai/eval/scorer.py`: embeds all past issues once, calls the service for each query with `top_k=3`, and counts a hit when the expected issue id is among the returned matches. Pass requires at least 80% of queries (at least 6/7) to have the right match in the top 3. Tests use the deterministic `KeywordEmbedder` so no model download or network access is needed; the live scorer uses `FastEmbedEmbedder` unless injected.
