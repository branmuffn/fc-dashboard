"""Runs the whole dashboard headless with Streamlit's AppTest and checks what a visitor sees.

Skipped when Streamlit is not installed (pip install -r requirements-dev.txt).
"""
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


@pytest.fixture(scope="module")
def app():
    at = AppTest.from_file("../app.py").run(timeout=60)
    assert not at.exception
    return at


def test_top_numbers_say_the_answer(app):
    metrics = {m.label: m.value for m in app.metric}
    assert metrics == {
        "Committed monthly support": "$5,382",
        "Goal progress": "72%",
        "Pledges counted": "24 of 50",
        "Support lost per month": "$3,602",
    }


def test_where_the_pledges_went_table_comes_before_the_details(app):
    headings = [m.value for m in app.markdown if m.value.startswith("### ")]
    assert any("Where the 50 pledges went" in h for h in headings)
    assert not any("Ledger Audit Results" in h for h in headings)
