"""Hardened optional egress proxy package (M1.4a, closes F10).

Off by default (D8/S14) and fail-closed on an empty allowlist. Standard library only.
Exports are lazy so ``python3 -m egress.egress_proxy`` stays runpy-clean.
"""

_LAZY = ("EgressConfigError", "EgressProxy", "is_forbidden_ip")


def __getattr__(name):
    if name in _LAZY:
        from egress import egress_proxy
        return getattr(egress_proxy, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = list(_LAZY)