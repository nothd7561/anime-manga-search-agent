# AniScope

AniScope is a search system for anime, Japanese manga and Korean manhwa. It answers natural-language requests such as "an overpowered main character who hides his strength". It works over about 7,000 titles pulled from the [AniList GraphQL API](https://docs.anilist.co/): 2,000 anime, 3,000 Japanese manga and 2,000 Korean manhwa. The titles are stored in a SQLite database. AniScope searches them three ways: BM25 keyword search, semantic search with sentence embeddings, and a hybrid of the two that combines their rankings. Judged dev and held-out query sets measure how well each method performs. A Claude-based agent uses the hybrid search as a tool to answer recommendation requests, and is instructed to recommend only titles the search returned.

**Held-out result (LLM-assigned labels):** NDCG@5 0.669 for hybrid vs 0.498 for BM25 (paired bootstrap 95% interval for the difference: +0.015 to +0.336) and 0.641 for semantic (not distinguishable from hybrid).

**Status:** the data pipeline, retrieval, evaluation (dev and held-out) and the Claude-based agent (`src/aniscope/agent/`) are done; the agent's prompt and tools are frozen. A Streamlit app (`src/aniscope/app/`) runs locally; it is not hosted.

## Contents

- [In plain English](#in-plain-english)
- [Pipeline](#pipeline)
- [Retrieval](#retrieval)
- [Evaluation](#evaluation)
- [Results](#results)
  - [Dev set](#dev-set)
  - [Held-out set](#held-out-set)
- [Agent](#agent)
- [Limitations](#limitations)
- [Setup and usage](#setup-and-usage)
- [Run the app](#run-the-app)
- [Project structure](#project-structure)
- [Data attribution](#data-attribution)

## In plain English

You describe the kind of anime, manga or Korean manhwa you want in everyday words, such as "an overpowered main character who hides his strength", and AniScope finds matching titles from about 7,000 in a database. It searches three ways:

- **Keyword matching** looks for the same words you used.
- **Meaning-based matching** looks for similar ideas, even when the words are different.
- **The hybrid** combines the rankings from both.

To test it, I wrote search requests, had the top results for each judged relevant or not, and scored how many good titles each method put in its top 5. The hybrid scored highest on average on both the development and held-out query sets. On the held-out set it beat keyword search, but with only 11 scored queries the size of the margin is uncertain, and it was about the same as meaning-based search. The held-out judgments were all made by an AI, and so were more than half of the development judgments.

On top of the search, an AI assistant answers recommendation questions using only titles the search returned. In a 21-question test, all 46 links it gave came from the search results. That check cannot catch wrong statements in the written text, only invented links.

<details><summary>Terms in plain language</summary>

- **BM25:** keyword search that ranks titles by how well the words in your request match the words in each title's text.
- **Semantic search:** search that turns each title's text and your request into lists of numbers that capture meaning, then ranks titles by how close those lists are.
- **Hybrid / reciprocal rank fusion:** a way to combine the two rankings, where a title earns points for being near the top of each list and the points are added together.
- **NDCG@5:** a score for the top 5 results that counts each relevant title, gives more credit the higher it appears, and compares the result with the best possible order.
- **Held-out set:** test requests set aside at the start and not used to tune anything, so they give a cleaner check than the requests used for tuning.
- **Paired bootstrap:** re-scoring the comparison 10,000 times on random re-draws of the same test requests, to see how much the result depends on which requests happened to be chosen.
- **Grounding check:** a test that every AniList link in the assistant's answer came from that conversation's search results.

</details>

[Back to contents](#contents)

## Pipeline

| Step | Script | What it does |
|---|---|---|
| Extract | `src/aniscope/retrieval/pull_anilist.py` | Requests pages of 50 titles each, sorted by popularity, and saves each page as a raw JSON file under `data/raw/<source>/`. It fetches 40 pages of anime, 60 pages of manga (`countryOfOrigin = JP`) and 40 pages of manhwa (`countryOfOrigin = KR`). Pages already on disk are skipped, so you can resume an interrupted pull by running it again. It pauses 4 seconds between requests and, after an HTTP 429 (rate limited) response, waits 60 seconds and retries once. |
| Transform | `src/aniscope/ingest/transform.py` | Removes HTML tags from descriptions, converts HTML character codes (such as `&amp;`) back to text and collapses extra whitespace. It sets `type` from the source folder (`anime` becomes `ANIME`; manga and manhwa are both `MANGA`). It sets `length_known`: for anime, the episode count is present; for manga, the chapter count is present and the status is `FINISHED` or `CANCELLED`. It also converts `isAdult` to 0/1 and splits genres and tags (with their ranks) into separate rows. |
| Load | `src/aniscope/ingest/load.py` | Rebuilds `data/processed/aniscope.db` from `schema.sql`, runs the transform step and inserts all rows in a single transaction, so a failed load leaves no partial data. There are three tables: `media`, `genres` and `tags`. `genres` and `tags` have foreign keys to `media(id)`, which are enforced with `PRAGMA foreign_keys = ON`. CHECK constraints restrict `type`, `status`, `is_adult` and `length_known` to their allowed values. |
| Validate | `src/aniscope/ingest/validate.py` | Runs 8 checks: the counts per source, no releasing manga marked as length-known, no scores outside 0–100, no empty-string descriptions, at most 7 titles without genres, and `PRAGMA foreign_key_check`. It exits with code 1 if any check fails. |

The loaded database contains **7,000 titles, 22,508 genre rows and 98,336 tag rows**. All 8 validation checks pass. One title has no genres, which is within the tolerance of 7.

`src/aniscope/ingest/inspect_raw.py` is an optional, read-only data-quality report on the raw JSON. It reports null rates, duplicate IDs, IDs shared across sources, format counts, and how many missing lengths are explained by `status`.

[Back to contents](#contents)

## Retrieval

Each title is represented as one text document. `src/aniscope/retrieval/documents.py` builds it from the romaji title, the English title, the genres, the 15 highest-ranked tags and the cleaned description.

- **BM25 keyword search** (`keyword_search.py`): lowercases the text, splits it into words (letters and digits only) and scores it with `rank_bm25.BM25Okapi`.
- **Semantic search** (`semantic_search.py`): encodes each document as a 384-number vector with `all-MiniLM-L6-v2` from sentence-transformers. The vectors are normalized and searched with a FAISS `IndexFlatIP` index; inner product on normalized vectors is cosine similarity. Embeddings are cached in `data/processed/embeddings.npy` and `embedding_ids.json` after the first run.
- **Hybrid search** (`hybrid.py`):
  1. BM25 and semantic search each return their top `CANDIDATES = 200` results.
  2. If the query has filters, a SQL query on `media` gets the IDs that match them, and both lists are narrowed to those IDs. The supported filters are `country`, `type`, `format`, `status`, `is_adult` and `max_chapters`. `max_chapters` keeps only titles with `chapters < N` and `length_known = 1`. The agent always adds `is_adult = 0`, so it excludes adult titles by default (545 of 7,000: 7 anime, 118 manga, 420 manhwa). The evaluation scripts call `hybrid_search` directly, without that filter.
  3. The two lists are combined with reciprocal rank fusion, which uses each title's rank and ignores the raw scores. Each title scores `1 / (RRF_K + rank)` in each list, and the two are added together. The value used is **`RRF_K = 20`**.
  4. Results with the same title text (case-insensitive) are merged, and the top k are returned.

[Back to contents](#contents)

## Evaluation

There are two query sets:

- **Dev set: 13 queries,** defined in `src/aniscope/evaluation/build_pool.py`. Two are title lookups, nine are descriptive requests, and two use filters (Korean manga only; one also has a chapter limit). These were used to choose `RRF_K`.
- **Held-out set: 12 queries,** defined in `src/aniscope/evaluation/build_pool_heldout.py`. They were cut from the original list of 25 before any tuning, and were not pooled, labeled or used to choose `RRF_K` until the final evaluation. Ten have no filters; two use filters (finished anime; Japanese manga under 30 chapters).

Relevance labels come from pooled judging. The dev set is described here; the held-out set is described below. For each query, the top 10 results from BM25, semantic and hybrid search are merged with duplicates removed, which gives **280 query–title rows** to judge. The labels are in `src/aniscope/evaluation/eval_labels_full.csv` (132 relevant, 148 not relevant). The `labeled_by` column records who made each label:

- **128 labels were made by hand** (`labeled_by = lucas`).
- **152 labels were made by Claude** (`labeled_by = claude`), using title descriptions taken from the database (`take_desc.py` exports up to 400 characters of each description). These were made by a Claude model in chat sessions; the exact version was not recorded.

`src/aniscope/evaluation/scoring.py` calculates three metrics at k = 5 for each query and method:

- **Recall@5:** relevant titles in the top 5, divided by all relevant titles for that query.
- **Precision@5:** relevant titles in the top 5, divided by 5.
- **NDCG@5:** like precision, but a hit counts more the higher it is ranked; with yes/no labels, the score is divided by the best possible ordering.

A query with no relevant labels can't be scored, because recall and NDCG divide by the number of relevant titles. Such a query is reported as "0 relevant, all methods scored 0 by default" and left out of the averages; it is not dropped silently.

The held-out pool is built by the same code (`build_pool_heldout.py`, top 10 per method, same filters and duplicate merging) and has **227 query–title rows**, in `src/aniscope/evaluation/eval_labels_heldout.csv` (78 relevant, 149 not relevant). Rows were shuffled within each query and the sheet does not say which method found each title, so labeling was blind to method. **All 227 held-out labels were made by Claude Sonnet 5.5 in a chat session** (`labeled_by = claude`), each with a `confidence` of high, medium or low.

[Back to contents](#contents)

## Results

### Dev set

These are the averages over the 13 dev queries, from `src/aniscope/evaluation/results_k5.csv` (`RRF_K = 20`, k = 5):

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

### Held-out set

These are the averages over the held-out queries, from `src/aniscope/evaluation/results_heldout_k5.csv` (`RRF_K = 20`, unchanged; k = 5). The set was scored once, and nothing was changed after the results were seen.

| Method | Recall@5 | Precision@5 | NDCG@5 |
|---|---|---|---|
| BM25 | 0.341 | 0.436 | 0.498 |
| Semantic | 0.461 | 0.545 | 0.641 |
| Hybrid | **0.483** | **0.600** | **0.669** |

On 11 held-out queries (labeled by an LLM), hybrid retrieval scored NDCG@5 0.669, versus 0.641 for semantic and 0.498 for BM25. The lead over BM25 held on both dev and held-out sets. Hybrid also led semantic on both sets, but on held-out the lead is small (+0.028) and cannot be distinguished from zero with 11 queries. The ranking of BM25 and semantic reversed between sets, which is the case for fusing them.

- **Excluded query:** "a girl who disguises herself as a boy" had 0 relevant titles in its pool, so all methods scored 0 by default and it is left out of the averages. This means no method retrieved a relevant title, not that none exists in the database.
- **Per query:** hybrid beats BM25 on NDCG@5 for 7 of the 11 queries, loses on 3 and ties on 1.
- **Thin query:** "space opera with political intrigue" has only 2 relevant titles. Without it (10 queries), NDCG@5 is 0.486 for BM25, 0.617 for semantic and 0.648 for hybrid. The comparison with dev is in `results_heldout.md`.

Two further checks, from `src/aniscope/evaluation/heldout_checks.py` (details in `results_heldout_checks.md`):

- **Paired bootstrap:** the 11 held-out queries were resampled 10,000 times (seed 42) to get a 95% interval for the difference in NDCG@5:

  | Comparison | Observed | 95% interval |
  |---|---|---|
  | hybrid − BM25 | +0.171 | [+0.015, +0.336] |
  | hybrid − semantic | +0.028 | [−0.126, +0.191] |

  The BM25 interval excludes 0, with a lower bound close to it. The semantic interval includes 0.
- **Label sensitivity:** with the 16 low-confidence labels set aside (9 of them relevant), NDCG@5 is 0.474 for BM25, 0.583 for semantic and 0.642 for hybrid. All three drop, but their order stays the same. This check was run after the main result was seen, so it is reported next to the main result, not in place of it.

[Back to contents](#contents)

## Agent

`src/aniscope/agent/agent.py` runs a tool-use loop with `claude-haiku-5-5`, for up to 5 turns (`MAX_TURNS = 5`). The agent calls one tool, `search_titles` (`tools.py`): a query plus optional `type`, `country` and `max_chapters`. The tool wraps `hybrid_search`. The system prompt requires the agent to recommend only titles the search returned, and to describe them using only what each title's description or genre list says.

**Filter rules in the prompt:**
- "anime" means `type: ANIME`; "manga" means `type: MANGA`; "manhwa" means `country: KR` and `type: MANGA`.
- Manhua is not in the database, and the agent says so instead of searching.
- The agent only covers anime, manga and manhwa.

**Grounding check** (`grounding.py`): every AniList link in an answer must appear in that conversation's search results. On the final 21-question run, 46 of 46 links were grounded. This only rules out invented links; it can't check facts stated in the text.

**Manual review:** answers were read next to the raw search results.
- **First run (8 answers read):** adult titles appeared in 6 of 8 result sets, and a medium word in the question became the right filter in 4 of 9 queries.
- **After the changes** (an adult filter in code and an explicit medium mapping in the prompt), the same 20 questions gave the right medium filter in 9 of 9 queries and 0 adult titles in the results read.
- **A prompt rule to mark inferences** ("be careful, mark inferences") showed no measurable effect: 3 embellishments before and after, on the same 4 questions.

**Known limitations:**
- **A length limit acts as a hidden manga-only filter,** because anime have no chapter count. "Something like Attack on Titan but shorter" returned only manga.
- **Mood queries match surface words.** "Something sad" matches words like "cry" in titles.
- **The agent doesn't always keep a length limit.** On one question with a 10-chapter limit, it kept the limit in two of three runs. In the third, it dropped the limit and said so.
- **Most questions were run once,** so single-answer differences between runs are noise.

**Run it** (needs `ANTHROPIC_API_KEY` in `.env`; costs a few cents per run):

```bash
python src/aniscope/agent/agent.py
python src/aniscope/agent/grounding.py
```

[Back to contents](#contents)

## Limitations

- The query sets are small: 13 dev and 11 scored held-out queries. The bootstrap shows the size of the uncertainty, but it can't replace more queries.
- `RRF_K = 20` was chosen by comparing 60, 10 and 20 on the 13 dev queries, so the dev hybrid numbers are likely optimistic. The held-out set is the cleaner check: hybrid's NDCG@5 there is 0.669, versus 0.751 on dev.
- All held-out labels and more than half of the dev labels were made by an LLM (Claude), not a person.
- Labelers judged from a truncated description: up to 400 characters for the dev set and 300 for the held-out set.
- The judging pool only contains titles that at least one method returned in its top 10. Relevant titles that no method found are never labeled, so recall is measured against the pool, not the full catalog.
- Three queries have only 1 or 2 relevant titles: "romance fantasy with a villainess" (1) and "a genius student who manipulates others from the shadows" (2) in the dev set, and "space opera with political intrigue" (2) in the held-out set. Their scores move in large steps and can swing the averages.
- Filters are applied to each method's top 200 candidates, not to the whole database. A restrictive filter can leave fewer than k results.

[Back to contents](#contents)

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
python src/aniscope/evaluation/scoring.py       # dev set: Recall/Precision/NDCG@5 tables; writes results_k5.csv
python src/aniscope/evaluation/scoring.py --set heldout   # held-out set; writes results_heldout_k5.csv and results_heldout.md
python src/aniscope/evaluation/heldout_checks.py          # bootstrap + label sensitivity; writes results_heldout_checks.md
```

The first run of anything that loads the retrieval resources (such as `scoring.py`) does two one-time things:
- It downloads the `all-MiniLM-L6-v2` model from Hugging Face.
- It builds the embedding cache in `data/processed/`.

Optional scripts:

- `python src/aniscope/ingest/inspect_raw.py`: data-quality report on the raw JSON.
- `python src/aniscope/retrieval/hybrid.py`: prints BM25, semantic and hybrid top 5 for a few sample queries.
- `python src/aniscope/evaluation/build_pool.py`: writes the dev judging pool to `data/processed/eval_pool.csv`.
- `python src/aniscope/evaluation/build_pool_heldout.py`: writes the blind held-out labeling sheet to `data/processed/eval_to_label_heldout.csv`. It won't overwrite an existing sheet.
- `python src/aniscope/evaluation/check_ranks.py`: prints the BM25 and semantic ranks for the failure case above.
- `pytest tests/test_environment.py -v -s`: environment smoke test (imports, `.env` key present, AniList reachable).

The pipeline, retrieval and evaluation scripts don't need an API key. The agent (`src/aniscope/agent/agent.py`) calls the Anthropic API and needs `ANTHROPIC_API_KEY`: copy `.env.example` to `.env` and fill in your own key; `.env` is ignored by git.

[Back to contents](#contents)

## Run the app

The app runs locally only. It needs the database and embedding cache from the pipeline above.

```bash
pip install -e .[app]
streamlit run src/aniscope/app/app.py
```

The Search tab shows BM25, semantic and hybrid top 5 side by side for a query, with optional type, country and max-chapter filters. Adult titles are always excluded. If `ANTHROPIC_API_KEY` is set, an Agent tab also appears. It runs the agent unchanged and shows its answer, the searches it ran and the grounding check, with at most 5 agent calls per browser session.

[Back to contents](#contents)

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
│   ├── agent/                 # Claude agent: search tool, agent loop, grounding check, record viewer
│   └── app/                   # local Streamlit app: method comparison and agent tab
└── tests/                     # environment smoke test
```

[Back to contents](#contents)

## Data attribution

All titles, descriptions, genres, tags and other metadata come from the [AniList](https://anilist.co/) GraphQL API. The raw JSON pages, the SQLite database and the embedding files are not included in this repository (`data/`, `*.db` and `*.npy` are in `.gitignore`). Run the pipeline above to recreate them. AniScope is an unofficial, non-commercial educational project and is not affiliated with or endorsed by AniList. The only AniList data in the current version of this repository is titles and AniList IDs in the label files. See [AniList's terms of use](https://anilist.gitbook.io/anilist-apiv2-docs/docs/guide/terms-of-use).

[Back to contents](#contents)
