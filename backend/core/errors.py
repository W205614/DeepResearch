"""Service failures shared by adapters and execution policy."""
from contextvars import ContextVar

phase = ContextVar("research_phase", default="")


class ServiceError(Exception):
    def __init__(self, message, *, code="service_unavailable", retryable=True,
                 action="稍后重试或联系管理员", stage="", result_unknown=False):
        super().__init__(message)
        self.code, self.retryable, self.action = code, retryable, action
        self.stage, self.result_unknown = stage, result_unknown

    def detail(self):
        return dict(code=self.code, retryable=self.retryable, action=self.action,
                    stage=self.stage or phase.get(), result_unknown=self.result_unknown)
