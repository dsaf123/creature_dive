"""Every error the engine raises. All of them derive from EngineError."""


class EngineError(Exception):
    """Base class for every engine error."""


class InvalidAction(EngineError):
    """The action isn't valid in the current state."""


class RangeError(EngineError):
    """A value is outside its declared range."""


class ConfigError(EngineError):
    """The config is malformed or inconsistent."""


class CanonicalError(EngineError):
    """A value can't be represented in canonical JSON."""


class LogError(EngineError):
    """A log entry doesn't chain, index or carry dice as required."""
