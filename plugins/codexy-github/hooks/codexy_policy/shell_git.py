"""Concern-neutral structural Git parsing shared by shell policies."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from pathlib import Path

from .execution_context import ExecutionContext
from .git_command import normalize as normalize_git
from .git_local_preflight import (
    GitConfigurationError,
    independent_of_http,
    indexed_config,
)
from .git_options import normalize as normalize_git_options
from .repository import worktree_root
from .shell_context import flag

REMOTE_URL_CONFIG = re.compile(
    r"remote\.([A-Za-z0-9._-]+)\.(url|pushurl)", re.IGNORECASE
)


@dataclass(frozen=True)
class AliasCommand:
    command: str
    context: ExecutionContext


def evaluate(
    args: list[str], context: ExecutionContext
) -> tuple[bool | str, tuple[str, str, str] | None, AliasCommand | None]:
    try:
        invocation = normalize_git(
            args,
            context.cwd,
            context.cwd_owned,
            context.git_dir,
            indexed_config(context),
            context.remote_urls,
        )
    except GitConfigurationError as error:
        return str(error), None, None
    if invocation is None:
        return True, None, None
    if invocation.alias_command is not None:
        if invocation.transport_settings:
            return "git-config-unresolved", None, None
        normalized = replace(
            context,
            cwd=invocation.cwd,
            cwd_owned=invocation.cwd_owned,
            git_dir=invocation.git_dir,
        )
        return (
            not invocation.alias_command,
            None,
            AliasCommand(invocation.alias_command, normalized),
        )
    operation = invocation.operation
    if operation is None:
        if invocation.transport_settings and invocation.execution_override:
            return "git-config-unresolved", None, None
        return False, None, None
    arguments = normalize_git_options(operation, invocation.arguments)
    # Preserve the actual scope denial even when valid transport settings are present.
    applies = (
        context.repository_status
        or invocation.git_dir is not None
        or worktree_root(Path(invocation.cwd)) is not None
    ) and (context.opaque_repository_state or invocation.cwd_owned is not False)
    if applies:
        if arguments is None:
            return True, None, None
        if operation in {"push", "send-pack"} and _unsafe_push(arguments):
            return "git-remote-update", None, None
        if operation == "add" and _broad_stage(arguments, invocation.cwd):
            return "staging-scope", None, None
        if (operation == "reset" and "--hard" in arguments) or (
            operation == "clean" and flag(arguments, "f", "--force")
        ):
            return True, None, None
    if invocation.transport_settings and (
        invocation.execution_override
        or context.opaque_repository_state
        or not independent_of_http(
            operation, invocation.arguments, invocation.cwd, invocation.git_dir, context
        )
    ):
        return "git-config-unresolved", None, None
    if invocation.operation == "config":
        remote = (
            REMOTE_URL_CONFIG.fullmatch(invocation.arguments[0])
            if invocation.arguments
            else None
        )
        if (
            remote is not None
            and len(invocation.arguments) == 2
            and invocation.arguments[1]
            and not any(char in invocation.arguments[1] for char in "\0\r\n")
        ):
            return (
                False,
                (remote.group(1), remote.group(2).casefold(), invocation.arguments[1]),
                None,
            )
        if any(
            REMOTE_URL_CONFIG.fullmatch(argument) for argument in invocation.arguments
        ):
            return True, None, None
    if invocation.operation == "remote" and invocation.arguments[:1] in (
        ["add"],
        ["set-url"],
    ):
        if (
            len(invocation.arguments) != 3
            or not invocation.arguments[1]
            or any(
                char in invocation.arguments[1] + invocation.arguments[2]
                for char in "\0\r\n"
            )
        ):
            return True, None, None
        return False, (invocation.arguments[1], "url", invocation.arguments[2]), None
    return False, None, None


def _unsafe_push(arguments: list[str]) -> bool:
    # Reject destructive long and short spellings, including refspec forms that force or delete refs.
    return any(
        arg
        in {
            "--delete",
            "--prune",
            "--all",
            "--tags",
            "--force",
            "--force-with-lease",
            "--force-if-includes",
            "--mirror",
            "--stdin",
        }
        or arg.startswith(
            (
                "--delete=",
                "--prune=",
                "--all=",
                "--tags=",
                "--force=",
                "--force-with-lease=",
                "--force-if-includes=",
                "--mirror=",
            )
        )
        or (
            arg.startswith("-")
            and not arg.startswith("--")
            and any(flag in arg[1:] for flag in "dDAf")
        )
        or arg.startswith(":")
        or arg.startswith("+")
        for arg in arguments
    )


def _broad_stage(arguments: list[str], cwd: str) -> bool:
    separator = arguments.index("--") if "--" in arguments else len(arguments)
    options, operands = [], []
    for argument in arguments[:separator]:
        if argument.startswith("-") and argument != "-":
            options.append(argument)
        else:
            operands.append(argument)
    if separator < len(arguments):
        operands.extend(arguments[separator + 1 :])
    if any(
        arg in {"-A", "-u", "--all", "--update", ".", "./"}
        or arg.startswith(("--all=", "--update=", "--pathspec-from-file"))
        or arg == "--pathspec-file-nul"
        or (
            arg.startswith("-")
            and not arg.startswith("--")
            and any(flag in arg[1:] for flag in "Au")
        )
        for arg in options
    ):
        return True
    return any(_broad_stage_operand(operand, cwd) for operand in operands)


def _broad_stage_operand(operand: str, cwd: str) -> bool:
    if operand in {".", "./"} or operand.startswith(":"):
        return True
    root = worktree_root(Path(cwd))
    if root is None:
        return True
    candidate = Path(operand)
    if not candidate.is_absolute():
        candidate = Path(cwd) / candidate
    try:
        if candidate.is_dir():
            return True
    except OSError:
        return True
    lexical_root = _lexical_path(str(root), cwd)
    lexical_current = _lexical_path(cwd, cwd)
    lexical_candidate = _lexical_path(operand, cwd)
    if lexical_candidate == lexical_root or _is_ancestor(
        lexical_candidate, lexical_current
    ):
        return True
    # Compare canonical paths too, so symlinks and dot-segments cannot disguise a broad target.
    try:
        root = root.resolve(strict=False)
        current = Path(cwd).resolve(strict=False)
        candidate = Path(operand)
        if not candidate.is_absolute():
            candidate = current / candidate
        candidate = candidate.resolve(strict=False)
        candidate.relative_to(root)
        if candidate == root:
            return True
    except (OSError, RuntimeError, ValueError):
        return True
    try:
        current.relative_to(candidate)
    except ValueError:
        return False
    return True


def _lexical_path(value: str, cwd: str) -> str:
    """Normalize a native path before filesystem resolution can change its spelling."""
    path = value if os.path.isabs(value) else os.path.join(cwd, value)
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _is_ancestor(candidate: str, current: str) -> bool:
    try:
        return os.path.commonpath((candidate, current)) == candidate
    except ValueError:
        return False
