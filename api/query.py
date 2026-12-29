"""Parameterized, read-only queries against the api views. The only module that runs SQL."""
from __future__ import annotations

from pathlib import Path

import duckdb

from tables import Filter, Table


class InvalidSearch(ValueError):
    """The search text is not a valid regular expression."""


class Catalog:
    """Read-only access to the DuckDB file made by build_db.py."""

    def __init__(self, db_path: Path) -> None:
        if not db_path.exists():
            raise FileNotFoundError(f"{db_path} not found: run build_db.py first")
        self._con = duckdb.connect(str(db_path), read_only=True)
        self._synonyms = {(k, f): c for k, f, c in self._con.execute("FROM synonyms").fetchall()}
        self._lists = {
            (view, column)
            for view, column in self._con.execute(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'api' AND data_type LIKE '%[]'"
            ).fetchall()
        }

    def close(self) -> None:
        """Close the database."""
        self._con.close()

    def _where(self, table: Table, filters: dict[str, list[str]], q: str) -> tuple[str, list[object]]:
        clauses: list[str] = []
        params: list[object] = []
        for f in table.filters:
            if not (values := filters.get(f.param)):
                continue
            if f.synonyms:
                values = [self._synonyms.get((f.synonyms, v.lower()), v) for v in values]
            if (table.name, f.column) in self._lists:
                clause = f"list_has_any({f.column}, ?::VARCHAR[])"
            else:
                clause = f"list_contains(?::VARCHAR[], {f.column}::VARCHAR)"
            params.append(values)
            if f.or_column:
                clause = f"({clause} OR coalesce(list_contains(?::VARCHAR[], {f.or_column}), false))"
                params.append(values)
            clauses.append(clause)
        if q:
            columns = (
                f"array_to_string({c}, '; ')" if (table.name, c) in self._lists else c for c in table.search
            )
            clauses.append("(" + " OR ".join(f"regexp_matches({c}, ?, 'i')" for c in columns) + ")")
            params += [q] * len(table.search)
        return (" WHERE " + " AND ".join(clauses) if clauses else ""), params

    def rows(
        self, table: Table, filters: dict[str, list[str]], q: str = "", limit: int = 100, offset: int = 0
    ) -> tuple[int, list[str], list[tuple]]:
        """Return (total matches, column names, one page of rows).

        Args:
            table: View to read.
            filters: {param: values}; values are OR-ed, params are AND-ed.
            q: Case-insensitive regular expression, or "".
            limit: Page size.
            offset: Rows to skip.

        Raises:
            InvalidSearch: If q is not a valid regular expression.
        """
        where, params = self._where(table, filters, q)
        with self._con.cursor() as cur:  # one cursor per request: connections are not thread-safe
            try:
                total = cur.execute(f"SELECT count(*) FROM api.{table.name}{where}", params).fetchone()[0]
                cur.execute(
                    f"SELECT * EXCLUDE (row_id) FROM api.{table.name}{where} ORDER BY row_id LIMIT ? OFFSET ?",
                    [*params, limit, offset],
                )
            except duckdb.InvalidInputException as exc:
                if q:
                    raise InvalidSearch(str(exc)) from exc
                raise
            return total, [d[0] for d in cur.description], cur.fetchall()

    def resource(self, resource_id: str) -> dict[str, object] | None:
        """Return one resource by its permanent id."""
        with self._con.cursor() as cur:
            row = cur.execute(
                "SELECT * EXCLUDE (row_id) FROM api.resources WHERE resource_id = ?", [resource_id]
            ).fetchone()
            return dict(zip((d[0] for d in cur.description), row)) if row else None

    def facet_counts(self, table: Table, f: Filter, limit: int) -> list[tuple[str, int]]:
        """Return a filter's values with row counts, most common first."""
        value = f"unnest({f.column})" if (table.name, f.column) in self._lists else f"{f.column}::VARCHAR"
        with self._con.cursor() as cur:
            return cur.execute(
                f"SELECT v, count(*) AS n FROM (SELECT {value} AS v FROM api.{table.name}) "
                "WHERE v IS NOT NULL GROUP BY v ORDER BY n DESC, v LIMIT ?",
                [limit],
            ).fetchall()
