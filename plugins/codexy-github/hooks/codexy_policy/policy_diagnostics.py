"""Stable, sanitized rule and remediation details for policy denials."""

from __future__ import annotations


def describe(code: str, reason: str | None = None) -> str:
    rule, operation, remediation = _details(code, reason)
    return f"{code}: rule={rule}; operation={operation}; remediation={remediation}"


def _details(code: str, reason: str | None) -> tuple[str, str, str]:
    if code == "CREDENTIAL_EXPOSURE":
        return (
            "credential-exposure",
            "GitHub credential access",
            "remove token/header credentials and use the host-authenticated session",
        )
    if code == "UNRESOLVED_TARGET":
        return (
            "request-shape",
            "shell command",
            "provide a string command and a working directory",
        )
    if code == "UNRESOLVED_PROTECTED_EFFECT":
        return (
            "unresolved-protected-effect",
            "dynamic or opaque protected command",
            "spell out the executable, repository, and arguments in the supported grammar",
        )
    if code == "DESTRUCTIVE_EFFECT":
        return _destructive(reason)
    return (
        "runtime-boundary",
        "protected operation",
        "use a fixed, explicitly scoped command",
    )


def _destructive(rule: str | None) -> tuple[str, str, str]:
    if rule in {
        "git-config-count",
        "git-config-entry",
        "git-config-malformed",
        "git-config-unresolved",
    }:
        return (
            rule,
            "effective Git configuration",
            "check indexed Git settings and remove unsupported configuration for this operation",
        )
    if rule == "bounded-cache-cleanup":
        return (
            "bounded-cache-cleanup",
            "recursive generated-cache cleanup",
            "limit -exec to rm -rf {} + for a named generated cache under the current repository",
        )
    if rule == "bounded-local-deletion":
        return (
            "bounded-local-deletion",
            "recursive local deletion",
            "name one generated cache directory under the current repository; reject roots, traversal, and dynamic targets",
        )
    if rule == "staging-scope":
        return (
            "staging-scope",
            "local Git staging",
            "name files after --; do not use -A, -u, or .",
        )
    if rule == "git-remote-update":
        return (
            "git-remote-update",
            "Git remote update",
            "keep remote updates explicit and non-force; delete/prune/all/tags forms remain denied",
        )
    return (
        "destructive-effect",
        "destructive local operation",
        "use a fixed command with an explicitly bounded target",
    )
