class NovelEngineError(Exception):
    """Base error for expected, user-facing failures."""


class ProjectError(NovelEngineError):
    pass


class ValidationError(NovelEngineError):
    pass


class BudgetExceeded(NovelEngineError):
    pass


class ProviderError(NovelEngineError):
    pass


class GitError(NovelEngineError):
    pass
