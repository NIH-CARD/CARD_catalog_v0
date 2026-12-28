#!/usr/bin/env bash
# Copy the latest TSV files from tables/ into web/public/data/ so the React
# dev server can serve them from /data/*.tsv. Re-run after the pipeline emits
# new outputs.
set -euo pipefail

cd "$(dirname "$0")/.."

FINAL_DIR="../tables/final"
TABLES_DIR="../tables"
DST_DIR="public/data"

mkdir -p "$DST_DIR"

# Newest path on stdin by the date in its filename (x_20260903_142027.tsv or
# x-Jun_8_2026.tab). Not by mtime: a fresh git checkout gives every file the same
# one. api/build_db.py applies the same rule.
newest_by_name() {
  awk '
    {
      name = $0; sub(/.*\//, "", name); key = ""
      if (match(name, /[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9](_[0-9][0-9][0-9][0-9][0-9][0-9])?/)) {
        key = substr(name, RSTART, RLENGTH)
      } else if (match(name, /[A-Z][a-z][a-z]_[0-9][0-9]?_[0-9][0-9][0-9][0-9]/)) {
        split(substr(name, RSTART, RLENGTH), d, "_")
        month = (index("JanFebMarAprMayJunJulAugSepOctNovDec", d[1]) + 2) / 3
        key = sprintf("%04d%02d%02d", d[3], month, d[2])
      }
      if (key != "" && key > best) { best = key; path = $0 }
    }
    END { if (path != "") print path }'
}

# (source_pattern, dst_name, search_dir)
copy_latest() {
  local pattern="$1"
  local dst="$2"
  local src_dir="$3"
  local latest
  latest=$(ls "$src_dir"/$pattern 2>/dev/null | newest_by_name || true)
  if [[ -z "$latest" ]]; then
    echo "WARN: no $pattern in $src_dir — skipping $dst" >&2
    return
  fi
  cp "$latest" "$DST_DIR/$dst"
  echo "  $latest -> $DST_DIR/$dst"
}

echo "Syncing pipeline outputs → $DST_DIR/"
copy_latest "misc_publications_*.tsv"          publications.tsv         "$FINAL_DIR"
copy_latest "gits_to_reannotate_completed_*.tsv" code_repos.tsv         "$FINAL_DIR"
copy_latest "pub_datasets_*.tsv"               pub_datasets.tsv         "$FINAL_DIR"
copy_latest "pub_supplementary_*.tsv"          pub_supplementary.tsv    "$FINAL_DIR"
copy_latest "pub_grants_*.tsv"                 pub_grants.tsv           "$FINAL_DIR"
copy_latest "pub_software_*.tsv"               pub_software.tsv         "$FINAL_DIR"
copy_latest "pub_models_*.tsv"                 pub_models.tsv           "$FINAL_DIR"
copy_latest "scilite_annotations_*.tsv"        scilite_annotations.tsv  "$FINAL_DIR"

# Resources inventory & iNDI live at the tables/ root, not in final/
copy_latest "resources-inventory-*"            resources.tsv            "$TABLES_DIR"
copy_latest "cellular_models_*.tsv"             cellular_models.tsv      "$FINAL_DIR"

# FAIR compliance log lives in tables/hits/
HITS_DIR="../tables/hits"
copy_latest "fair_compliance_log_*.tsv"        fair_compliance.tsv      "$HITS_DIR"

# Synonym tables for harmonized filter chips (static, not timestamped)
for f in modality_synonyms.json disease_synonyms.json; do
  if [[ -f "$TABLES_DIR/$f" ]]; then
    cp "$TABLES_DIR/$f" "$DST_DIR/$f"
    echo "  $TABLES_DIR/$f -> $DST_DIR/$f"
  else
    echo "WARN: $TABLES_DIR/$f not found — skipping" >&2
  fi
done

# Annotation summary (static filename, overwritten each pipeline run) - lets the
# Home page show a type breakdown without ever fetching the ~270MB SciLite table.
if [[ -f "$FINAL_DIR/annotation_summary.json" ]]; then
  cp "$FINAL_DIR/annotation_summary.json" "$DST_DIR/annotation_summary.json"
  echo "  $FINAL_DIR/annotation_summary.json -> $DST_DIR/annotation_summary.json"
else
  echo "WARN: $FINAL_DIR/annotation_summary.json not found — skipping" >&2
fi

# SciLite per-(PMC ID, Type) aggregate (static filename) - the Connections page's
# SciLite node source, so it never has to load the raw ~270MB table either.
if [[ -f "$FINAL_DIR/scilite_pmc_type_counts.tsv" ]]; then
  cp "$FINAL_DIR/scilite_pmc_type_counts.tsv" "$DST_DIR/scilite_pmc_type_counts.tsv"
  echo "  $FINAL_DIR/scilite_pmc_type_counts.tsv -> $DST_DIR/scilite_pmc_type_counts.tsv"
else
  echo "WARN: $FINAL_DIR/scilite_pmc_type_counts.tsv not found — skipping" >&2
fi

# Logos for the Home page. card_logo.png is NOT synced here - it's a web-specific
# light-color variant maintained directly in public/logos/ (see "card logo (light
# color) update"), not a mirror of ../logos/card_logo.png; syncing it would
# clobber that customization on every pipeline run.
mkdir -p public/logos
for f in ADDI.png stacked_DT.png; do
  if [[ -f "../logos/$f" ]]; then
    cp "../logos/$f" "public/logos/$f"
    echo "  ../logos/$f -> public/logos/$f"
  fi
done

# Full-catalog per-column baseline (value counts / mean+variance) for the
# Connections "Cross-Table" AI Analysis prompt - rebuilt from the TSVs just
# copied above, so it always reflects the latest pipeline output.
npx tsx scripts/build-connections-stats.mjs

echo "Done. Sizes:"
ls -lh "$DST_DIR"
