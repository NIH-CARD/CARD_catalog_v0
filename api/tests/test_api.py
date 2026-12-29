"""API and database tests on a small catalog built from filter_cases.json."""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

import build_db
from build_db import SOURCES, assign_resource_ids, build, read_latest, snake_case
from main import app
from tables import TABLES

REPO = Path(__file__).resolve().parents[2]
sys.path.append(str(REPO))
from staging.schemas import SCHEMA_REGISTRY  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / "filter_cases.json").read_text(encoding="utf-8"))
CASES = [
    pytest.param(name, spec["key"], case, id=f"{name}: {case['name']}")
    for name, spec in FIXTURE["tables"].items()
    for case in spec["cases"]
]
# API table: its pipeline schema. Resources and cellular models do not have one.
SCHEMAS = {
    "publications": "misc_publications",
    "datasets": "pub_datasets",
    "code_repos": "code",
    "supplementary": "supplementary",
    "grants": "pub_grants",
    "software": "pub_software",
    "models": "pub_models",
}


def write_tables(directory: Path) -> Path:
    """Write the fixture as pipeline files, with every column the real files have."""
    (directory / "final").mkdir()
    for kind, groups in FIXTURE["synonyms"].items():
        (directory / f"{kind}_synonyms.json").write_text(json.dumps(groups), encoding="utf-8")
    for name, spec in FIXTURE["tables"].items():
        if name in SCHEMAS:
            columns = SCHEMA_REGISTRY[SCHEMAS[name]].COLUMNS
        else:
            real = max((REPO / "tables").glob(SOURCES[name]), key=build_db.file_date)
            with real.open(encoding="utf-8", newline="") as fh:
                columns = next(csv.reader(fh, delimiter="\t"))
        path = directory / SOURCES[name].replace("*", "20260901_000000").removesuffix(".tsv")
        with path.with_name(path.name + ".tsv").open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, columns, delimiter="\t", restval="")
            writer.writeheader()
            writer.writerows(spec["rows"])
    return directory


@pytest.fixture(scope="module")
def db_path(tmp_path_factory):
    tables_dir = write_tables(tmp_path_factory.mktemp("tables"))
    assign_resource_ids(tables_dir)
    return build(tables_dir, tables_dir / "catalog.duckdb")


@pytest.fixture(scope="module")
def client(db_path):
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CATALOG_DB", str(db_path))
        with TestClient(app) as c:
            yield c


# ------------------------------------------------------------------- database


@pytest.mark.parametrize(("table", "target"), SCHEMAS.items())
def test_every_pipeline_schema_column_is_served(client, table, target):
    row = client.get(f"/api/v1/{table}").json()["data"][0]
    assert {snake_case(c) for c in SCHEMA_REGISTRY[target].COLUMNS} <= set(row)


def test_new_resource_needs_an_id_before_the_build(tmp_path):
    tables_dir = write_tables(tmp_path)
    with pytest.raises(ValueError, match="permanent id"):
        build(tables_dir, tmp_path / "c.duckdb")
    assert not (tmp_path / "c.duckdb").exists()


def test_ids_are_kept_when_resources_are_added(tmp_path):
    tables_dir = write_tables(tmp_path)
    (tables_dir / "resource_ids.tsv").write_text("resource_id\tresource_name\nCARD-R0007\tGamma Bank\n")
    assign_resource_ids(tables_dir)
    ids = build_db.read_resource_ids(tables_dir / "resource_ids.tsv")
    assert ids["Gamma Bank"] == "CARD-R0007"
    assert sorted(ids.values()) == ["CARD-R0007", "CARD-R0008", "CARD-R0009", "CARD-R0010"]


def test_bad_data_leaves_the_old_database_alone(tmp_path):
    tables_dir = write_tables(tmp_path)
    assign_resource_ids(tables_dir)
    db = build(tables_dir, tmp_path / "c.duckdb")
    before = db.read_bytes()
    source = next((tables_dir / "final").glob("cellular_models_*"))
    lines = source.read_text().splitlines(keepends=True)
    source.write_text("".join([*lines, lines[-1]]))  # duplicate product code
    with pytest.raises(duckdb.ConstraintException):
        build(tables_dir, db)
    assert db.read_bytes() == before


def test_newest_file_goes_by_filename_date(tmp_path):
    (tmp_path / "x-Jun_8_2026.tab").write_text("A B\nnew\n")
    (tmp_path / "x-Dec_1_2025.tab").write_text("A B\nold\n")  # modified last
    assert read_latest(tmp_path, "x-*") == [{"a_b": "new"}]


# ------------------------------------------------------------------------ API


@pytest.mark.parametrize(("table", "key", "case"), CASES)
def test_filters_match_the_app(client, table, key, case):
    body = client.get(f"/api/v1/{table}", params={**case["filters"], "q": case["q"]}).json()
    assert [r[snake_case(key)] for r in body["data"]] == case["expect"]
    assert body["total"] == len(case["expect"])


def test_every_filter_has_a_shared_case():
    # pmc is a URL parameter in the app rather than a facet; it is tested below
    for name, table in TABLES.items():
        used = {p for case in FIXTURE["tables"][name]["cases"] for p in case["filters"]}
        assert used | {"pmc"} >= {f.param for f in table.filters}, name


@pytest.mark.parametrize("table", ["datasets", "supplementary", "grants", "software", "models"])
def test_pmc_is_an_exact_match(client, table):
    assert client.get(f"/api/v1/{table}", params={"pmc": "PMC1"}).json()["total"] == 1  # not PMC12


def test_synonym_is_accepted_as_input(client):
    body = client.get("/api/v1/resources", params={"disease": "dlb"}).json()
    assert [r["abbreviation"] for r in body["data"]] == ["ALPHA", "GAMMA"]


def test_resource_by_id(client):
    row = client.get("/api/v1/resources/CARD-R0001").json()
    assert row["resource_name"] == "Alpha Study"
    assert row["resource_type"] == ["Data Repository", "Biorepository"]
    assert (row["diseases"], row["diseases_included"]) == (
        ["Lewy Body Dementia", "Normal Controls"],
        ["DLB", "Normal Controls"],
    )
    assert not {"row_id", "reviewer", "remove", "new_corpus"} & set(row)
    assert client.get("/api/v1/resources/CARD-R9999").status_code == 404


def test_linked_resources_are_parallel_lists(client):
    row = client.get("/api/v1/publications", params={"q": "^Paper One"}).json()["data"][0]
    assert row["resource_ids"] == ["CARD-R0001", "CARD-R0002"]
    assert row["resource_name"] == ["Alpha Study", "Beta Cohort"]
    assert row["publication_year"] == 2025


@pytest.mark.parametrize(("fmt", "delimiter"), [("csv", ","), ("tsv", "\t")])
def test_delimited_formats(client, fmt, delimiter):
    res = client.get("/api/v1/resources", params={"format": fmt, "limit": 1, "offset": 2})
    (row,) = csv.DictReader(io.StringIO(res.text), delimiter=delimiter)
    assert (row["resource_name"], row["is_part_of"], row["fair_level"]) == ("Gamma Bank", "ALPHA; BETA", "")
    assert res.headers["X-Total-Count"] == "4"
    assert "license" in res.headers["Link"]


def test_paging_covers_every_row_once(client):
    pages = [client.get("/api/v1/resources", params={"limit": 3, "offset": o}).json() for o in (0, 3)]
    assert [p["total"] for p in pages] == [4, 4]
    assert len({r["resource_id"] for p in pages for r in p["data"]}) == 4


def test_facets_merge_synonyms_and_count_rows_once(client):
    body = client.get("/api/v1/resources/facets", params={"field": "disease"}).json()
    counts = {v["value"]: v["count"] for v in body["values"]}
    assert counts["Lewy Body Dementia"] == 2
    assert counts["Alzheimer's Disease"] == 1


@pytest.mark.parametrize(
    "path",
    [
        "resources?diseases=AD",  # misspelled filter must not return everything
        "publications?disease=AD",
        "resources?limit=1001",
        "resources?offset=-1",
        "resources?format=xml",
        "resources?q=(",
        "resources/facets?field=nope",
    ],
)
def test_bad_requests_get_422(client, path):
    assert client.get(f"/api/v1/{path}").status_code == 422


def test_unknown_table_is_404_and_writes_are_405(client):
    assert client.get("/api/v1/nope").status_code == 404
    assert client.post("/api/v1/resources").status_code == 405


def test_sql_in_values_is_treated_as_text(client):
    evil = "x'); DROP TABLE resources; --"
    assert client.get("/api/v1/resources", params={"disease": evil}).json()["total"] == 0
    assert client.get("/api/v1/resources").json()["total"] == 4
