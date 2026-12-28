"""The /api/v1 endpoints, generated from the table registry."""
# No `from __future__ import annotations`: FastAPI needs the parameter types
# built inside _add_table as real objects, not strings.
import csv
import io
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, create_model

from query import Catalog, InvalidSearch
from tables import TABLES, Table

LICENSE_URL = "https://creativecommons.org/licenses/by-nc/4.0/"
MAX_LIMIT = 1000

router = APIRouter(prefix="/api/v1")


class ListParams(BaseModel):
    """Query parameters shared by every table; unknown ones are rejected."""

    model_config = ConfigDict(extra="forbid")

    q: str = Field("", max_length=200, description="Text search: a case-insensitive regular expression")
    limit: int = Field(100, ge=1, le=MAX_LIMIT, description="Rows per page")
    offset: int = Field(0, ge=0, description="Rows to skip")
    format: Literal["json", "csv", "tsv"] = "json"


class Page(BaseModel):
    """One page of rows."""

    table: str
    total: int = Field(description="Rows matching the filters, across all pages")
    limit: int
    offset: int
    license: str = LICENSE_URL
    data: list[dict[str, Any]]


class FacetValue(BaseModel):
    """One filter value and how many rows have it."""

    value: str
    count: int


class Facets(BaseModel):
    """The values one filter accepts."""

    table: str
    field: str
    license: str = LICENSE_URL
    values: list[FacetValue]


def to_delimited(columns: list[str], rows: list[tuple], delimiter: str) -> str:
    """Return a header line plus rows; lists are joined with "; "."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(["; ".join(v or "" for v in c) if isinstance(c, list) else c for c in row] for row in rows)
    return out.getvalue()


def _add_table(table: Table) -> None:
    by_param = {f.param: f for f in table.filters}
    Params = create_model(
        f"{table.name.capitalize()}Params",
        __base__=ListParams,
        **{
            f.param: (list[str], Field(default_factory=list, description=f"{f.description}. Repeat to match any."))
            for f in table.filters
        },
    )
    FacetField = Literal[tuple(by_param)]

    def list_rows(request: Request, response: Response, params: Annotated[Params, Query()]) -> Any:
        catalog: Catalog = request.app.state.catalog
        filters = {p: getattr(params, p) for p in by_param}
        try:
            total, columns, rows = catalog.rows(table, filters, params.q, params.limit, params.offset)
        except InvalidSearch as exc:
            raise HTTPException(422, f"q is not a valid regular expression: {exc}") from exc
        headers = {"X-Total-Count": str(total), "Link": f'<{LICENSE_URL}>; rel="license"'}
        if params.format == "json":
            response.headers.update(headers)
            return Page(
                table=table.name,
                total=total,
                limit=params.limit,
                offset=params.offset,
                data=[dict(zip(columns, row)) for row in rows],
            )
        delimiter, media_type = {
            "csv": (",", "text/csv"),
            "tsv": ("\t", "text/tab-separated-values"),
        }[params.format]
        headers["Content-Disposition"] = f'inline; filename="{table.name}.{params.format}"'
        return Response(to_delimited(columns, rows, delimiter), media_type=media_type, headers=headers)

    def list_facets(
        request: Request,
        field: Annotated[FacetField, Query(description="Filter to list values for")],
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 100,
    ) -> Facets:
        catalog: Catalog = request.app.state.catalog
        counts = catalog.facet_counts(table, by_param[field], limit)
        return Facets(
            table=table.name, field=field, values=[FacetValue(value=v, count=n) for v, n in counts]
        )

    router.add_api_route(
        f"/{table.name}", list_rows, response_model=Page, name=f"list_{table.name}",
        summary=f"List {table.name}", tags=[table.name],
    )
    router.add_api_route(
        f"/{table.name}/facets", list_facets, response_model=Facets, name=f"{table.name}_facets",
        summary=f"List filter values for {table.name}", tags=[table.name],
    )


for _table in TABLES.values():
    _add_table(_table)


@router.get("/resources/{resource_id}", tags=["resources"], summary="Get one resource by its permanent id")
def get_resource(request: Request, response: Response, resource_id: str) -> dict[str, Any]:
    resource = request.app.state.catalog.resource(resource_id)
    if resource is None:
        raise HTTPException(404, f"No resource {resource_id}")
    response.headers["Link"] = f'<{LICENSE_URL}>; rel="license"'
    return resource
