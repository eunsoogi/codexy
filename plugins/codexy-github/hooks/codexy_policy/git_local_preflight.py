"""Classify injected configuration and prove when HTTP settings are irrelevant."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .execution_context_types import ExecutionContext
from .repository import worktree_root

_CONFIG_KEY = re.compile(
    r"[A-Za-z][A-Za-z0-9-]*\.(?:.+\.)?[A-Za-z][A-Za-z0-9-]*", re.ASCII
)
_SCOPED_KEY = re.compile(
    r"(http|credential)\.(https?://[^\s]+)\.([a-z][a-z0-9-]*)", re.IGNORECASE
)
_SITES_ENDPOINTS = {
    f"https://{host}/backend-api/codex/sites/git/"
    for host in ("chatgpt.com", "chatgpt-staging.com")
}
_LOCAL_OPERATIONS = {"status", "diff", "merge-base", "rev-parse"}


class GitConfigurationError(ValueError):
    """Carry a fixed diagnostic key without retaining configuration values."""


def indexed_config(context: ExecutionContext) -> tuple[tuple[str, str], ...]:
    """Keep multivalued keys and empty resets in Git's indexed order."""
    indexed = {
        key: value
        for key, value in context.environment
        if key.startswith("GIT_CONFIG_")
    }
    if not indexed:
        return ()
    count_text = indexed.pop("GIT_CONFIG_COUNT", "")
    if not count_text.isascii() or not count_text.isdecimal():
        raise GitConfigurationError("git-config-count")
    digits = count_text.lstrip("0")
    if len(digits) > 2 or int(digits or "0") > 64:
        raise GitConfigurationError("git-config-count")
    entries = []
    for index in range(int(digits or "0")):
        key = indexed.pop(f"GIT_CONFIG_KEY_{index}", None)
        value = indexed.pop(f"GIT_CONFIG_VALUE_{index}", None)
        if key is None or value is None:
            raise GitConfigurationError("git-config-entry")
        if not _CONFIG_KEY.fullmatch(key) or any(
            char in key + value for char in "\0\r\n"
        ):
            raise GitConfigurationError("git-config-malformed")
        entries.append((key, value))
    if indexed:
        raise GitConfigurationError("git-config-malformed")
    return tuple(entries)


def transport_config(key: str) -> bool:
    """Identify HTTP settings and the host's URL-scoped helper chain."""
    match = _SCOPED_KEY.fullmatch(key)
    if match is None:
        return False
    section, url, name = match.groups()
    return section.casefold() == "http" or (
        url in _SITES_ENDPOINTS and name.casefold() in {"helper", "usehttppath"}
    )


def exclusive_alias(operation: str) -> bool:
    """Check whether a Git command also owns the requested alias name."""
    try:
        result = subprocess.run(
            ["git", "--list-cmds=builtins,others"],
            capture_output=True,
            check=False,
            timeout=1,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return (
        result.returncode == 0
        and not result.stderr
        and operation.encode() not in result.stdout.splitlines()
    )


def independent_of_http(
    operation: str | None,
    arguments: list[str],
    cwd: str,
    git_dir: str | None,
    context: ExecutionContext,
) -> bool:
    """Allow local effects only when no effective setting can outcall to Git transport."""
    if not _local_arguments(operation, arguments):
        return False
    environment = dict(context.environment)
    if environment.get("GIT_PAGER") in {None, "cat"}:
        environment.pop("GIT_PAGER", None)
    if any(
        key in environment
        for key in (
            "GIT_EXTERNAL_DIFF",
            "GIT_PAGER",
            "GIT_EXEC_PATH",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
            "CODEXY_PRESENT_GIT_CONFIG_OVERRIDE",
        )
    ):
        return False
    # Object reads can lazy-fetch. Worktree reads can use diff drivers and
    # fsmonitor, while staging can pass file content through a clean/process filter.
    keys = [
        r"extensions\.partialclone",
        r"remote\..*\.promisor",
        r"core\.(fsmonitor|pager)",
        rf"pager\.{operation}",
    ]
    if operation == "diff":
        keys += [r"diff\.external", r"diff\..*\.(command|textconv)"]
    command = ["git", "-C", cwd]
    if git_dir is not None:
        command.append(f"--git-dir={git_dir}")
    result = _git_query(
        command,
        "config",
        "--includes",
        "--name-only",
        "--get-regexp",
        "^(" + "|".join(keys) + ")$",
    )
    if result is None or result.returncode != 1 or result.stderr:
        return False
    if operation == "add":
        # add can process an untracked file, so inspect the named targets directly.
        separator = arguments.index("--") if "--" in arguments else len(arguments)
        paths = [arg for arg in arguments[:separator] if not arg.startswith("-")]
        paths.extend(arguments[separator + 1 :])
        return _unfiltered(command, [os.fsencode(path) for path in paths])
    if operation in {"diff", "status"}:
        # Inspect from the root so a subdirectory invocation also covers parents
        # and so each file is checked against the correct .gitattributes.
        root = worktree_root(Path(cwd))
        if root is None or git_dir is not None:
            return False
        rooted = ["git", "-C", str(root)]
        files = _git_query(rooted, "ls-files", "--stage", "-z")
        if files is None or files.returncode != 0 or files.stderr:
            return False
        names = []
        for record in files.stdout.split(b"\0")[:-1]:
            metadata, _, name = record.partition(b"\t")
            if not name or metadata.startswith(b"160000 "):
                return False
            names.append(name)
        return _unfiltered(rooted, names)
    return True


def _unfiltered(command: list[str], paths: list[bytes]) -> bool:
    if not paths:
        return True
    attributes = _git_query(
        command,
        "check-attr",
        "-z",
        "--stdin",
        "filter",
        input_data=b"\0".join(paths) + b"\0",
    )
    if attributes is None or attributes.returncode != 0 or attributes.stderr:
        return False
    records = attributes.stdout.split(b"\0")
    return len(records) == 3 * len(paths) + 1 and all(
        value in {b"unspecified", b"unset"} for value in records[2:-1:3]
    )


def _git_query(
    command: list[str], *args: str, input_data: bytes = b""
) -> subprocess.CompletedProcess | None:
    try:
        result = subprocess.run(
            [*command, *args],
            input=input_data,
            capture_output=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result if len(result.stdout) <= 1024 * 1024 else None


_DIFF_DISPLAY = {
    "--stat",
    "--shortstat",
    "--numstat",
    "--name-only",
    "--name-status",
    "--color",
    "--no-color",
    "--patch",
    "--no-patch",
    "-p",
    "-s",
    "--check",
    "--quiet",
    "--exit-code",
    "--cached",
    "--staged",
    "--raw",
    "--summary",
    "--no-ext-diff",
    "--no-textconv",
    "--no-renames",
}


def _local_arguments(operation: str, arguments: list[str]) -> bool:
    # Options preceding -- can change the effect of an otherwise literal file operand.
    separator = arguments.index("--") if "--" in arguments else len(arguments)
    options = {arg for arg in arguments[:separator] if arg.startswith("-")}
    if operation == "add":
        paths = [arg for arg in arguments[:separator] if not arg.startswith("-")]
        paths.extend(arguments[separator + 1 :])
        return (
            options <= {"-v", "--verbose"}
            and bool(paths)
            and all(
                not path.startswith(":") and not any(char in path for char in "*?[")
                for path in paths
            )
        )
    if operation == "diff":
        return all(
            option in _DIFF_DISPLAY or re.fullmatch(r"(?:-U|--unified=)[0-9]+", option)
            for option in options
        )
    if operation == "worktree":
        return arguments[:1] == ["list"]
    return operation in _LOCAL_OPERATIONS
