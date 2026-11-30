"""Classify which local Git preflights are independent of Codex Sites HTTP config."""

_COMMANDS = {
    ("status", "--short", "--branch"),
    ("rev-parse", "HEAD"),
    ("rev-parse", "--short", "HEAD"),
    ("rev-parse", "--show-toplevel"),
    ("worktree", "list", "--porcelain"),
}

_HTTP_CONFIG_KEYS = frozenset(
    f"{section}.https://{host}/backend-api/codex/sites/git/.{key}"
    for host in ("chatgpt.com", "chatgpt-staging.com")
    for section, key in (
        ("credential", "helper"),
        ("credential", "useHttpPath"),
        ("http", "proactiveAuth"),
        ("http", "followRedirects"),
    )
)


def irrelevant_config(args: list[str]) -> frozenset[str]:
    # These literal built-in commands inspect local state without invoking HTTP or a
    # credential helper. The host may repeat the helper key to reset the helper chain.
    return _HTTP_CONFIG_KEYS if tuple(args) in _COMMANDS else frozenset()
