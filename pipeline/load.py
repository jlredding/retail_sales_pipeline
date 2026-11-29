import logging

from snowflake.snowpark import Session
from snowflake.snowpark.exceptions import SnowparkSQLException
from snowflake.snowpark.functions import current_timestamp, lit
from snowflake.snowpark.types import StringType, StructField, StructType

from config import RAW_TABLE, SOURCE_FILE, STAGE
from pipeline.exceptions import LoadError

logger = logging.getLogger(__name__)

# Explicit schema: column names are ours, every type is text (raw = as-is copy).
# "date" is renamed SALE_DATE because DATE is a SQL type name and invites confusion.
RAW_SCHEMA = StructType([
    StructField("SALE_DATE", StringType()),
    StructField("PRODUCT", StringType()),
    StructField("REGION", StringType()),
    StructField("UNITS_SOLD", StringType()),
    StructField("UNIT_PRICE", StringType()),
    StructField("SALES", StringType()),
])


def load_raw(session: Session) -> int:
    """Copy the staged CSV into the raw table. Returns the number of rows loaded."""
    path = f"{STAGE}/{SOURCE_FILE}"
    logger.info("Loading %s into %s", path, RAW_TABLE)

    try:
        df = (
            session.read
            .schema(RAW_SCHEMA)
            .options({
                "skip_header": 1,
                "field_optionally_enclosed_by": '"',
                "trim_space": True,
            })
            .csv(path)
            .with_column("SOURCE_FILE", lit(path))         # lineage: where rows came from
            .with_column("LOADED_AT", current_timestamp())  # lineage: when
        )
        df.write.mode("overwrite").save_as_table(RAW_TABLE)   # ← the action: work runs here
    except SnowparkSQLException as e:
        raise LoadError(f"Snowflake could not load {path}: {e}") from e

    row_count = session.table(RAW_TABLE).count()
    if row_count == 0:
        raise LoadError(f"{RAW_TABLE} is empty after loading {path}")

    logger.info("Loaded %d rows into %s", row_count, RAW_TABLE)
    return row_count