
import logging
import sys

from pipeline.metrics import build_metrics
from pipeline.exceptions import PipelineError
from pipeline.load import load_raw
from pipeline.session import get_session
from pipeline.transform import transform
from pipeline.validate import validate

logger = logging.getLogger("main")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    session = None
    try:
        session = get_session()
        load_raw(session)
        valid_df = validate(session)
        transform(session, valid_df)
        build_metrics(session)
        logger.info("Pipeline finished successfully")
        return 0
    except PipelineError as e:
        logger.error("Pipeline failed: %s", e)
        return 1
    finally:
        if session is not None:
            session.close()


if __name__ == "__main__":
    sys.exit(main())