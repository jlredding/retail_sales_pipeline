import logging

from snowflake.snowpark import DataFrame, Session, Window
from snowflake.snowpark.exceptions import SnowparkSQLException
from snowflake.snowpark.functions import (
    col, count, lag, lit, rank, round as round_, sum as sum_,
)

from config import ANALYTICS_SCHEMA, CURATED_TABLE
from pipeline.exceptions import PipelineError

logger = logging.getLogger(__name__)


class MetricsError(PipelineError):
    """Could not build an analytics table."""


# ---------- shared helpers ----------

def _totals(df: DataFrame, *group_cols: str) -> DataFrame:
    """Revenue, units and row count for any grouping."""
    return df.group_by(*group_cols).agg(
        round_(sum_("TOTAL_SALES"), 2).alias("TOTAL_REVENUE"),
        sum_("UNITS_SOLD").alias("TOTAL_UNITS"),
        count(lit(1)).alias("TRANSACTIONS"),
    )


def _with_share_and_rank(df: DataFrame) -> DataFrame:
    """Add % of grand total and a revenue rank (1 = highest)."""
    return (
        df.with_column(
            "REVENUE_SHARE_PCT",
            round_(col("TOTAL_REVENUE") / sum_("TOTAL_REVENUE").over() * 100, 1),
        )
        .with_column(
            "REVENUE_RANK",
            rank().over(Window.order_by(col("TOTAL_REVENUE").desc())),
        )
    )


# ---------- one function per metric ----------

def product_leaderboard(df: DataFrame) -> DataFrame:      # 5.1
    return _with_share_and_rank(_totals(df, "PRODUCT"))


def regional_sales(df: DataFrame) -> DataFrame:           # 5.2
    return _with_share_and_rank(_totals(df, "REGION"))


def region_product_sales(df: DataFrame) -> DataFrame:     # stacked bar
    return _totals(df, "REGION", "PRODUCT")


def monthly_trend(df: DataFrame) -> DataFrame:            # 5.3
    monthly = (
        df.group_by("YEAR_MONTH", "SALE_YEAR", "SALE_MONTH",
                    "DAYS_WITH_DATA", "DAYS_IN_MONTH", "IS_PARTIAL_MONTH")
          .agg(
              round_(sum_("TOTAL_SALES"), 2).alias("TOTAL_REVENUE"),
              sum_("UNITS_SOLD").alias("TOTAL_UNITS"),
          )
          .with_column("AVG_DAILY_REVENUE",
                       round_(col("TOTAL_REVENUE") / col("DAYS_WITH_DATA"), 2))
    )
    prev = lag(col("AVG_DAILY_REVENUE")).over(Window.order_by("YEAR_MONTH"))
    return monthly.with_column(
        "MOM_CHANGE_PCT_DAILY_AVG",
        round_((col("AVG_DAILY_REVENUE") - prev) / prev * 100, 1),
    )


def units_vs_revenue(df: DataFrame) -> DataFrame:         # 5.4
    return (
        _totals(df, "PRODUCT")
        .with_column("AVG_UNIT_PRICE",
                     round_(col("TOTAL_REVENUE") / col("TOTAL_UNITS"), 2))
        .with_column("REVENUE_RANK",
                     rank().over(Window.order_by(col("TOTAL_REVENUE").desc())))
        .with_column("UNITS_RANK",
                     rank().over(Window.order_by(col("TOTAL_UNITS").desc())))
    )


def aov(df: DataFrame) -> DataFrame:                      # 5.5
    overall = df.agg(
        round_(sum_("TOTAL_SALES"), 2).alias("TOTAL_REVENUE"),
        sum_("UNITS_SOLD").alias("TOTAL_UNITS"),
    ).select(lit("Overall").alias("LEVEL"), lit("All").alias("SEGMENT"),
             "TOTAL_REVENUE", "TOTAL_UNITS")
    by_region = _totals(df, "REGION").select(
        lit("Region").alias("LEVEL"), col("REGION").alias("SEGMENT"),
        "TOTAL_REVENUE", "TOTAL_UNITS")
    by_product = _totals(df, "PRODUCT").select(
        lit("Product").alias("LEVEL"), col("PRODUCT").alias("SEGMENT"),
        "TOTAL_REVENUE", "TOTAL_UNITS")
    return (
        overall.union_all(by_region).union_all(by_product)
        .with_column("AOV", round_(col("TOTAL_REVENUE") / col("TOTAL_UNITS"), 2))
    )


# table name -> function that builds it
METRICS = {
    "PRODUCT_LEADERBOARD": product_leaderboard,
    "REGIONAL_SALES": regional_sales,
    "REGION_PRODUCT_SALES": region_product_sales,
    "MONTHLY_TREND": monthly_trend,
    "UNITS_VS_REVENUE": units_vs_revenue,
    "AOV": aov,
}


def build_metrics(session: Session) -> dict:
    """Build every analytics table from the curated table. Returns {table: row_count}."""
    curated = session.table(CURATED_TABLE)
    results = {}
    for name, builder in METRICS.items():
        table = f"{ANALYTICS_SCHEMA}.{name}"
        try:
            builder(curated).write.mode("overwrite").save_as_table(table)
            results[name] = session.table(table).count()
        except SnowparkSQLException as e:
            raise MetricsError(f"Snowflake error building {table}: {e}") from e
        logger.info("Wrote %s (%d rows)", table, results[name])
    return results