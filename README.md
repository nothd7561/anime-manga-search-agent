# AniScope

AniScope is a search system for anime, Japanese manga and Korean manhwa. It answers natural-language requests such as "an overpowered main character who hides his strength". It works over about 7,000 titles pulled from the [AniList GraphQL API](https://docs.anilist.co/): 2,000 anime, 3,000 Japanese manga and 2,000 Korean manhwa. The titles are stored in a SQLite database. AniScope searches them three ways: BM25 keyword search, semantic search with sentence embeddings, and a hybrid of the two that combines their rankings. A small set of judged queries measures how well each method performs. The plan is to add a Claude-based agent on top of this search.

**Status:** the data pipeline, retrieval and evaluation are done. The Claude-based agent (`src/aniscope/agent/`) and the Streamlit app (`src/aniscope/app/`) are in progress and not yet implemented.

## Pipeline

| Step | Script | What it does |
|---|---|---|
| Extract | `src/aniscope/retrieval/pull_anilist.py` | Requests pages of 50 titles each, sorted by popularity, and saves each page as a raw JSON file under `data/raw/<source>/`. It fetches 40 pages of anime, 60 pages of manga (`countryOfOrigin = JP`) and 40 pages of manhwa (`countryOfOrigin = KR`). Pages already on disk are skipped, so you can resume an interrupted pull by running it again. It pauses 4 seconds between requests and, after an HTTP 429 (rate limited) response, waits 60 seconds and retries once. |
| Transform | `src/aniscope/ingest/transform.py` | Removes HTML tags from descriptions, converts HTML character codes (such as `&amp;`) back to text and collapses extra whitespace. It sets `type` from the source folder (`anime` becomes `ANIME`; manga and manhwa are both `MANGA`). It sets `length_known`: for anime, the episode count is present; for manga, the chapter count is present and the status is `FINISHED` or `CANCELLED`. It also converts `isAdult` to 0/1 and splits genres and tags (with their ranks) into separate rows. |
| Load | `src/aniscope/ingest/load.py` | Rebuilds `data/processed/aniscope.db` from `schema.sql`, runs the transform step and inserts all rows in a single transaction, so a failed load leaves no partial data. There are three tables: `media`, `genres` and `tags`. `genres` and `tags` have foreign keys to `media(id)`, which are enforced with `PRAGMA foreign_keys = ON`. CHECK constraints restrict `type`, `status`, `is_adult` and `length_known` to their allowed values. |
| Validate | `src/aniscope/ingest/validate.py` | Runs 8 checks: the counts per source, no releasing manga marked as length-known, no scores outside 0–100, no empty-string descriptions, at most 7 titles without genres, and `PRAGMA foreign_key_check`. It exits with code 1 if any check fails. |

The loaded database contains **7,000 titles, 22,508 genre rows and 98,336 tag rows**. All 8 validation checks pass. One title has no genres, which is within the tolerance of 7.

`src/aniscope/ingest/inspect_raw.py` is an optional, read-only data-quality report on the raw JSON. It reports null rates, duplicate IDs, IDs shared across sources, format counts, and how many missing lengths are explained by `status`.

## Retrieval

Each title is represented as one text document. `src/aniscope/retrieval/documents.py` builds it from the romaji title, the English title, the genres, the 15 highest-ranked tags and the cleaned description.

- **BM25 keyword search** (`keyword_search.py`): lowercases the text, splits it into words (letters and digits only) and scores it with `rank_bm25.BM25Okapi`.
- **Semantic search** (`semantic_search.py`): encodes each document as a 384-number vector with `all-MiniLM-L6-v2` from sentence-transformers. The vectors are normalized and searched with a FAISS `IndexFlatIP` index; inner product on normalized vectors is cosine similarity. Embeddings are cached in `data/processed/embeddings.npy` and `embedding_ids.json` after the first run.
- **Hybrid search** (`hybrid.py`):
  1. BM25 and semantic search each return their top `CANDIDATES = 200` results.
  2. If the query has filters, a SQL query on `media` gets the IDs that match them, and both lists are narrowed to those IDs. The supported filters are `country`, `type`, `format`, `status` and `max_chapters`. `max_chapters` keeps only titles with `chapters < N` and `length_known = 1`.
  3. The two lists are combined with reciprocal rank fusion, which uses each title's rank and ignores the raw scores. Each title scores `1 / (RRF_K + rank)` in each list, and the two are added together. The value used is **`RRF_K = 20`**.
  4. Results with the same title text (case-insensitive) are merged, and the top k are returned.

## Evaluation

The evaluation uses **13 queries**, defined in `src/aniscope/evaluation/build_pool.py`. Two are title lookups, nine are descriptive requests, and two use filters (Korean manga only; one also has a chapter limit).

Relevance labels come from pooled judging. For each query, the top 10 results from BM25, semantic and hybrid search are merged with duplicates removed, which gives **280 query–title rows** to judge. The labels are in `src/aniscope/evaluation/eval_labels_full.csv` (132 relevant, 148 not relevant). The `labeled_by` column records who made each label:

- **128 labels were made by hand** (`labeled_by = lucas`).
- **152 labels were made by Claude** (`labeled_by = claude`), using title descriptions taken from the database (`take_desc.py` exports up to 400 characters of each description). Which Claude model was used: TODO: verify.

`src/aniscope/evaluation/scoring.py` calculates three metrics at k = 5 for each query and method:

- **Recall@5:** relevant titles in the top 5, divided by all relevant titles for that query.
- **Precision@5:** relevant titles in the top 5, divided by 5.
- **NDCG@5:** like precision, but a hit counts more the higher it is ranked; with yes/no labels, the score is divided by the best possible ordering.

Queries with no relevant labels are skipped.

## Results

These are the averages over the 13 queries, from `src/aniscope/evaluation/results_k5.csv` (`RRF_K = 20`, k = 5):

| Method | Recall@5 | Precision@5 | NDCG@5 |
|---|---|---|---|
| BM25 | 0.376 | 0.585 | 0.627 |
| Semantic | 0.264 | 0.585 | 0.590 |
| Hybrid | **0.431** | **0.692** | **0.751** |

Recall@5 is low for every method partly because many queries have more than 5 relevant titles. For example, "Attack on Titan" has 11, so its maximum possible Recall@5 is 5/11.

Hybrid has the highest average on all three metrics. Per query, it has the highest or tied-highest NDCG@5 on 7 of 13 queries. Its clearest wins are on queries where both methods find some relevant titles:

| Query | BM25 NDCG@5 | Semantic NDCG@5 | Hybrid NDCG@5 |
|---|---|---|---|
| "found family" | 0.34 | 0.38 | 0.65 |
| "revenge story" | 0.51 | 0.66 | 1.00 |

On the other 6 queries, it scores below the best single method. The largest gap is "a man starts over after being betrayed by his party":
- **BM25:** ranks all 7 relevant titles in its top 8 and scores 1.00 NDCG@5.
- **Semantic:** ranks 3 of them at 96, 111 and 192, and the other 4 fall outside its top 200.
- **Hybrid:** scores 0.35, below BM25. Reciprocal rank fusion gives the semantic list equal weight, so titles that semantic search ranks highly push down titles that only BM25 found.

`src/aniscope/evaluation/check_ranks.py` prints these ranks.

## Limitations

- 13 queries is a small evaluation set. Hybrid's lead over BM25 is suggestive, not statistically established; no significance test was run.
- `RRF_K = 20` was chosen by comparing 60, 10 and 20 on the same 13 queries that produce these results, so the hybrid numbers are likely somewhat optimistic.
- The judging pool only contains titles that at least one method returned in its top 10. Relevant titles that no method found are never labeled, so recall is measured against the pool, not the full catalog.
- Two queries have only 1 or 2 relevant titles: "romance fantasy with a villainess" (1) and "a genius student who manipulates others from the shadows" (2). Their scores move in large steps and can swing the averages.
- Filters are applied to each method's top 200 candidates, not to the whole database. A restrictive filter can leave fewer than k results.
- More than half of the labels (152 of 280) were made by Claude, not by a person.

## Setup and usage

The project was developed on Windows with Python 3.14. `pyproject.toml` requires Python 3.10 or newer. `requirements.txt` is a full `pip freeze` from that environment and has not been tested on other platforms.

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/bin/activate         # macOS / Linux

pip install -r requirements.txt
pip install -e .                    # makes the aniscope package importable
```

Run the pipeline in this order from the repository root:

```bash
python src/aniscope/retrieval/pull_anilist.py   # extract: 140 API requests with a 4-second pause between them
python src/aniscope/ingest/load.py              # transform + load: rebuilds data/processed/aniscope.db
python src/aniscope/ingest/validate.py          # 8 checks; exit code 1 if any fail
python src/aniscope/evaluation/scoring.py       # Recall/Precision/NDCG@5 tables; writes results_k5.csv
```

The first run of anything that loads the retrieval resources (such as `scoring.py`) does two one-time things:
- It downloads the `all-MiniLM-L6-v2` model from Hugging Face.
- It builds the embedding cache in `data/processed/`.

Optional scripts:

- `python src/aniscope/ingest/inspect_raw.py`: data-quality report on the raw JSON.
- `python src/aniscope/retrieval/hybrid.py`: prints BM25, semantic and hybrid top 5 for a few sample queries.
- `python src/aniscope/evaluation/build_pool.py`: writes the judging pool to `data/processed/eval_pool.csv`.
- `python src/aniscope/evaluation/check_ranks.py`: prints the BM25 and semantic ranks for the failure case above.
- `pytest tests/test_environment.py -v -s`: environment smoke test (imports, `.env` key present, AniList reachable).

An Anthropic API key is not needed for anything that exists today. `.env.example` (`ANTHROPIC_API_KEY=your_key_here`) is there for the planned agent. Copy it to `.env` and fill in your own key; `.env` is ignored by git.

## Project structure

```
.
├── pyproject.toml
├── requirements.txt
├── .env.example
├── data/                      # not in the repo (gitignored)
│   ├── raw/{anime,manga,manhwa}/
│   └── processed/             # aniscope.db, embeddings cache, eval_pool.csv
├── src/aniscope/
│   ├── ingest/                # transform, load, validate, schema.sql, inspect_raw
│   ├── retrieval/             # pull_anilist, documents, keyword_search, semantic_search, hybrid
│   ├── evaluation/            # build_pool, scoring, check_ranks, take_desc, labels and results CSVs
│   ├── agent/                 # planned (empty)
│   └── app/                   # planned (empty)
├── notebooks/                 # small exploration scripts
└── tests/                     # environment smoke test
```

## Data attribution

All titles, descriptions, genres, tags and other metadata come from the [AniList](https://anilist.co/) GraphQL API. The raw JSON pages, the SQLite database and the embedding files are not included in this repository (`data/`, `*.db` and `*.npy` are in `.gitignore`). Run the pipeline above to recreate them. Use of AniList data is subject to AniList's API terms of use: TODO: verify the current terms before redistributing any data.
