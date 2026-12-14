"""Deterministic scripted mock LLM backend package (M1.4a; serves M1.5 & M3.2).

Exports are lazy so ``python3 -m mockllm.mock_llm`` stays runpy-clean.
"""

_LAZY = ("SCENARIOS", "MockLLMServer")


def __getattr__(name):
    if name in _LAZY:
        from mockllm import mock_llm
        return getattr(mock_llm, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = list(_LAZY)