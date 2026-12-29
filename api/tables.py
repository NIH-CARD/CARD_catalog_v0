"""What the API serves: each view's search columns and URL filters.

Mirrors the app's facets in ``web/src/lib/pageFilters.ts``; both are tested
against ``api/tests/filter_cases.json``. Columns are defined in ``schema.sql``.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Filter:
    """One URL parameter matched against the values of one column."""

    param: str
    column: str
    description: str
    synonyms: str | None = None  # synonyms.kind to translate the value with
    or_column: str | None = None  # a row also matches if this column equals the value


@dataclass(frozen=True)
class Table:
    """One served view."""

    name: str
    search: tuple[str, ...]
    filters: tuple[Filter, ...]


PMC = Filter("pmc", "pmcid", "PMC ID of the paper, e.g. PMC12204281")
MENTION = (
    Filter("version", "version", "Version"),
    Filter("mention_type", "mention_type", "How the paper mentions it, e.g. used"),
    PMC,
)

TABLES = {
    t.name: t
    for t in (
        Table(
            "resources",
            search=("resource_name", "abbreviation", "notes", "fair_compliance_notes"),
            filters=(
                Filter("type", "resource_type", "Resource type"),
                Filter("disease", "diseases", "Disease, any known synonym", synonyms="disease"),
                Filter("modality", "coarse_data_modality", "Coarse data modality"),
                Filter(
                    "granular_modality",
                    "granular_modalities",
                    "Granular data modality, any known synonym",
                    synonyms="modality",
                ),
                Filter("fair", "fair_level", "FAIR level, e.g. Excellent"),
                Filter(
                    "part_of",
                    "is_part_of",
                    "Parent resource abbreviation; also returns the parent itself",
                    or_column="abbreviation",
                ),
            ),
        ),
        Table(
            "publications",
            search=("title", "abstract", "authors", "keywords", "resource_name"),
            filters=(
                Filter("resource", "resource_name", "Resource (study) name"),
                Filter("keyword", "keywords", "Keyword"),
                Filter("author", "authors", "Author, as 'Last First'"),
                Filter("year", "publication_year", "Publication year"),
                PMC,
            ),
        ),
        Table(
            "datasets",
            search=("dataset_identifier", "dataset_context_from_paper", "dataset_keywords", "pub_title"),
            filters=(
                Filter("repository", "data_repository", "Data repository"),
                Filter("citation_type", "citation_type", "Citation type, e.g. Primary"),
                Filter("keyword", "dataset_keywords", "Dataset keyword"),
                PMC,
            ),
        ),
        Table(
            "code_repos",
            search=("resource_name", "code_summary", "relevance_rationale", "owner"),
            filters=(
                Filter("resource", "resource_name", "Resource (study) name"),
                Filter("language", "languages", "Programming language"),
                Filter("data_type", "data_types", "Data type"),
                Filter("tooling", "tooling", "Tool or library"),
                Filter("relevance", "biomedical_relevance", "Biomedical relevance verdict, e.g. YES"),
            ),
        ),
        Table(
            "cellular_models",
            search=(
                "product_code",
                "gene",
                "gene_variant",
                "condition",
                "other_names",
                "about_this_gene",
                "about_this_variant",
            ),
            filters=(
                Filter("gene", "gene", "Gene symbol, e.g. FUS"),
                Filter("condition", "condition", "Condition"),
                Filter("parental_line", "parental_line", "Parental cell line"),
                Filter("genotype", "genotype", "Genotype, e.g. SNV/SNV"),
            ),
        ),
        Table(
            "supplementary",
            search=("title", "caption", "description", "link"),
            filters=(
                Filter("extension", "file_extension", "File extension, e.g. docx"),
                Filter("content_type", "content_type", "Content type"),
                Filter("section", "source_section", "Section of the paper the file was found in"),
                PMC,
            ),
        ),
        Table(
            "grants",
            search=("funder_name", "grant_number", "recipient", "funding_context_from_paper"),
            filters=(
                Filter("funder", "funder_name", "Funder name"),
                Filter("grant_number", "grant_number", "Grant number"),
                Filter("recipient", "recipient", "Grant recipient"),
                PMC,
            ),
        ),
        Table(
            "software",
            search=("software_name", "version", "mention_type", "context_from_paper"),
            filters=(Filter("name", "software_name", "Software name"), *MENTION),
        ),
        Table(
            "models",
            search=("model_name", "version", "mention_type", "context_from_paper"),
            filters=(Filter("name", "model_name", "Name of the AI/ML model"), *MENTION),
        ),
    )
}
