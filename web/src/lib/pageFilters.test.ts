import { describe, expect, it } from "vitest";
import fixture from "../../../api/tests/filter_cases.json";
import type { FacetSpec, Resource } from "../types";
import { API_PARAMS, buildApiUrl } from "./apiLink";
import { publicationYearFrom } from "./loadPublications";
import {
  CELLULAR_FACETS,
  CELLULAR_SEARCH_FIELDS,
  CODE_FACETS,
  CODE_SEARCH_FIELDS,
  DATASET_FACETS,
  DATASET_SEARCH_FIELDS,
  filterResources,
  filterRows,
  GRANT_FACETS,
  GRANT_SEARCH_FIELDS,
  MODEL_FACETS,
  MODEL_SEARCH_FIELDS,
  PUBLICATION_FACETS,
  PUBLICATION_SEARCH_FIELDS,
  resourceFacets,
  SOFTWARE_FACETS,
  SOFTWARE_SEARCH_FIELDS,
  SUPPLEMENTARY_FACETS,
  SUPPLEMENTARY_SEARCH_FIELDS,
} from "./pageFilters";
import type { GraphPublication } from "./paperGraph";
import { buildLookup } from "./synonyms";

type Selections = Record<string, Set<string>>;
interface Case {
  name: string;
  filters: Partial<Record<string, string[]>>;
  q: string;
  expect: string[];
}

const canonicalizer = (lookup: Map<string, string>) => (v: string) => lookup.get(v.toLowerCase()) ?? v;
const RESOURCE_FACETS = resourceFacets(
  canonicalizer(buildLookup(fixture.synonyms.disease)),
  canonicalizer(buildLookup(fixture.synonyms.modality)),
);

type Row = Record<string, string>;
interface PlainTable {
  fixture: { key: string; rows: Row[]; cases: Case[] };
  facets: readonly FacetSpec<Row>[];
  search: string[];
  params: Record<string, string>; // facet field -> API parameter
}

function plain<T>(
  table: keyof typeof fixture.tables,
  facets: readonly FacetSpec<T>[],
  search: (keyof T & string)[],
  params: Record<string, string>,
): PlainTable {
  return {
    fixture: fixture.tables[table] as unknown as PlainTable["fixture"],
    facets: facets as unknown as PlainTable["facets"],
    search,
    params,
  };
}

const MENTION_PARAMS = { version: "version", mention_type: "mention_type" };
const PLAIN_TABLES: Record<string, PlainTable> = {
  datasets: plain("datasets", DATASET_FACETS, DATASET_SEARCH_FIELDS, {
    data_repository: "repository",
    citation_type: "citation_type",
    dataset_keywords: "keyword",
  }),
  code_repos: plain("code_repos", CODE_FACETS, CODE_SEARCH_FIELDS, {
    "Resource Name": "resource",
    Languages: "language",
    "Data Types": "data_type",
    Tooling: "tooling",
    "Biomedical Relevance": "relevance",
  }),
  cellular_models: plain("cellular_models", CELLULAR_FACETS, CELLULAR_SEARCH_FIELDS, {
    Gene: "gene",
    Condition: "condition",
    "Parental Line": "parental_line",
    Genotype: "genotype",
  }),
  supplementary: plain("supplementary", SUPPLEMENTARY_FACETS, SUPPLEMENTARY_SEARCH_FIELDS, {
    file_extension: "extension",
    content_type: "content_type",
    source_section: "section",
  }),
  grants: plain("grants", GRANT_FACETS, GRANT_SEARCH_FIELDS, {
    funder_name: "funder",
    grant_number: "grant_number",
    recipient: "recipient",
  }),
  software: plain("software", SOFTWARE_FACETS, SOFTWARE_SEARCH_FIELDS, { software_name: "name", ...MENTION_PARAMS }),
  models: plain("models", MODEL_FACETS, MODEL_SEARCH_FIELDS, { model_name: "name", ...MENTION_PARAMS }),
};

function toSelections(filters: Case["filters"], params: Record<string, string>): Selections {
  const fieldOf = Object.fromEntries(Object.entries(params).map(([field, param]) => [param, field]));
  return Object.fromEntries(
    Object.entries(filters).map(([param, values]) => {
      if (!fieldOf[param]) throw new Error(`No facet for API parameter ${param}`);
      return [fieldOf[param], new Set(values)];
    }),
  );
}

// The same cases run against the API in api/tests/test_api.py.
describe("page filters match the shared API cases", () => {
  const { resources, publications } = fixture.tables;

  it.each(resources.cases as Case[])("resources: $name", (c) => {
    const rows = resources.rows as unknown as Resource[];
    const out = filterResources(rows, RESOURCE_FACETS, toSelections(c.filters, API_PARAMS.resources), c.q);
    expect(out.map((r) => r["Resource Name"])).toEqual(c.expect);
  });

  it.each(publications.cases as Case[])("publications: $name", (c) => {
    const rows = publications.rows.map((r) => ({
      ...r,
      "Publication Year": publicationYearFrom(r["Publication Date"]),
    })) as unknown as GraphPublication[];
    const selections = toSelections(c.filters, API_PARAMS.publications);
    const out = filterRows(rows, PUBLICATION_FACETS, PUBLICATION_SEARCH_FIELDS, selections, c.q);
    expect(out.map((r) => r.Title)).toEqual(c.expect);
  });

  it.each(
    Object.entries(PLAIN_TABLES).flatMap(([table, spec]) => spec.fixture.cases.map((c) => ({ table, spec, c, name: c.name }))),
  )("$table: $name", ({ spec, c }) => {
    const { rows, key } = spec.fixture;
    const out = filterRows(rows, spec.facets, spec.search, toSelections(c.filters, spec.params), c.q);
    expect(out.map((r) => r[key])).toEqual(c.expect);
  });

  it.each(Object.entries(PLAIN_TABLES))("%s: every facet has an API parameter", (_, spec) => {
    expect(spec.facets.map((f) => f.field).sort()).toEqual(Object.keys(spec.params).sort());
  });
});

describe("buildApiUrl", () => {
  it("has an API parameter for every page facet", () => {
    const fields = (facets: readonly FacetSpec<never>[]) => facets.map((f) => f.field as string).sort();
    expect(fields(RESOURCE_FACETS as never)).toEqual(Object.keys(API_PARAMS.resources).sort());
    expect(fields(PUBLICATION_FACETS as never)).toEqual(Object.keys(API_PARAMS.publications).sort());
  });

  it("repeats parameters and escapes values", () => {
    const url = buildApiUrl(
      "https://api.example.org/",
      "resources",
      { "Diseases Included": new Set(["Alzheimer's Disease", "A & B"]), "Resource Type": new Set() },
      "rna.*seq",
    );
    const parsed = new URL(url);
    expect(parsed.origin + parsed.pathname).toBe("https://api.example.org/api/v1/resources");
    expect(parsed.searchParams.getAll("disease")).toEqual(["Alzheimer's Disease", "A & B"]);
    expect(parsed.searchParams.has("type")).toBe(false);
    expect(parsed.searchParams.get("q")).toBe("rna.*seq");
  });

  it("omits the query string when nothing is selected", () => {
    expect(buildApiUrl("http://localhost:8000", "publications", {}, "")).toBe(
      "http://localhost:8000/api/v1/publications",
    );
  });
});
