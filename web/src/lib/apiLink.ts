/** Facet field -> API parameter, per API table (see api/api/tables.py). */
export const API_PARAMS = {
  resources: {
    "Resource Type": "type",
    "Diseases Included": "disease",
    "Coarse Data Modality": "modality",
    "Granular Data Modality": "granular_modality",
    "FAIR Compliance Notes": "fair",
    "Is Part Of": "part_of",
  },
  publications: {
    "Resource Name": "resource",
    Keywords: "keyword",
    Authors: "author",
    "Publication Year": "year",
  },
} as const satisfies Record<string, Record<string, string>>;

export type ApiTable = keyof typeof API_PARAMS;

/** Build the API URL that returns the same rows as a page's current filters. */
export function buildApiUrl(
  baseUrl: string,
  table: ApiTable,
  selections: Partial<Record<string, Set<string>>>,
  query: string,
): string {
  const params = new URLSearchParams();
  for (const [field, param] of Object.entries(API_PARAMS[table])) {
    for (const value of selections[field] ?? []) params.append(param, value);
  }
  if (query) params.set("q", query);
  const qs = params.toString();
  return `${baseUrl.replace(/\/+$/, "")}/api/v1/${table}${qs ? `?${qs}` : ""}`;
}
