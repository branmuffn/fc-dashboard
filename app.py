"""Support Ledger Reconciliation Dashboard (Streamlit UI).

Parsing, business rules and reconciliation live in ledger.py.
"""
import pandas as pd
import streamlit as st

import ledger as lg
from ledger import plural

# ==========================================
# PHASE 1: CONFIGURATION
# ==========================================
st.set_page_config(page_title="FC Support Dashboard", layout="wide")

REFERENCE_DATE_TEXT = lg.REFERENCE_DATE.strftime("%Y-%m-%d")


# ==========================================
# PHASE 2: LOAD AND CLEAN
# ==========================================
@st.cache_data
def load_data(path: str):
    # Keep raw copies for the Appendix
    raw_pledges, raw_gifts = lg.read_workbook(path)
    return lg.clean_pledges(raw_pledges), lg.clean_gifts(raw_gifts), raw_pledges, raw_gifts


# ==========================================
# PHASE 3: LEDGER RECONCILIATION
# ==========================================
df_pledges, df_gifts, raw_pledges, raw_gifts = load_data(str(lg.ORIGINAL_DATA_PATH))
result = lg.reconcile(df_pledges, df_gifts)
df, orphaned, unparseable_gifts = result.ledger, result.orphaned_gifts, result.unparseable_gifts
summary = lg.summarize(result, gift_rows=len(df_gifts))

# ==========================================
# PHASE 4: UI DASHBOARD
# ==========================================
DATE_FORMAT = "MMM D, YYYY"

# Plain column names and formats, used by every table except the raw Appendix files.
COLUMNS = {
    "pledge_id": st.column_config.TextColumn("Pledge"),
    "gift_id": st.column_config.TextColumn("Gift"),
    "donor_name": st.column_config.TextColumn("Donor"),
    "ledger_status": st.column_config.TextColumn("Result"),
    "status": st.column_config.TextColumn("Status in system"),
    "monthly_usd": st.column_config.NumberColumn("Per month (USD)", format="$%.2f"),
    "days_since_gift": st.column_config.NumberColumn("Days since last gift", format="%d"),
    "latest_gift_date": st.column_config.DateColumn("Last gift", format=DATE_FORMAT),
    "clean_end_date": st.column_config.DateColumn("End date", format=DATE_FORMAT),
    "frequency": st.column_config.TextColumn("Frequency"),
    "currency": st.column_config.TextColumn("Currency"),
    "amount": st.column_config.TextColumn("Amount as entered"),
    "start_date": st.column_config.TextColumn("Start date as entered"),
    "date": st.column_config.TextColumn("Date as entered"),
}


def show_table(frame: pd.DataFrame, columns: list[str]) -> None:
    """Show the chosen columns, in this order, with their plain names and formats."""
    st.dataframe(
        frame[columns],
        column_config={name: COLUMNS[name] for name in columns},
        width="stretch",
        hide_index=True,
    )


# TIER 1: EXECUTIVE HEADER & KPIS
st.title("📊 Support Ledger Reconciliation Dashboard")
st.markdown(
    "Reconciling stated pledges against actual gift history. "
    f"**All figures as of {REFERENCE_DATE_TEXT}, in USD.**"
)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Committed monthly support", lg.format_usd(summary.total_support, cents=False))
col2.metric("Goal progress", f"{summary.percent_goal:.0f}%")
col2.progress(summary.goal_fraction, text=lg.goal_progress_text(summary))
col3.metric("Pledges counted", f"{summary.included} of {summary.pledge_rows}")
col4.metric(
    "Support lost per month",
    lg.format_usd(summary.lost_value, cents=False),
    help="Lapsed, paused and past-end pledges. Unparseable pledges are not in this number: their value is unknown.",
)

st.divider()

# TIER 2: WHERE THE PLEDGES WENT
st.write(f"### 🚨 Where the {summary.pledge_rows} pledges went")
goal_text = lg.format_usd(lg.GOAL_MONTHLY_USD, cents=False)
if summary.total_support < lg.GOAL_MONTHLY_USD:
    lead = f"**Why aren't we hitting the {goal_text} goal?**"
else:
    lead = f"**The {goal_text} goal is met, but support is still leaking.**"
st.markdown(
    f"{lead} Many pledges marked 'active' in the system have stopped giving, so each pledge "
    "is judged by its actual gift history, not its system status, and counted once."
)
st.dataframe(
    lg.outcome_table(summary),
    column_config={
        "Result": st.column_config.TextColumn("Result"),
        "Pledges": st.column_config.NumberColumn("Pledges", format="%d"),
        "Per month (USD)": st.column_config.TextColumn("Per month (USD)"),
    },
    width="stretch",
    hide_index=True,
)
st.caption(
    f"**{lg.STATUS_LAPSED}:** {lg.lapse_rule_text()} "
    f"**{lg.STATUS_UNPARSEABLE}:** {lg.UNPARSEABLE_MEANING}, so the value is unknown."
)
st.markdown(lg.gift_checks_sentence(summary))

# TIER 3: DRILL-DOWN INVESTIGATION VIEWS
st.write("### 🔬 Investigate Anomalies")
st.markdown("Expand the sections below to see the exact rows behind each result.")

with st.expander(f"View {plural(summary.included, 'Included Pledge')} (counted toward support)"):
    st.markdown("These pledges are readable, have not passed their end date, are not paused, and have a recent gift for their frequency.")
    show_table(df[df["is_included"]], ["pledge_id", "donor_name", "monthly_usd", "frequency", "days_since_gift", "amount", "currency"])

with st.expander(f"View {plural(summary.lapsed, 'Lapsed Pledge')} (No Recent Gift)"):
    st.markdown(
        "These pledges are marked active in the system, but have no recent gift for their frequency. "
        f"The rule: {lg.lapse_rule_text()}"
    )
    show_table(df[df["is_lapsed"]], ["pledge_id", "donor_name", "monthly_usd", "frequency", "latest_gift_date", "days_since_gift", "status"])

with st.expander(f"View {plural(summary.past_end, 'Pledge')} Past End Date"):
    st.markdown(f"These pledges have an end date before the {REFERENCE_DATE_TEXT} reference date.")
    show_table(df[df["is_past_end"]], ["pledge_id", "donor_name", "monthly_usd", "clean_end_date", "status"])

with st.expander(f"View {plural(summary.paused, 'Paused Pledge')}"):
    st.markdown("These pledges are marked paused in the system.")
    show_table(df[df["is_paused"]], ["pledge_id", "donor_name", "monthly_usd", "status"])

with st.expander(f"View {plural(summary.unparseable, 'Unparseable Pledge')}"):
    st.markdown(f"Unparseable means {lg.UNPARSEABLE_MEANING}, so the monthly value of these pledges is unknown.")
    show_table(df[df["is_unparseable"]], ["pledge_id", "donor_name", "amount", "currency", "frequency", "start_date", "status"])

with st.expander(
    f"View {plural(summary.unparseable_gifts, 'Unparseable Gift')} & {plural(summary.orphaned_gifts, 'Orphaned Gift')}"
):
    st.markdown(f"**Unparseable gifts** ({lg.UNPARSEABLE_GIFT_MEANING})")
    show_table(unparseable_gifts, ["gift_id", "pledge_id", "amount", "date"])
    st.markdown(f"**Orphaned gifts** ({lg.ORPHANED_MEANING})")
    show_table(orphaned, ["gift_id", "pledge_id", "amount", "date"])

st.divider()

# TIER 4: MAIN LEDGER EXPLORER
st.write("### 🔍 Complete Audited Ledger")
st.markdown(
    f"The master table of all {summary.pledge_rows} pledges. **Result** is the outcome of this audit; "
    "**Status in system** is what the system says, which is often out of date."
)
# An unparseable pledge has no usable monthly value, so show it blank (as "Unknown" above).
ledger_view = df.assign(monthly_usd=df["monthly_usd"].where(~df["is_unparseable"]))
show_table(
    ledger_view,
    ["pledge_id", "donor_name", "ledger_status", "monthly_usd", "frequency", "days_since_gift", "status", "amount", "currency"],
)

st.divider()

# TIER 5: APPENDIX
st.write("### 📎 Appendix: Source Files & Methodology")
st.markdown(
    "Reference the raw data exactly as it was imported prior to formatting and reconciliation. "
    f"Rows in the file: {summary.pledge_rows} in {lg.PLEDGES_SHEET}, {summary.gift_rows} in {lg.GIFTS_SHEET}."
)
with st.expander(f"Raw {lg.PLEDGES_SHEET} File"):
    st.dataframe(raw_pledges, width="stretch", hide_index=True)
with st.expander(f"Raw {lg.GIFTS_SHEET} File"):
    st.dataframe(raw_gifts, width="stretch", hide_index=True)
with st.expander("Business Rules & Exchange Rates Applied"):
    st.markdown(lg.methodology_markdown())
