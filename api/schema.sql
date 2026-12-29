-- CARD Catalog database (DuckDB). build_db.py creates it from tables/ and it is read-only after that.
--
-- main.*  tables. Columns are the TSV headers in snake_case, plus derived ones marked "derived".
--         row_id is the row's position in its file: internal, and different after every build.
-- api.*   views, the only thing the HTTP API reads.

CREATE TABLE synonyms (
    kind       VARCHAR NOT NULL CHECK (kind IN ('disease', 'modality')),
    form       VARCHAR NOT NULL CHECK (form = lower(form)),
    canonical  VARCHAR NOT NULL,
    PRIMARY KEY (kind, form)
);

-- ------------------------------------------------------------------- entities

CREATE TABLE resources (
    row_id                  INTEGER PRIMARY KEY,
    resource_id             VARCHAR NOT NULL UNIQUE,  -- derived: permanent, from tables/resource_ids.tsv
    resource_name           VARCHAR NOT NULL UNIQUE,
    abbreviation            VARCHAR,                  -- not unique: several resources share one
    resource_type           VARCHAR[] NOT NULL,
    diseases                VARCHAR[] NOT NULL,       -- derived: diseases_included with synonyms merged
    diseases_included       VARCHAR[] NOT NULL,
    coarse_data_modality    VARCHAR[] NOT NULL,
    granular_modalities     VARCHAR[] NOT NULL,       -- derived: granular_data_modality with synonyms merged
    granular_data_modality  VARCHAR[] NOT NULL,
    sample_size             VARCHAR,
    access_url              VARCHAR,
    alternative_urls        VARCHAR[] NOT NULL,       -- derived: the URLs in a hand-typed list
    fair_level              VARCHAR CHECK (fair_level IN ('Excellent', 'Strong', 'Good', 'Not rated')),  -- derived
    fair_compliance_notes   VARCHAR,
    notes                   VARCHAR,
    is_part_of              VARCHAR[] NOT NULL,       -- abbreviations of parent resources
    date_added_to_catalog   DATE
);

CREATE TABLE publications (
    row_id               INTEGER PRIMARY KEY,
    pmcid                VARCHAR UNIQUE,              -- derived
    pmid                 VARCHAR UNIQUE,
    doi                  VARCHAR UNIQUE,
    pubmed_central_link  VARCHAR,
    title                VARCHAR,
    abstract             VARCHAR,
    authors              VARCHAR[] NOT NULL,
    affiliations         VARCHAR,
    keywords             VARCHAR[] NOT NULL,
    publication_date     VARCHAR,                     -- as supplied: '2025-05-05', '2025 Dec', '2026'
    publication_year     SMALLINT,                    -- derived
    data_completeness    SMALLINT,
    verification_status  VARCHAR,
    paperclip_repo       VARCHAR,
    paperclip_doc_id     VARCHAR,
    fetched_with         VARCHAR,
    inclusion_criteria   VARCHAR,
    claim_text           VARCHAR
);

CREATE TABLE code_repos (
    row_id                INTEGER PRIMARY KEY,
    repository_link       VARCHAR NOT NULL UNIQUE,
    source                VARCHAR,
    owner                 VARCHAR,
    contributors          VARCHAR[] NOT NULL,
    languages             VARCHAR[] NOT NULL,
    biomedical_relevance  VARCHAR,
    relevance_rationale   VARCHAR,
    code_summary          VARCHAR,
    data_types            VARCHAR[] NOT NULL,
    tooling               VARCHAR[] NOT NULL,
    fair_score            TINYINT CHECK (fair_score BETWEEN 0 AND 10),
    fair_issues           VARCHAR[] NOT NULL
);

CREATE TABLE cellular_models (
    row_id                INTEGER PRIMARY KEY,
    product_code          VARCHAR NOT NULL UNIQUE,
    parental_line         VARCHAR,
    gene                  VARCHAR,
    gene_variant          VARCHAR,
    genotype              VARCHAR,
    dbsnp                 VARCHAR,
    condition             VARCHAR,
    other_names           VARCHAR,
    genome_assembly       VARCHAR,
    protospacer_sequence  VARCHAR,
    genomic_coordinate    VARCHAR,
    genomic_sequence      VARCHAR,
    procurement_link      VARCHAR,
    about_this_gene       VARCHAR,
    about_this_variant    VARCHAR,
    linked_publications   VARCHAR[] NOT NULL          -- PMC IDs
);

-- --------------------------------------------------- links between the entities

CREATE TABLE publication_resources (
    row_id           INTEGER NOT NULL REFERENCES publications (row_id),
    resource_row_id  INTEGER NOT NULL REFERENCES resources (row_id),
    PRIMARY KEY (row_id, resource_row_id)
);

CREATE TABLE code_repo_resources (
    row_id           INTEGER NOT NULL REFERENCES code_repos (row_id),
    resource_row_id  INTEGER NOT NULL REFERENCES resources (row_id),
    PRIMARY KEY (row_id, resource_row_id)
);

CREATE TABLE cellular_model_resources (
    row_id           INTEGER NOT NULL REFERENCES cellular_models (row_id),
    resource_row_id  INTEGER NOT NULL REFERENCES resources (row_id),
    PRIMARY KEY (row_id, resource_row_id)
);

-- ----------------------------------------------------- extracted from paper text
-- pmcid is not a foreign key: these also cover papers that are not in publications.

CREATE TABLE datasets (
    row_id                      INTEGER PRIMARY KEY,
    pmcid                       VARCHAR NOT NULL,     -- derived
    source_url                  VARCHAR NOT NULL,
    pub_title                   VARCHAR,
    dataset_identifier          VARCHAR,
    data_repository             VARCHAR,
    dataset_context_from_paper  VARCHAR,
    dataset_keywords            VARCHAR[] NOT NULL,
    citation_type               VARCHAR,
    dataset_webpage             VARCHAR,
    access_mode                 VARCHAR,
    raw_data_format             VARCHAR
);

CREATE TABLE supplementary (
    row_id               INTEGER PRIMARY KEY,
    pmcid                VARCHAR NOT NULL,            -- derived
    source_url           VARCHAR NOT NULL,
    pub_title            VARCHAR,
    link                 VARCHAR,
    download_link        VARCHAR,
    title                VARCHAR,
    content_type         VARCHAR,
    id                   VARCHAR,                     -- the file's id inside the paper, e.g. SD1
    caption              VARCHAR,
    description          VARCHAR,
    source_section       VARCHAR,
    context_description  VARCHAR,
    file_extension       VARCHAR,
    dataset_identifier   VARCHAR,
    data_repository      VARCHAR,
    dataset_webpage      VARCHAR,
    access_mode          VARCHAR,
    raw_data_format      VARCHAR
);

CREATE TABLE grants (
    row_id                      INTEGER PRIMARY KEY,
    pmcid                       VARCHAR NOT NULL,     -- derived
    source_url                  VARCHAR NOT NULL,
    funder_name                 VARCHAR,
    grant_number                VARCHAR,
    recipient                   VARCHAR,
    funding_context_from_paper  VARCHAR
);

CREATE TABLE software (
    row_id              INTEGER PRIMARY KEY,
    pmcid               VARCHAR NOT NULL,             -- derived
    source_url          VARCHAR NOT NULL,
    software_name       VARCHAR,
    version             VARCHAR,
    mention_type        VARCHAR,
    url                 VARCHAR,
    context_from_paper  VARCHAR
);

CREATE TABLE models (  -- AI/ML models named in papers
    row_id              INTEGER PRIMARY KEY,
    pmcid               VARCHAR NOT NULL,             -- derived
    source_url          VARCHAR NOT NULL,
    model_name          VARCHAR,
    version             VARCHAR,
    mention_type        VARCHAR,
    url                 VARCHAR,
    context_from_paper  VARCHAR
);

-- ----------------------------------------------------------------------- views

CREATE SCHEMA api;

CREATE VIEW api.resources AS FROM main.resources;
CREATE VIEW api.datasets AS FROM main.datasets;
CREATE VIEW api.supplementary AS FROM main.supplementary;
CREATE VIEW api.grants AS FROM main.grants;
CREATE VIEW api.software AS FROM main.software;
CREATE VIEW api.models AS FROM main.models;

-- The next three add their linked resources as parallel lists: ids, names, abbreviations.

CREATE VIEW api.publications AS
WITH linked AS (
    SELECT l.row_id,
           list(r.resource_id ORDER BY r.row_id) AS resource_ids,
           list(r.resource_name ORDER BY r.row_id) AS resource_name,
           list(r.abbreviation ORDER BY r.row_id) AS abbreviation
    FROM main.publication_resources l JOIN main.resources r ON r.row_id = l.resource_row_id
    GROUP BY l.row_id
)
SELECT t.*, coalesce(resource_ids, []) AS resource_ids, coalesce(resource_name, []) AS resource_name,
       coalesce(abbreviation, []) AS abbreviation
FROM main.publications t LEFT JOIN linked USING (row_id);

CREATE VIEW api.code_repos AS
WITH linked AS (
    SELECT l.row_id,
           list(r.resource_id ORDER BY r.row_id) AS resource_ids,
           list(r.resource_name ORDER BY r.row_id) AS resource_name,
           list(r.abbreviation ORDER BY r.row_id) AS abbreviation
    FROM main.code_repo_resources l JOIN main.resources r ON r.row_id = l.resource_row_id
    GROUP BY l.row_id
)
SELECT t.*, coalesce(resource_ids, []) AS resource_ids, coalesce(resource_name, []) AS resource_name,
       coalesce(abbreviation, []) AS abbreviation
FROM main.code_repos t LEFT JOIN linked USING (row_id);

CREATE VIEW api.cellular_models AS
WITH linked AS (
    SELECT l.row_id,
           list(r.resource_id ORDER BY r.row_id) AS resource_ids,
           list(r.resource_name ORDER BY r.row_id) AS linked_studies
    FROM main.cellular_model_resources l JOIN main.resources r ON r.row_id = l.resource_row_id
    GROUP BY l.row_id
)
SELECT t.*, coalesce(resource_ids, []) AS resource_ids, coalesce(linked_studies, []) AS linked_studies
FROM main.cellular_models t LEFT JOIN linked USING (row_id);
