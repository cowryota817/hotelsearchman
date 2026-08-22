from __future__ import annotations


class CollectorOutcomeError(RuntimeError):
    """Expected collector outcome that should be shown separately from a crash."""


class AccessBlockedError(CollectorOutcomeError):
    """The OTA blocked access or redirected the browser to authentication."""


class SoldOutError(CollectorOutcomeError):
    """The OTA returned an explicit sold-out or unavailable signal."""


class ParseFailedError(CollectorOutcomeError):
    """The page contained rate signals but no reliable structured rate was parsed."""


class CollectorConfigurationError(CollectorOutcomeError):
    """Required credentials or platform-specific configuration are missing."""
