"""Tests for the link_check stage. No network access."""
import io

import pandas as pd
import pytest
import requests

from pipelines import link_check
from pipelines.link_check import LinkCheckStage, apply_report, check_url, suggest

OLD = f"{link_check.ADDI_SITE}/catalogue/datasets/00000000-0000-0000-0000-000000000001"
NEW = f"{link_check.ADDI_SITE}/catalogue/datasets/00000000-0000-0000-0000-000000000002"
INVENTORY = (
    "Resource Name\tAccess URL\tAlternative URLs\tAbbreviation\n"
    f"Study é\t{OLD}\t['{OLD}', 'https://x.org/']\tA\n"
    f"\"Quoted \"\"B\"\" study\"\t{OLD}\t\tB\n"
    "Other\thttps://x.org/\t\tC\n"
)


def fake_get(monkeypatch, code=200, final_url=None):
    seen = []

    def get(url, **_):
        seen.append(url)
        response = requests.Response()
        response.status_code, response.url = code, final_url or url
        response.raw = io.BytesIO()
        return response

    monkeypatch.setattr(link_check, "_get", get)
    return seen


@pytest.mark.parametrize("code,status", [(200, "ok"), (404, "broken"), (410, "broken"), (403, "blocked"), (500, "unclear")])
def test_status_codes(monkeypatch, code, status):
    fake_get(monkeypatch, code)
    assert check_url("https://x.org/a")[0] == status


def test_addi_pages_are_checked_through_the_data_service(monkeypatch):
    seen = fake_get(monkeypatch, 404)
    assert check_url(OLD)[0] == "broken"
    assert seen == [f"{link_check.ADDI_API}/datasets/{OLD[-36:]}"]


def test_moved_ignores_scheme_www_and_slash(monkeypatch):
    fake_get(monkeypatch, final_url="https://www.x.org/a/")
    assert check_url("http://x.org/a")[0] == "ok"
    fake_get(monkeypatch, final_url="https://x.org/")
    assert check_url("https://x.org/a")[0] == "moved"


def test_doi_redirects_are_not_moves(monkeypatch):
    fake_get(monkeypatch, final_url="https://publisher.org/article")
    assert check_url("https://doi.org/10.1/abc")[0] == "ok"


def test_network_error_is_unclear(monkeypatch):
    def fail(url, **_):
        raise requests.ConnectTimeout()

    monkeypatch.setattr(link_check, "_get", fail)
    assert check_url("https://x.org") == ("unclear", "ConnectTimeout")


def test_suggest():
    titles = {"u1": "The SleepQuest Data set", "u2": "CFAS II", "u3": "CFAS"}
    assert suggest("cfas-ii", titles) == ("u2", "CFAS II", "same title")
    assert suggest("The SleepQuest Dataset", titles)[2].startswith("similar title")
    assert suggest("Something else entirely", titles) == ("", "", "")
    assert suggest("Anything", {}) == ("", "", "")


def test_suggest_never_crosses_study_numbers():
    first, second = "Cognitive Function and Ageing Study", "Cognitive Function in Ageing Study II (CFAS II)"
    name = "Cognitive Function and Ageing Study II"
    assert suggest(name, {"u1": first}) == ("", "", "")
    assert suggest(name, {"u1": first, "u2": second})[0] == "u2"


def test_run_suggests_only_for_dead_addi_pages(monkeypatch, tmp_path):
    (tmp_path / "inv.tab").write_text(INVENTORY, encoding="utf-8")
    monkeypatch.setattr(link_check, "check_url", lambda u: ("broken", "HTTP 404"))
    monkeypatch.setattr(link_check, "fetch_addi_titles", lambda: {NEW: "Study é"})
    out = LinkCheckStage().run(tmp_path / "inv.tab", tmp_path / "hits" / "r.tsv")
    report = pd.read_csv(out, sep="\t", dtype=str).fillna("")
    assert list(report.columns) == link_check.REPORT_COLUMNS
    assert report["Suggested URL"].tolist() == [NEW, "", ""]
    assert set(report["Approved"]) == {""}


def write_report(path, **changes):
    row = {"Resource Name": "Study é", "Access URL": OLD, "Suggested URL": NEW, "Approved": "yes"} | changes
    pd.DataFrame([row]).to_csv(path, sep="\t", index=False)
    return path


def test_apply_changes_only_the_approved_row(tmp_path):
    inv = tmp_path / "inv.tab"
    inv.write_bytes(INVENTORY.encode())
    assert apply_report(write_report(tmp_path / "r.tsv"), inv) == 1
    lines = INVENTORY.split("\n")
    lines[1] = lines[1].replace(OLD, NEW)
    assert inv.read_bytes() == "\n".join(lines).encode()


def test_apply_finds_quoted_names(tmp_path):
    inv = tmp_path / "inv.tab"
    inv.write_bytes(INVENTORY.encode())
    apply_report(write_report(tmp_path / "r.tsv", **{"Resource Name": 'Quoted "B" study'}), inv)
    assert inv.read_text(encoding="utf-8").count(NEW) == 1


@pytest.mark.parametrize("changes", [
    {"Suggested URL": ""}, {"Suggested URL": "not a url"}, {"Resource Name": "Missing"}, {"Access URL": "https://changed.org"},
])
def test_apply_refuses_bad_rows_and_changes_nothing(tmp_path, changes):
    inv = tmp_path / "inv.tab"
    inv.write_bytes(INVENTORY.encode())
    with pytest.raises(ValueError):
        apply_report(write_report(tmp_path / "r.tsv", **changes), inv)
    assert inv.read_bytes() == INVENTORY.encode()


def test_unapproved_rows_are_ignored(tmp_path):
    inv = tmp_path / "inv.tab"
    inv.write_bytes(INVENTORY.encode())
    assert apply_report(write_report(tmp_path / "r.tsv", Approved=""), inv) == 0
    assert inv.read_bytes() == INVENTORY.encode()
