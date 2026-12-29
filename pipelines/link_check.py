"""
Stage 0 — Access URL check (no AI).

Checks every resource's Access URL and suggests replacements for dead AD Workbench
(ADDI) pages. Those pages return HTTP 200 even when the dataset is gone, so they are
checked through the service the site itself uses, which is undocumented and may change.

The report never changes the inventory. To apply it, write "yes" in the Approved
column of the rows to accept (edit Suggested URL if needed), then run::

    python -m pipelines.link_check --apply tables/hits/link_check_<ts>.tsv

Input:  inventory .tab file
Output: tables/hits/link_check_{ts}.tsv
"""
import argparse
import logging
import re
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests

from pipelines.base import PipelineStage, redact_secrets

logger = logging.getLogger(__name__)

TABLES_DIR = Path(__file__).parent.parent / "tables"
REPORT_COLUMNS = [
    "Resource Name", "Abbreviation", "Access URL", "Status", "Detail",
    "Suggested URL", "Suggested Title", "Match", "Approved", "Checked On",
]

ADDI_SITE = "https://discover.alzheimersdata.org"
ADDI_API = f"{ADDI_SITE}/dsds/api/v1/entities"
ADDI_PAGE = re.compile(
    r"^https?://discover\.alzheimersdata\.org/catalogue/(datasets|studies)/([0-9a-f-]{36})/?$", re.IGNORECASE
)
SIMILAR_TITLE = 0.75

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; link-checker)"}
TIMEOUT = 20
WORKERS = 12
PER_HOST = 4
STUDY_NUMBER = re.compile(r"\d+|[ivx]+")
PERSISTENT_HOSTS = {"doi.org", "dx.doi.org"}  # always redirect, so never "moved"
BLOCKED_CODES = {401, 403, 405, 429}
_host_slots: dict[str, threading.Semaphore] = defaultdict(lambda: threading.Semaphore(PER_HOST))


def _get(url: str, **kwargs) -> requests.Response:
    """GET with one retry on network errors, limited to PER_HOST requests at a time per site."""
    with _host_slots[urlparse(url).netloc]:
        try:
            return requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kwargs)
        except requests.RequestException as e:
            logger.debug(f"retrying {url}: {e}")
            return requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kwargs)


def check_url(url: str) -> tuple[str, str]:
    """Check one URL.

    Args:
        url: Access URL to check.

    Returns:
        (status, detail), with status one of ok, moved, broken, blocked, unclear.
    """
    if not url:
        return "broken", "no Access URL"
    addi = ADDI_PAGE.match(url)
    try:
        response = _get(f"{ADDI_API}/{addi[1].lower()}/{addi[2].lower()}" if addi else url, stream=True)
        response.close()
    except requests.RequestException as e:
        return "unclear", type(e).__name__
    code = response.status_code
    if code in (404, 410):
        return "broken", f"HTTP {code}"
    if code in BLOCKED_CODES:
        return "blocked", f"HTTP {code}"
    if code >= 400:
        return "unclear", f"HTTP {code}"
    if not addi and urlparse(url).netloc.lower() not in PERSISTENT_HOSTS and _address(response.url) != _address(url):
        return "moved", f"redirects to {response.url}"
    return "ok", f"HTTP {code}"


def _address(url: str) -> tuple[str, str, str]:
    """The parts of a URL that matter for a move: not http/https, www. or a trailing slash."""
    parts = urlparse(url)
    return parts.netloc.lower().removeprefix("www."), parts.path.rstrip("/"), parts.query


def _title(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _study_numbers(title: str) -> set[str]:
    """Standalone numbers in a normalized title: the II in "CFAS II"."""
    return {word for word in title.split() if STUDY_NUMBER.fullmatch(word)}


def fetch_addi_titles() -> dict[str, str]:
    """Titles of the datasets ADDI lists today, by page URL."""
    sitemap = _get(f"{ADDI_SITE}/sitemap.xml")
    sitemap.raise_for_status()
    ids = sorted(set(re.findall(r"/catalogue/datasets/([0-9a-f-]{36})<", sitemap.text)))

    def title(dataset_id: str) -> str:
        try:
            response = _get(f"{ADDI_API}/datasets/{dataset_id}")
            return response.json().get("name", "") if response.ok else ""
        except (requests.RequestException, ValueError) as e:
            logger.warning(f"no title for ADDI dataset {dataset_id}: {e}")
            return ""

    with ThreadPoolExecutor(WORKERS) as pool:
        titles = dict(zip(ids, pool.map(title, ids)))
    logger.info(f"Loaded {sum(map(bool, titles.values()))} of {len(ids)} ADDI dataset titles")
    return {f"{ADDI_SITE}/catalogue/datasets/{i}": name for i, name in titles.items() if name}


def suggest(name: str, titles: dict[str, str]) -> tuple[str, str, str]:
    """Find the listed dataset whose title best matches a resource name.

    Args:
        name: Resource Name from the inventory.
        titles: Page URL to title, from fetch_addi_titles().

    Returns:
        (url, title, match), all empty when nothing is close enough.
    """
    wanted = _title(name)
    exact = [url for url, title in titles.items() if _title(title) == wanted]
    if len(exact) == 1:
        return exact[0], titles[exact[0]], "same title"
    # "CFAS II" is 96% similar to "CFAS", so a number in the name must be in the title too.
    scores = [
        (SequenceMatcher(None, wanted, _title(title)).ratio(), url) for url, title in titles.items()
        if _study_numbers(wanted) <= _study_numbers(_title(title))
    ]
    score, url = max(scores, default=(0, ""))
    if score < SIMILAR_TITLE:
        return "", "", ""
    return url, titles[url], f"similar title ({score:.2f})"


class LinkCheckStage(PipelineStage):
    def run(self, input_path: Path, output_path: Path, *, log_file: Path | None = None) -> Path:
        args = {k: v for k, v in locals().items() if k not in ("self", "input_path", "output_path")}
        logger.info(f"run called with input_path={input_path}, output_path={output_path}, args={redact_secrets(args)}")
        inventory = pd.read_csv(input_path, sep="\t", dtype=str).fillna("")
        logger.info(f"Loaded {len(inventory)} rows from {input_path.name}")

        report = inventory[["Resource Name", "Abbreviation", "Access URL"]].copy()
        report["Access URL"] = report["Access URL"].str.strip()
        urls = report["Access URL"].unique()
        with ThreadPoolExecutor(WORKERS) as pool:
            checked = dict(zip(urls, pool.map(check_url, urls)))
        report["Status"] = report["Access URL"].map(lambda u: checked[u][0])
        report["Detail"] = report["Access URL"].map(lambda u: checked[u][1])

        dead_addi = (report["Status"] == "broken") & report["Access URL"].str.match(ADDI_PAGE)
        titles = {}
        if dead_addi.any():
            try:
                titles = fetch_addi_titles()
            except requests.RequestException as e:
                logger.error(f"Could not load ADDI titles, so no suggestions: {e}", exc_info=True)
        for i, row in report.iterrows():
            found = suggest(row["Resource Name"], titles) if dead_addi[i] else ("", "", "")
            report.loc[i, ["Suggested URL", "Suggested Title", "Match"]] = found
        report["Approved"] = ""
        report["Checked On"] = date.today().isoformat()

        output_path.parent.mkdir(parents=True, exist_ok=True)
        report[REPORT_COLUMNS].to_csv(output_path, sep="\t", index=False)
        logger.info(f"Link status: {report['Status'].value_counts().to_dict()}")
        logger.info(f"Wrote {len(report)} rows → {output_path.name}")
        return output_path


def apply_report(report_path: Path, inventory_path: Path) -> int:
    """Replace the approved URLs in the inventory, leaving every other byte as it was.

    Args:
        report_path: Reviewed link_check report.
        inventory_path: Inventory .tab file, edited in place.

    Returns:
        Number of resources updated.

    Raises:
        ValueError: If an approved row is incomplete or no longer matches the inventory.
    """
    report = pd.read_csv(report_path, sep="\t", dtype=str).fillna("")
    approved = report[report["Approved"].str.strip().str.lower() == "yes"]
    lines = inventory_path.read_bytes().decode("utf-8").split("\n")
    header = lines[0].rstrip("\r").split("\t")
    name_col, access_col, alt_col = (header.index(c) for c in ("Resource Name", "Access URL", "Alternative URLs"))
    # Lines are edited as text, not re-saved through pandas, so the diff shows only the URLs.
    names = pd.read_csv(inventory_path, sep="\t", dtype=str).fillna("")["Resource Name"].tolist()
    if len(names) != len([line for line in lines[1:] if line]):
        raise ValueError(f"{inventory_path.name} has a row spanning several lines")

    for _, row in approved.iterrows():
        name, old, new = row["Resource Name"], row["Access URL"], row["Suggested URL"].strip()
        if not old or not re.match(r"https?://\S+$", new):
            raise ValueError(f"{name}: needs both an old URL and a valid Suggested URL")
        matches = [i for i, n in enumerate(names, start=1) if n == name]
        if len(matches) != 1:
            raise ValueError(f"{name}: found {len(matches)} times in the inventory")
        cells = lines[matches[0]].split("\t")
        if len(cells) != len(header) or cells[access_col].strip() != old:
            raise ValueError(f"{name}: Access URL has changed since the report was made")
        cells[access_col] = new
        cells[alt_col] = re.sub(re.escape(old) + r"(?=['\"‘’“”,\]\s]|$)", lambda _: new, cells[alt_col])
        lines[matches[0]] = "\t".join(cells)
        logger.debug(f"{cells[name_col]}: {old} → {new}")

    inventory_path.write_bytes("\n".join(lines).encode("utf-8"))
    logger.info(f"Updated {len(approved)} Access URLs in {inventory_path.name}")
    return len(approved)


def main() -> None:
    """Check the inventory's links, or apply a reviewed report."""
    parser = argparse.ArgumentParser(description="Check Access URLs in the resource inventory")
    parser.add_argument("--inventory", type=Path, help="Inventory file (default: latest in tables/)")
    parser.add_argument("--output", type=Path, help="Report path (default: tables/hits/link_check_<ts>.tsv)")
    parser.add_argument("--apply", type=Path, metavar="REPORT", help="Apply the rows marked yes in a report")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

    inventory = args.inventory or max(TABLES_DIR.glob("resources-inventory-*"), key=lambda p: p.stat().st_mtime)
    if args.apply:
        apply_report(args.apply, inventory)
    else:
        stamp = pd.Timestamp.now().strftime("%Y%m%d_%H%M%S")
        LinkCheckStage().run(inventory, args.output or TABLES_DIR / "hits" / f"link_check_{stamp}.tsv")


if __name__ == "__main__":
    main()
