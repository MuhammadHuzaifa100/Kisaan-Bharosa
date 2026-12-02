"""Analysis engine errors, each carrying the status the API should answer with.

The point of the mapping is that a provider failure never turns into a verdict. Every
error below leaves the record without one.
"""


class AnalysisError(Exception):
    status_code = 503
    code = "ANALYSIS_FAILED"
    analysis_status = "FAILED"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AnalysisNotConfigured(AnalysisError):
    """No key is present. The photograph is kept so it can be analysed later."""

    code = "ANALYSIS_UNAVAILABLE"
    analysis_status = "PENDING_ANALYSIS"


class InvalidCredentials(AnalysisError):
    code = "ANALYSIS_AUTH_FAILED"


class ModelUnavailable(AnalysisError):
    code = "ANALYSIS_MODEL_UNAVAILABLE"


class AnalysisRateLimited(AnalysisError):
    code = "ANALYSIS_RATE_LIMITED"


class AnalysisTimeout(AnalysisError):
    status_code = 504
    code = "ANALYSIS_TIMEOUT"


class AnalysisBadOutput(AnalysisError):
    status_code = 502
    code = "ANALYSIS_BAD_RESPONSE"
