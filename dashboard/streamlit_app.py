"""Retail Sales Performance dashboard (Streamlit in Snowflake).

Reads the precomputed tables in RETAIL_SALES.ANALYTICS built by the Snowpark pipeline.
"""
import altair as alt
import streamlit as st
from snowflake.snowpark.context import get_active_session

st.set_page_config(page_title="Retail Sales Performance", layout="wide")

session = get_active_session()          # already logged in: the app runs inside Snowflake
SCHEMA = "RETAIL_SALES.ANALYTICS"


@st.cache_data(ttl=600)                 # re-query at most every 10 minutes
def load(table: str):
    return session.table(f"{SCHEMA}.{table}").to_pandas()


products = load("PRODUCT_LEADERBOARD").sort_values("REVENUE_RANK")
units_rev = load("UNITS_VS_REVENUE").sort_values("REVENUE_RANK")
regions = load("REGIONAL_SALES").sort_values("REVENUE_RANK")
region_product = load("REGION_PRODUCT_SALES")
monthly = load("MONTHLY_TREND").sort_values("YEAR_MONTH")
aov = load("AOV")

# ---------------- Header and KPIs ----------------
st.title("Retail Sales Performance")
st.caption("Jan 1 to Apr 10, 2023 · 100 synthetic transactions · "
           "Pipeline: AWS S3 → Snowpark (Python) → Snowflake")

overall = aov[aov["LEVEL"] == "Overall"].iloc[0]
k1, k2, k3, k4 = st.columns(4)
k1.metric("Total revenue", f"${overall['TOTAL_REVENUE']:,.0f}")
k2.metric("Units sold", f"{int(overall['TOTAL_UNITS']):,}")
k3.metric("Revenue per unit (AOV)", f"${overall['AOV']:,.2f}")
k4.metric("Top product", products.iloc[0]["PRODUCT"])

# ---------------- 1. Products ----------------
st.header("1. Which products bring the most revenue?")
left, right = st.columns(2)

product_bar = alt.Chart(products).mark_bar().encode(
    x=alt.X("PRODUCT:N", sort="-y", title=None),
    y=alt.Y("TOTAL_REVENUE:Q", title="Revenue ($)"),
    color=alt.Color("PRODUCT:N", legend=None),
    tooltip=["PRODUCT", alt.Tooltip("TOTAL_REVENUE:Q", format="$,.2f"), "TOTAL_UNITS"],
).properties(title="Revenue by product")
left.altair_chart(product_bar, use_container_width=True)

product_pie = alt.Chart(products).mark_arc(innerRadius=60).encode(
    theta="TOTAL_REVENUE:Q",
    color=alt.Color("PRODUCT:N", title="Product"),
    tooltip=["PRODUCT", alt.Tooltip("REVENUE_SHARE_PCT:Q", title="Share %")],
).properties(title="Share of total revenue")
right.altair_chart(product_pie, use_container_width=True)

st.subheader("Units sold vs revenue")
st.dataframe(
    units_rev[["PRODUCT", "TOTAL_UNITS", "UNITS_RANK", "TOTAL_REVENUE",
               "REVENUE_RANK", "AVG_UNIT_PRICE"]],
    hide_index=True, use_container_width=True,
)
st.caption("Units rank matches revenue rank for every product: here, volume does "
           "translate to revenue. Product A has the lowest average price per unit.")

# ---------------- 2. Monthly trends ----------------
st.header("2. Are there seasonal sales patterns?")
measure = st.radio("Show", ["Total revenue", "Average daily revenue"], horizontal=True)
y_field = "TOTAL_REVENUE" if measure == "Total revenue" else "AVG_DAILY_REVENUE"

monthly["MONTH_LABEL"] = monthly["YEAR_MONTH"] + monthly["IS_PARTIAL_MONTH"].map(
    {True: " (partial)", False: ""})

trend = alt.Chart(monthly).mark_area(opacity=0.3, line=True, point=True).encode(
    x=alt.X("MONTH_LABEL:N", sort=None, title=None),
    y=alt.Y(f"{y_field}:Q", title=f"{measure} ($)"),
    tooltip=["MONTH_LABEL",
             alt.Tooltip("TOTAL_REVENUE:Q", format="$,.2f"),
             alt.Tooltip("AVG_DAILY_REVENUE:Q", format="$,.2f"),
             "DAYS_WITH_DATA",
             alt.Tooltip("MOM_CHANGE_PCT_DAILY_AVG:Q", title="MoM % (daily avg)")],
)
st.altair_chart(trend, use_container_width=True)
st.caption("April contains only 10 days of data. Its total looks like a drop, but its "
           "average daily revenue is up 38% on March. Switch to 'Average daily revenue' "
           "for a fair comparison.")

# ---------------- 3. Regions ----------------
st.header("3. Which regions perform best?")
left, right = st.columns(2)
region_order = regions["REGION"].tolist()

region_bar = alt.Chart(regions).mark_bar().encode(
    y=alt.Y("REGION:N", sort=region_order, title=None),
    x=alt.X("TOTAL_REVENUE:Q", title="Revenue ($)"),
    tooltip=["REGION", alt.Tooltip("TOTAL_REVENUE:Q", format="$,.2f"),
             "TOTAL_UNITS", alt.Tooltip("REVENUE_SHARE_PCT:Q", title="Share %")],
).properties(title="Revenue by region")
left.altair_chart(region_bar, use_container_width=True)

stacked = alt.Chart(region_product).mark_bar().encode(
    x=alt.X("REGION:N", sort=region_order, title=None),
    y=alt.Y("TOTAL_REVENUE:Q", stack="zero", title="Revenue ($)"),
    color=alt.Color("PRODUCT:N", title="Product"),
    tooltip=["REGION", "PRODUCT", alt.Tooltip("TOTAL_REVENUE:Q", format="$,.2f")],
).properties(title="Product mix within each region")
right.altair_chart(stacked, use_container_width=True)

st.subheader("Revenue per unit by region")
st.dataframe(
    aov[aov["LEVEL"] == "Region"][["SEGMENT", "TOTAL_REVENUE", "TOTAL_UNITS", "AOV"]]
    .rename(columns={"SEGMENT": "REGION"}).sort_values("AOV", ascending=False),
    hide_index=True, use_container_width=True,
)
st.caption("West sells the most units, but North earns the most revenue because of "
           "its higher price per unit. East trails on both.")