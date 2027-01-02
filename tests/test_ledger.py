"""Tests for the parsing rules (C_Rules) and the reconciliation guarantees.

Run: pip install -r requirements-dev.txt && pytest
"""
import math

import pandas as pd
import pytest

import ledger as lg


@pytest.mark.parametrize("raw", ["$1,200.00", "1200.00", "1,200", "1.200,00"])
def test_amounts_in_every_listed_format_read_as_1200(raw):
    assert lg.parse_amount(raw) == 1200


@pytest.mark.parametrize("raw", ["(200.00)", "-200", "", None, "abc"])
def test_negative_blank_and_text_amounts_are_unparseable(raw):
    assert math.isnan(lg.parse_amount(raw))
    for odd in ("$-200", "$(200.00)", "-$200", "10-20", "200-", "$200 -"):
        assert math.isnan(lg.parse_amount(odd)), odd


@pytest.mark.parametrize("raw", ["2026-09-01", "09/01/26", "September 1, 2026", "01-09-2026", "09/01/2026"])
def test_dates_in_listed_formats(raw):
    # all five formats C_Rules lists for 1 September 2026
    assert lg.parse_date(raw) == pd.Timestamp("2026-09-01")


@pytest.mark.parametrize("raw, expected", [("10-06-2026", "2026-06-10"), ("04-02-2026", "2026-02-04"),
                                           ("20-04-2026", "2026-04-20"), ("06/10/2026", "2026-06-10")])
def test_dashes_are_day_first_and_slashes_month_first(raw, expected):
    assert lg.parse_date(raw) == pd.Timestamp(expected)


@pytest.mark.parametrize("raw", ["31/02/2025", "31-02-2025"])
def test_impossible_date_is_unparseable(raw):
    assert pd.isna(lg.parse_date(raw))
    assert pd.isna(lg.parse_date(45000))


def test_no_gift_is_dated_after_the_reference_date():
    # a misread day-first date (10-06-2026 read as 6 October) showed up as a gift
    # from the future: "days since gift" was -35 and -67 for two pledges
    _, raw_gifts = lg.read_workbook(lg.ORIGINAL_DATA_PATH)
    dates = lg.clean_gifts(raw_gifts)["clean_date"].dropna()
    assert (dates <= lg.REFERENCE_DATE).all()


def test_frequency_is_case_insensitive():
    assert lg.monthly_usd(300, "usd", "  Quarterly ") == pytest.approx(100)


def test_currency_conversion():
    assert lg.monthly_usd(100, "GBP", "monthly") == pytest.approx(127)


def test_unknown_currency_is_never_a_zero_dollar_pledge():
    assert math.isnan(lg.monthly_usd(100, "XYZ", "monthly"))
    assert math.isnan(lg.monthly_usd(100, None, "monthly"))


@pytest.mark.parametrize(
    "freq,ok_days,lapsed_days",
    [("monthly", 90, 91), ("quarterly", 150, 151), ("semiannual", 240, 241), ("annual", 400, 401), ("one-time", 365, 366)],
)
def test_lapse_windows(freq, ok_days, lapsed_days):
    assert not lg.is_lapsed(freq, ok_days)
    assert lg.is_lapsed(freq, lapsed_days)


def test_no_gift_at_all_is_lapsed():
    assert lg.is_lapsed("monthly", float("nan"))


def test_every_row_is_accounted_for():
    """C_Rules: every row in both sheets is counted or listed; no row disappears."""
    raw_pledges, raw_gifts = lg.read_workbook(lg.ORIGINAL_DATA_PATH)
    result = lg.reconcile(lg.clean_pledges(raw_pledges), lg.clean_gifts(raw_gifts))
    s = lg.summarize(result, gift_rows=len(raw_gifts))
    assert s.included + s.lapsed + s.paused + s.past_end + s.unparseable == s.pledge_rows == len(raw_pledges)
    assert s.total_support > 0
    # The gifts too: one that fits no pledge, or can't be read, stands in its list (the sample has both)
    gifts = lg.clean_gifts(raw_gifts)
    assert set(result.orphaned_gifts["gift_id"]) == set(gifts.loc[~gifts["pledge_id"].isin(raw_pledges["pledge_id"]), "gift_id"]) != set()
    odd = gifts["clean_amount"].isna() | gifts["clean_date"].isna()
    assert set(result.unparseable_gifts["gift_id"]) == set(gifts.loc[odd, "gift_id"]) != set()


def _one(pledge=(), gift=()):
    """One made-up monthly pledge with one gift of 10 days before the report date; change what the test is about."""
    day = lg.REFERENCE_DATE - pd.Timedelta(days=10)
    raw_p, raw_g = lg.read_workbook(lg.ORIGINAL_DATA_PATH)
    ok = lg.reconcile(lg.clean_pledges(raw_p), lg.clean_gifts(raw_g)).ledger
    first = ok[ok["is_included"] & ok["clean_end_date"].isna()].iloc[0]["pledge_id"]
    p, g = raw_p[raw_p["pledge_id"] == first].head(1).astype(object), raw_g.head(1).astype(object)
    p["frequency"] = "monthly"
    g["pledge_id"], g["amount"], g["date"] = first, "50", day.strftime("%Y-%m-%d")
    for k, v in dict(pledge).items():
        p[k] = v
    for k, v in dict(gift).items():
        g[k] = v
    result = lg.reconcile(lg.clean_pledges(p), lg.clean_gifts(g))
    return result.ledger.iloc[0], result


def test_a_gift_nobody_can_read_is_no_recent_gift():
    assert _one()[0]["is_included"]
    row, result = _one(gift={"amount": "a few"})
    assert row["is_lapsed"] and len(result.unparseable_gifts) == 1


def test_a_gift_after_the_report_date_is_listed_and_proves_nothing():
    row, result = _one(gift={"date": (lg.REFERENCE_DATE + pd.Timedelta(days=487)).strftime("%Y-%m-%d")})
    assert row["is_lapsed"] and len(result.unparseable_gifts) == 1


def test_an_end_date_on_the_report_date_still_counts_and_past_end_comes_before_paused():
    on, before = (lg.REFERENCE_DATE - pd.Timedelta(days=n) for n in (0, 1))
    assert _one({"end_date": on.strftime("%Y-%m-%d")})[0]["is_included"]
    row = _one({"end_date": before.strftime("%Y-%m-%d"), "status": "Paused"})[0]
    assert row["is_past_end"] and not row["is_paused"] and row["ledger_status"] == lg.STATUS_PAST_END
    assert _one({"status": "Paused"})[0]["ledger_status"] == lg.STATUS_PAUSED


def test_the_rules_are_written_out():
    text = lg.methodology_markdown()
    assert lg.REFERENCE_DATE.strftime("%Y-%m-%d") in text and text.count("\n- ") >= 3


# ---------- Summary numbers and plain-words helpers shown on the dashboard ----------
def _sample_summary() -> lg.Summary:
    raw_pledges, raw_gifts = lg.read_workbook(lg.ORIGINAL_DATA_PATH)
    result = lg.reconcile(lg.clean_pledges(raw_pledges), lg.clean_gifts(raw_gifts))
    return lg.summarize(result, gift_rows=len(raw_gifts))


def _summary(**overrides) -> lg.Summary:
    values = dict(pledge_rows=10, gift_rows=20, included=4, lapsed=3, paused=1, past_end=1, unparseable=1,
                  unparseable_gifts=1, orphaned_gifts=2, total_support=6000.0, lapsed_value=300.0,
                  paused_value=50.0, past_end_value=25.0, goal=7500)
    values.update(overrides)
    return lg.Summary(**values)


def test_top_numbers_from_the_sample_data():
    s = _sample_summary()
    assert lg.format_usd(s.total_support, cents=False) == "$5,382"
    assert lg.goal_progress_text(s) == "72% of $7,500 goal, $2,118 short"
    assert (s.included, s.pledge_rows) == (24, 50)
    assert lg.format_usd(s.lost_value, cents=False) == "$3,602"


def test_gap_and_progress_when_goal_is_met():
    s = _summary(total_support=8000.0)
    assert s.gap_to_goal == 0
    assert s.goal_fraction == 1.0
    assert lg.goal_progress_text(s) == "107% of $7,500 goal, goal met"


def test_lost_value_leaves_out_unparseable():
    assert _summary().lost_value == pytest.approx(375.0)


def test_outcome_rows_add_up_to_every_pledge():
    s = _sample_summary()
    rows = lg.outcome_rows(s)
    assert [r[0] for r in rows] == ["Included", "Lapsed", "Paused", "Past end date", "Unparseable", "Total"]
    assert sum(count for _, count, _ in rows[:-1]) == rows[-1][1] == s.pledge_rows
    known = [value for _, _, value in rows[:-1] if value is not None]
    assert rows[-1][2] == pytest.approx(sum(known))


def test_unparseable_shows_unknown_not_zero():
    table = lg.outcome_table(_summary())
    by_result = dict(zip(table["Result"], table["Per month (USD)"]))
    assert by_result["Unparseable"] == "Unknown"
    assert by_result["Lapsed"] == "$300.00"
    assert by_result["Total"] == "At least $6,375.00"
    no_unparseable = lg.outcome_table(_summary(unparseable=0, included=5))
    assert dict(zip(no_unparseable["Result"], no_unparseable["Per month (USD)"]))["Total"] == "$6,375.00"


def test_lapse_rule_text_follows_the_constants():
    text = lg.lapse_rule_text()
    assert text.startswith("No gift in the last 90 days for monthly pledges, 150 for quarterly")
    for freq, days in lg.LAPSE_THRESHOLD_DAYS.items():
        assert f"{days} " in text and freq in text


def test_gift_checks_sentence_uses_plain_words_and_plurals():
    text = lg.gift_checks_sentence(_summary(unparseable_gifts=2, orphaned_gifts=1))
    assert "2 gift rows were unparseable" in text
    assert "1 orphaned gift was found" in text
    assert lg.ORPHANED_MEANING in text


def test_european_thousands_without_cents():
    assert lg.parse_amount("1.200") == 1200
    assert lg.parse_amount("$1.200.000") == 1_200_000
    assert lg.parse_amount("1200.00") == 1200
    assert lg.parse_amount("1.5") == 1.5
    assert lg.parse_amount("0.125") == 0.125


def test_an_end_date_nobody_can_read_is_unparseable_not_running():
    raw_pledges, raw_gifts = lg.read_workbook(lg.ORIGINAL_DATA_PATH)
    gifts = lg.clean_gifts(raw_gifts)
    before = lg.reconcile(lg.clean_pledges(raw_pledges), gifts).ledger
    row = before.index[(before["ledger_status"] == lg.STATUS_INCLUDED) & before["end_date"].isna()][0]
    pledge = before.loc[row, "pledge_id"]
    raw_pledges["end_date"] = raw_pledges["end_date"].astype(object)
    raw_pledges.loc[raw_pledges["pledge_id"] == pledge, "end_date"] = "31/02/2025"
    after = lg.reconcile(lg.clean_pledges(raw_pledges), gifts).ledger
    assert after.loc[after["pledge_id"] == pledge, "ledger_status"].tolist() == [lg.STATUS_UNPARSEABLE]
    assert (after["ledger_status"] != before["ledger_status"]).sum() == 1  # empty end dates stay as they were


@pytest.mark.parametrize("raw", ["0", "$0.00", "0,00", 0, "1e3", "10 or 20", "1O0"])
def test_zero_and_letters_between_digits_are_no_amount(raw):
    assert math.isnan(lg.parse_amount(raw))
    assert lg.parse_amount("USD 25.50") == 25.5 and lg.parse_amount("25 EUR") == 25


@pytest.mark.parametrize("word, listed", [("Cancelled", True), ("pausd", True), (" Active ", False), (None, False), (float("nan"), False)])
def test_a_status_nobody_knows_is_listed_not_counted(word, listed):
    row = _one({"status": word})[0]
    assert bool(row["is_unparseable"]) is listed and bool(row["is_included"]) is not listed


def test_a_gift_of_zero_keeps_no_pledge_alive():
    assert _one(gift={"amount": "0"})[0]["is_lapsed"]
