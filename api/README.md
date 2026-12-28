# CARD Catalog API

Read-only HTTP access to the catalog tables the app shows, except SciLite annotations.
Not hosted yet; the examples assume a local server. Commands run from `api/`.

```bash
pip install -r requirements-dev.txt
python build_db.py                        # latest tables/ files → catalog.duckdb
uvicorn main:app --port 8000              # docs at http://localhost:8000/docs
python -m pytest
```

Rerun `build_db.py` and restart the server when the pipeline writes new tables. If the inventory
has a new resource, run `python build_db.py --assign-ids` once and commit `tables/resource_ids.tsv`.

## Design

| File | Role |
|---|---|
| `schema.sql` | All tables, keys, constraints and link tables, plus the `api.*` views |
| `build_db.py` | Loads the latest files; bad data fails the build and keeps the old database |
| `tables.py` | Search columns and URL filters of each table |
| `query.py` | The only code that runs SQL, always with bound parameters |
| `routes.py`, `main.py` | HTTP endpoints and app setup |

## Endpoints

| Endpoint | Filters |
|---|---|
| `GET /api/v1/resources` | `type`, `disease`, `modality`, `granular_modality`, `fair`, `part_of` |
| `GET /api/v1/resources/CARD-R0001` | One resource by its permanent id |
| `GET /api/v1/publications` | `resource`, `keyword`, `author`, `year`, `pmc` |
| `GET /api/v1/datasets` | `repository`, `citation_type`, `keyword`, `pmc` |
| `GET /api/v1/code_repos` | `resource`, `language`, `data_type`, `tooling`, `relevance` |
| `GET /api/v1/cellular_models` | `gene`, `condition`, `parental_line`, `genotype` |
| `GET /api/v1/supplementary` | `extension`, `content_type`, `section`, `pmc` |
| `GET /api/v1/grants` | `funder`, `grant_number`, `recipient`, `pmc` |
| `GET /api/v1/software` | `name`, `version`, `mention_type`, `pmc` |
| `GET /api/v1/models` (AI/ML models named in papers) | `name`, `version`, `mention_type`, `pmc` |
| `GET /api/v1/{table}/facets?field=disease` | Lists the values a filter accepts, with counts |

- Filters match **whole values**, as in the app. Repeat one to match any of several values; different filters must all match.
- `disease` and `granular_modality` accept any synonym in `tables/*_synonyms.json`.
- `q` is a case-insensitive regular expression over the same text columns the app searches. Lists are searched as one text joined with `; `, so patterns such as `^the` can differ slightly from the app; plain words do not.
- `limit` (default 100, max 1000) and `offset` page through results. The full count is `total` in JSON and the `X-Total-Count` header in every format.
- `format` is `json` (default), `csv` or `tsv`. Multi-value columns are lists in JSON and joined with `; ` in CSV and TSV. Blanks are `null` in JSON.
- `diseases` and `granular_modalities` have synonyms merged; `diseases_included` and `granular_data_modality` keep the inventory's wording.
- A misspelled parameter returns 422 instead of being ignored.

## Examples

```bash
curl 'http://localhost:8000/api/v1/resources?q=lewy&format=csv'
curl -G 'http://localhost:8000/api/v1/resources' \
  --data-urlencode "disease=Alzheimer's Disease" --data-urlencode 'modality=genetics'
```

```python
import requests

r = requests.get(
    "http://localhost:8000/api/v1/publications",
    params={"year": ["2025", "2026"], "q": "tau", "limit": 1000},
)
r.raise_for_status()
papers = r.json()["data"]
```

```r
resources <- read.csv(
  "http://localhost:8000/api/v1/resources?q=lewy&format=csv",
  check.names = FALSE
)
```

## Docker

From the repo root (the data is built into the image):

```bash
docker build -f api/Dockerfile -t card-catalog-api .
docker run --rm -p 8000:8000 card-catalog-api
```

## License

The data is CC BY-NC 4.0. Every response says so, in the JSON `license` field or the `Link` header.
