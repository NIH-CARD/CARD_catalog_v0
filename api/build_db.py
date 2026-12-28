"""Build catalog.duckdb from the latest tables/ outputs.

    python build_db.py               # from api/
    python build_db.py --assign-ids  # also give new resources a permanent id
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

import duckdb

logger = logging.getLogger(__name__)

API_DIR = Path(__file__).resolve().parent
TABLES_DIR = API_DIR.parent / "tables"
DB_PATH = API_DIR / "catalog.duckdb"
FAIR_LEVELS = ("Excellent", "Strong", "Good")

# table: source file, relative to tables/
SOURCES = {
    "resources": "resources-inventory-*",
    "publications": "final/misc_publications_*.tsv",
    "code_repos": "final/gits_to_reannotate_completed_*.tsv",
    "cellular_models": "final/cellular_models_*.tsv",
    "datasets": "final/pub_datasets_*.tsv",
    "supplementary": "final/pub_supplementary_*.tsv",
    "grants": "final/pub_grants_*.tsv",
    "software": "final/pub_software_*.tsv",
    "models": "final/pub_models_*.tsv",
}
# link table: (table, column holding resource names)
LINKS = {
    "publication_resources": ("publications", "resource_name"),
    "code_repo_resources": ("code_repos", "resource_name"),
    "cellular_model_resources": ("cellular_models", "linked_studies"),
}
COMMA_SEPARATED = {"resource_type", "coarse_data_modality", "dataset_keywords"}  # the rest use ";"

csv.field_size_limit(2**31 - 1)

Row = dict[str, str]


def snake_case(header: str) -> str:
    """Return a TSV header as a column name: "FAIR Score" → "fair_score"."""
    return re.sub(r"[^a-z0-9]+", "_", header.lower()).strip("_")


def split_list(value: str, delimiter: str = ";") -> list[str]:
    """Split a multi-value cell into distinct trimmed parts."""
    return list(dict.fromkeys(part for raw in value.split(delimiter) if (part := raw.strip())))


def first_match(pattern: str, value: str) -> str | None:
    """Return the first match of a pattern, or None."""
    m = re.search(pattern, value)
    return m[0] if m else None


def fair_level(notes: str) -> str | None:
    """Return the FAIR level a note starts with; None for an empty note."""
    lower = notes.strip().lower()
    if not lower:
        return None
    return next((level for level in FAIR_LEVELS if lower.startswith(level.lower())), "Not rated")


def file_date(path: Path) -> datetime:
    """Return the date in a filename such as x_20260903_142027.tsv or x-Jun_8_2026.tab."""
    if m := re.search(r"(\d{8})(?:_(\d{6}))?", path.name):
        return datetime.strptime(m[1] + (m[2] or "000000"), "%Y%m%d%H%M%S")
    if m := re.search(r"[A-Z][a-z]{2}_\d{1,2}_\d{4}", path.name):
        return datetime.strptime(m[0], "%b_%d_%Y")
    raise ValueError(f"No date in filename: {path.name}")


def read_latest(tables_dir: Path, pattern: str) -> list[Row]:
    """Read the newest matching file, by filename date, with snake_case headers."""
    files = list(tables_dir.glob(pattern))
    if not files:
        raise FileNotFoundError(f"No {pattern} in {tables_dir}")
    path = max(files, key=file_date)
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh, delimiter="\t")
        header = [snake_case(h) for h in next(reader)]
        rows = [dict(zip(header, cells + [""] * (len(header) - len(cells)))) for cells in reader if cells]
    logger.info(f"Loaded {len(rows)} rows from {path.name}")
    return rows


def read_resource_ids(path: Path) -> dict[str, str]:
    """Return {resource name: permanent id}."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as fh:
        return {r["resource_name"]: r["resource_id"] for r in csv.DictReader(fh, delimiter="\t")}


def assign_resource_ids(tables_dir: Path) -> None:
    """Append an id for each resource without one. To rename a resource, edit its name there."""
    path = tables_dir / "resource_ids.tsv"
    ids = read_resource_ids(path)
    last = max((int(i.removeprefix("CARD-R")) for i in ids.values()), default=0)
    names = [r["resource_name"].strip() for r in read_latest(tables_dir, SOURCES["resources"])]
    new = [n for n in dict.fromkeys(names) if n not in ids]
    ids |= {name: f"CARD-R{last + i:04d}" for i, name in enumerate(new, start=1)}
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter="\t", lineterminator="\n")
        writer.writerow(["resource_id", "resource_name"])
        writer.writerows((i, n) for n, i in ids.items())
    logger.info(f"Assigned {len(new)} new resource ids → {path.name}")


def read_synonyms(tables_dir: Path) -> dict[str, dict[str, str]]:
    """Return {kind: {lowercased form: canonical}}."""
    out = {}
    for kind in ("disease", "modality"):
        groups = json.loads((tables_dir / f"{kind}_synonyms.json").read_text(encoding="utf-8"))
        out[kind] = {
            form.lower(): g["canonical"] for g in groups for form in [*g["synonyms"], g["canonical"]]
        }
    return out


def add_derived(table: str, row: Row, ids: dict[str, str], synonyms: dict[str, dict[str, str]]) -> dict:
    """Return the values of the columns schema.sql marks as derived."""

    def canonical(kind: str, value: str) -> list[str]:
        return list(dict.fromkeys(synonyms[kind].get(v.lower(), v) for v in split_list(value)))

    if table == "resources":
        return {
            "resource_id": ids.get(row["resource_name"].strip()),
            "diseases": canonical("disease", row["diseases_included"]),
            "granular_modalities": canonical("modality", row["granular_data_modality"]),
            "fair_level": fair_level(row["fair_compliance_notes"]),
            "alternative_urls": re.findall(r"https?://[^\s'\"‘’“”\]]+", row["alternative_urls"]),
        }
    if table == "publications":
        return {
            "pmcid": first_match(r"PMC[0-9]+", row["pubmed_central_link"]),
            "publication_year": first_match(r"\b(19|20)[0-9]{2}\b", row["publication_date"]),
        }
    return {"pmcid": first_match(r"PMC[0-9]+", row["source_url"])} if "source_url" in row else {}


def insert(con: duckdb.DuckDBPyConnection, table: str, records: list[dict]) -> None:
    """Bulk-insert records; the database checks types, keys and constraints."""
    types = {name: kind for name, kind, *_ in con.execute(f"DESCRIBE {table}").fetchall()}
    if missing := set(types) - set(records[0]):
        raise ValueError(f"{table}: source file lacks {sorted(missing)}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "rows.ndjson"
        with path.open("w", encoding="utf-8") as fh:
            fh.writelines(json.dumps({c: r[c] for c in types}) + "\n" for r in records)
        con.execute(
            f"INSERT INTO {table} BY NAME "
            "SELECT * FROM read_json(?, format='newline_delimited', columns=?)",
            [str(path), types],
        )
    logger.info(f"Wrote {len(records)} rows → {table}")


def to_records(con: duckdb.DuckDBPyConnection, table: str, rows: list[Row], derived: list[dict]) -> list[dict]:
    """Turn cells into typed values: lists are split and blanks become NULL."""
    lists = {name for name, kind, *_ in con.execute(f"DESCRIBE {table}").fetchall() if kind.endswith("[]")}
    return [
        {
            "row_id": i,
            **{
                c: split_list(v, "," if c in COMMA_SEPARATED else ";") if c in lists else v.strip() or None
                for c, v in row.items()
            },
            **extra,
        }
        for i, (row, extra) in enumerate(zip(rows, derived))
    ]


def build(tables_dir: Path = TABLES_DIR, db_path: Path = DB_PATH) -> Path:
    """Build the database, replacing an existing file only on success.

    Args:
        tables_dir: The repo's tables/ directory.
        db_path: Destination file.

    Returns:
        db_path.
    """
    synonyms = read_synonyms(tables_dir)
    ids = read_resource_ids(tables_dir / "resource_ids.tsv")
    rows = {table: read_latest(tables_dir, pattern) for table, pattern in SOURCES.items()}
    if new := [n for r in rows["resources"] if (n := r["resource_name"].strip()) not in ids]:
        raise ValueError(f"Resources without a permanent id: {new}. Run build_db.py --assign-ids and commit.")

    tmp_path = db_path.with_name(db_path.name + ".tmp")
    tmp_path.unlink(missing_ok=True)
    with duckdb.connect(str(tmp_path)) as con:
        con.execute((API_DIR / "schema.sql").read_text(encoding="utf-8"))
        insert(
            con,
            "synonyms",
            [{"kind": k, "form": f, "canonical": c} for k, forms in synonyms.items() for f, c in forms.items()],
        )
        for table, table_rows in rows.items():
            derived = [add_derived(table, r, ids, synonyms) for r in table_rows]
            insert(con, table, to_records(con, table, table_rows, derived))
        row_ids = {r["resource_name"].strip(): i for i, r in enumerate(rows["resources"])}
        for link, (table, column) in LINKS.items():
            pairs = [(i, name) for i, r in enumerate(rows[table]) for name in split_list(r[column])]
            if unknown := {name for _, name in pairs if name not in row_ids}:
                raise ValueError(f"{table} names resources missing from the inventory: {sorted(unknown)}")
            if pairs:
                insert(con, link, [{"row_id": i, "resource_row_id": row_ids[name]} for i, name in pairs])
    os.replace(tmp_path, db_path)
    logger.info(f"Built {db_path.name} ({db_path.stat().st_size / 1e6:.1f} MB)")
    return db_path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tables-dir", type=Path, default=TABLES_DIR)
    parser.add_argument("--output", type=Path, default=DB_PATH)
    parser.add_argument("--assign-ids", action="store_true")
    args = parser.parse_args()
    if args.assign_ids:
        assign_resource_ids(args.tables_dir)
    build(args.tables_dir, args.output)
