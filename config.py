"""Central settings: change object names here, never inside functions."""

CONNECTION_NAME = "retail"                      # section name in ~/.snowflake/connections.toml

STAGE = "@RETAIL_SALES.RAW.SALES_STAGE"
SOURCE_FILE = "sales.csv"

RAW_TABLE = "RETAIL_SALES.RAW.RAW_SALES"
CURATED_TABLE = "RETAIL_SALES.CURATED.CURATED_SALES"
ANALYTICS_SCHEMA = "RETAIL_SALES.ANALYTICS"

REJECTS_TABLE = "RETAIL_SALES.RAW.REJECTED_SALES"

ALLOWED_REGIONS = ["North", "South", "East", "West"]
MAX_REJECT_RATE = 0.05          # stop the pipeline if more than 5% of rows are bad

