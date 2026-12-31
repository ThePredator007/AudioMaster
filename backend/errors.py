"""Turns internal exceptions into one-line messages a user or AI agent can act on."""

from __future__ import annotations

from pydantic import ValidationError


def friendly_error(exc: BaseException) -> str:
    if isinstance(exc, ValidationError):
        parts = []
        for err in exc.errors():
            where = ".".join(str(p) for p in err["loc"]) or "value"
            parts.append(f"{where}: {err['msg']} (got {err['input']!r:.60})")
        return "; ".join(parts)
    if isinstance(exc, KeyError) and exc.args:
        return str(exc.args[0])  # str(KeyError) would wrap the message in quotes
    return str(exc) or type(exc).__name__
