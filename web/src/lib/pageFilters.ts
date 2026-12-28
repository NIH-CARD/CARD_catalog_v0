import type {
  CellularModel,
  CodeRepo,
  FacetSpec,
  PubDataset,
  PubGrant,
  PubModel,
  PubSoftware,
  Resource,
  Supplementary,
} from "../types";
import { matchesFacet, matchesQuery } from "./filter";
import { fairLevel } from "./graphColors";
import type { GraphPublication } from "./paperGraph";

/**
 * Facets and search fields of the pages the HTTP API also serves. The API keeps
 * its own copy in api/api/tables.py; pageFilters.test.ts and the backend
 * tests run the same cases (api/tests/filter_cases.json) so they can't drift.
 */

type Selections = Partial<Record<string, Set<string>>>;
type Canonicalize = (value: string) => string;

export function filterRows<T>(
  rows: readonly T[],
  facets: readonly FacetSpec<T>[],
  searchFields: (keyof T & string)[],
  selections: Selections,
  query: string,
): T[] {
  return rows.filter(
    (r) =>
      facets.every((spec) => matchesFacet(r, spec, selections[spec.field] ?? new Set())) &&
      matchesQuery(r, searchFields, query),
  );
}

// --- Resources ---

const PART_OF_SPEC: FacetSpec<Resource> = { field: "Is Part Of", multivalue: true, delimiter: ";" };

export const RESOURCE_SEARCH_FIELDS: (keyof Resource & string)[] = [
  "Resource Name",
  "Abbreviation",
  "Notes",
  "FAIR Compliance Notes",
];

export function resourceFacets(
  canonicalizeDisease: Canonicalize,
  canonicalizeModality: Canonicalize,
): readonly FacetSpec<Resource>[] {
  return [
    { field: "Resource Type", multivalue: true, delimiter: "," },
    { field: "Diseases Included", multivalue: true, canonicalize: canonicalizeDisease },
    { field: "Coarse Data Modality", multivalue: true, delimiter: "," },
    { field: "Granular Data Modality", multivalue: true, canonicalize: canonicalizeModality },
    { field: "FAIR Compliance Notes", label: "FAIR Compliance", canonicalize: fairLevel },
    PART_OF_SPEC,
  ];
}

export function filterResources(
  rows: readonly Resource[],
  facets: readonly FacetSpec<Resource>[],
  selections: Selections,
  query: string,
): Resource[] {
  const partOf = selections["Is Part Of"] ?? new Set<string>();
  // When filtering by parent, include child resources AND the parent itself
  const scoped = rows.filter(
    (r) => partOf.size === 0 || matchesFacet(r, PART_OF_SPEC, partOf) || partOf.has(r.Abbreviation),
  );
  const others = facets.filter((spec) => spec.field !== "Is Part Of");
  return filterRows(scoped, others, RESOURCE_SEARCH_FIELDS, selections, query);
}

// --- Publications ---

export const PUBLICATION_SEARCH_FIELDS: (keyof GraphPublication & string)[] = [
  "Title",
  "Abstract",
  "Authors",
  "Keywords",
  "Resource Name",
];

export const PUBLICATION_FACETS: readonly FacetSpec<GraphPublication>[] = [
  { field: "Resource Name", label: "Study", multivalue: true, delimiter: ";" },
  { field: "Keywords", label: "Keywords", multivalue: true, delimiter: ";" },
  { field: "Authors", label: "Authors", multivalue: true, delimiter: ";" },
  { field: "Publication Year", label: "Year", multivalue: false },
];

// --- Cited datasets ---

export const DATASET_FACETS: readonly FacetSpec<PubDataset>[] = [
  { field: "data_repository", label: "Data Repository", multivalue: false },
  { field: "citation_type", label: "Citation Type", multivalue: false },
  { field: "dataset_keywords", label: "Keywords", multivalue: true, delimiter: "," },
];

export const DATASET_SEARCH_FIELDS: (keyof PubDataset & string)[] = [
  "dataset_identifier",
  "dataset_context_from_paper",
  "dataset_keywords",
  "pub_title",
];

// --- Code repositories ---

export const CODE_FACETS: readonly FacetSpec<CodeRepo>[] = [
  { field: "Resource Name", label: "Resource Name", multivalue: true, delimiter: ";" },
  { field: "Languages", multivalue: true },
  { field: "Data Types", multivalue: true },
  { field: "Tooling", multivalue: true },
  { field: "Biomedical Relevance", multivalue: false },
];

export const CODE_SEARCH_FIELDS: (keyof CodeRepo & string)[] = [
  "Resource Name",
  "Code Summary",
  "Relevance Rationale",
  "Owner",
];

// --- Cellular models ---

export const CELLULAR_FACETS: readonly FacetSpec<CellularModel>[] = [
  { field: "Gene", multivalue: false },
  { field: "Condition", multivalue: false },
  { field: "Parental Line", multivalue: false },
  { field: "Genotype", multivalue: false },
];

export const CELLULAR_SEARCH_FIELDS: (keyof CellularModel & string)[] = [
  "Product Code",
  "Gene",
  "Gene Variant",
  "Condition",
  "Other Names",
  "About this gene",
  "About this variant",
];

// --- Supplementary files ---

export const SUPPLEMENTARY_FACETS: readonly FacetSpec<Supplementary>[] = [
  { field: "file_extension", label: "Extension", multivalue: false },
  { field: "content_type", label: "Content Type", multivalue: false },
  { field: "source_section", label: "Source Section", multivalue: false },
];
export const SUPPLEMENTARY_SEARCH_FIELDS: (keyof Supplementary & string)[] = [
  "title",
  "caption",
  "description",
  "link",
];

// --- Grants ---

export const GRANT_FACETS: readonly FacetSpec<PubGrant>[] = [
  { field: "funder_name", label: "Funder", multivalue: false },
  { field: "grant_number", label: "Grant Number", multivalue: false },
  { field: "recipient", label: "Recipient", multivalue: false },
];
export const GRANT_SEARCH_FIELDS: (keyof PubGrant & string)[] = [
  "funder_name",
  "grant_number",
  "recipient",
  "funding_context_from_paper",
];

// --- Software mentions ---

export const SOFTWARE_FACETS: readonly FacetSpec<PubSoftware>[] = [
  { field: "software_name", label: "Software", multivalue: false },
  { field: "version", label: "Version", multivalue: false },
  { field: "mention_type", label: "Mention Type", multivalue: false },
];
export const SOFTWARE_SEARCH_FIELDS: (keyof PubSoftware & string)[] = [
  "software_name",
  "version",
  "mention_type",
  "context_from_paper",
];

// --- AI/ML models ---

export const MODEL_FACETS: readonly FacetSpec<PubModel>[] = [
  { field: "model_name", label: "Model", multivalue: false },
  { field: "version", label: "Version", multivalue: false },
  { field: "mention_type", label: "Mention Type", multivalue: false },
];
export const MODEL_SEARCH_FIELDS: (keyof PubModel & string)[] = [
  "model_name",
  "version",
  "mention_type",
  "context_from_paper",
];
