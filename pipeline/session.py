import logging

from snowflake.snowpark import Session

from config import CONNECTION_NAME
from pipeline.exceptions import SnowflakeConnectionError

logger = logging.getLogger(__name__)


def get_session(connection_name: str = CONNECTION_NAME) -> Session:
    """Open a Snowpark session using a named connection from connections.toml."""
    try:
        session = Session.builder.config("connection_name", connection_name).create()
    except Exception as e:
        raise SnowflakeConnectionError(
            f"Could not connect using '{connection_name}': {e}"
        ) from e

    logger.info(
        "Connected: role=%s warehouse=%s",
        session.get_current_role(),
        session.get_current_warehouse(),
    )
    return session