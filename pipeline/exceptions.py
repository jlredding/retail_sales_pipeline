"""Custom errors so logs say which stage failed, not just 'something broke'."""


class PipelineError(Exception):
    """Base class for every pipeline failure."""


class SnowflakeConnectionError(PipelineError):
    """Could not open a Snowpark session."""


class LoadError(PipelineError):
    """Could not load the source file into the raw table."""


class ValidationError(PipelineError):
    """Data failed a quality check (used in the next step)."""