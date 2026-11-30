import logging

from snowflake.snowpark import DataFrame, Session
from snowflake.snowpark.exceptions import SnowparkSQLException
from snowflake.snowpark.functions import (
    col, count_distinct, dayofmonth, last_day, min as min_,
    month, monthname, round as round_, to_char, year,
)

from config import CURATED_TABLE
from pipeline.exceptions import PipelineError

logger = logging.getLogger(__name__)


class TransformError(PipelineError):
    """Could not build the curated table."""


def _add_date_parts(df: DataFrame) -> DataFrame:
    return (
        df.with_column("TOTAL_SALES", round_(col("UNITS_SOLD") * col("UNIT_PRICE"), 2))
          .with_column("SALE_YEAR", year(col("SALE_DATE")))
          .with_column("SALE_MONTH", month(col("SALE_DATE")))
          .with_column("MONTH_NAME", monthname(col("SALE_DATE")))
          .with_column("YEAR_MONTH", to_char(col("SALE_DATE"), "YYYY-MM"))
    )


def _month_coverage(df: DataFrame) -> DataFrame:
    """Per month: how many days have data vs. how many days the month has."""
    return df.group_by("YEAR_MONTH").agg(
        count_distinct(col("SALE_DATE")).alias("DAYS_WITH_DATA"),
        dayofmonth(last_day(min_(col("SALE_DATE")))).alias("DAYS_IN_MONTH"),
    )


def transform(session: Session, valid_df: DataFrame) -> int:
    """Add derived columns and write the curated table. Returns the row count."""
    logger.info("Building %s", CURATED_TABLE)
    try:
        enriched = _add_date_parts(valid_df)
        curated = (
            enriched.join(_month_coverage(enriched), on="YEAR_MONTH", how="left")
            .with_column("IS_PARTIAL_MONTH", col("DAYS_WITH_DATA") < col("DAYS_IN_MONTH"))
            .select(
                "SALE_DATE", "SALE_YEAR", "SALE_MONTH", "MONTH_NAME", "YEAR_MONTH",
                "PRODUCT", "REGION", "UNITS_SOLD", "UNIT_PRICE", "TOTAL_SALES",
                "DAYS_WITH_DATA", "DAYS_IN_MONTH", "IS_PARTIAL_MONTH",
                "SOURCE_FILE", "LOADED_AT",
            )
        )
        curated.write.mode("overwrite").save_as_table(CURATED_TABLE)
        row_count = session.table(CURATED_TABLE).count()
    except SnowparkSQLException as e:
        raise TransformError(f"Snowflake error during transform: {e}") from e

    logger.info("Wrote %d rows to %s", row_count, CURATED_TABLE)
    return row_count