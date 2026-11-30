import logging

from snowflake.snowpark import DataFrame, Session
from snowflake.snowpark.exceptions import SnowparkSQLException
from snowflake.snowpark.functions import abs as abs_, col, lit, when
from snowflake.snowpark.types import DateType, DecimalType, IntegerType

from config import ALLOWED_REGIONS, MAX_REJECT_RATE, RAW_TABLE, REJECTS_TABLE
from pipeline.exceptions import ValidationError

logger = logging.getLogger(__name__)

TEXT_COLUMNS = ["SALE_DATE_TXT", "UNITS_SOLD_TXT", "UNIT_PRICE_TXT", "SALES_TXT"]


def _cast_types(raw: DataFrame) -> DataFrame:
    """Convert text to real types. try_cast returns NULL instead of failing."""
    return raw.select(
        col("SALE_DATE").try_cast(DateType()).alias("SALE_DATE"),
        col("PRODUCT"),
        col("REGION"),
        col("UNITS_SOLD").try_cast(IntegerType()).alias("UNITS_SOLD"),
        col("UNIT_PRICE").try_cast(DecimalType(10, 2)).alias("UNIT_PRICE"),
        col("SALES").try_cast(DecimalType(12, 2)).alias("SALES"),
        # keep the original text so rejected rows show what was actually in the file
        col("SALE_DATE").alias("SALE_DATE_TXT"),
        col("UNITS_SOLD").alias("UNITS_SOLD_TXT"),
        col("UNIT_PRICE").alias("UNIT_PRICE_TXT"),
        col("SALES").alias("SALES_TXT"),
        col("SOURCE_FILE"),
        col("LOADED_AT"),
    )


def _reject_reason():
    """First problem found in a row, or NULL if the row is clean."""
    return (
        when(col("SALE_DATE").is_null(), lit("bad_or_missing_date"))
        .when(col("PRODUCT").is_null(), lit("missing_product"))
        .when(col("REGION").is_null(), lit("missing_region"))
        .when(~col("REGION").isin(ALLOWED_REGIONS), lit("unknown_region"))
        .when(col("UNITS_SOLD").is_null(), lit("bad_units"))
        .when(col("UNITS_SOLD") <= 0, lit("nonpositive_units"))
        .when(col("UNIT_PRICE").is_null(), lit("bad_price"))
        .when(col("UNIT_PRICE") <= 0, lit("nonpositive_price"))
        .when(col("SALES").is_null(), lit("bad_sales"))
        .when(
            abs_(col("UNITS_SOLD") * col("UNIT_PRICE") - col("SALES")) > 0.01,
            lit("sales_mismatch"),
        )
        .otherwise(lit(None))
    )


def validate(session: Session) -> DataFrame:
    """Type and check raw rows. Writes rejects to a table; returns the clean rows."""
    logger.info("Validating %s", RAW_TABLE)
    try:
        checked = (
            _cast_types(session.table(RAW_TABLE))
            .with_column("REJECT_REASON", _reject_reason())
            .cache_result()            # run the casts once; reuse for every count below
        )

        total = checked.count()
        if total == 0:
            raise ValidationError(f"{RAW_TABLE} has no rows to validate")

        rejects = checked.filter(col("REJECT_REASON").is_not_null())
        rejects.write.mode("overwrite").save_as_table(REJECTS_TABLE)
        reject_count = rejects.count()
    except SnowparkSQLException as e:
        raise ValidationError(f"Snowflake error during validation: {e}") from e

    if reject_count:
        breakdown = {r["REJECT_REASON"]: r["COUNT"]
                     for r in rejects.group_by("REJECT_REASON").count().collect()}
        logger.warning("%d of %d rows rejected: %s", reject_count, total, breakdown)

    reject_rate = reject_count / total
    if reject_rate > MAX_REJECT_RATE:
        raise ValidationError(
            f"Reject rate {reject_rate:.1%} exceeds limit {MAX_REJECT_RATE:.0%}; "
            f"see {REJECTS_TABLE}"
        )

    logger.info("Validation passed: %d valid, %d rejected", total - reject_count, reject_count)
    return checked.filter(col("REJECT_REASON").is_null()).drop(*TEXT_COLUMNS, "REJECT_REASON")