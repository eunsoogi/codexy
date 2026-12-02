"""Total Git normalization and recursive alias resolution for shell policy."""

from __future__ import annotations

import glob
import shlex
from dataclasses import dataclass, replace

from .repository import (
    UrlRewrite,
    git_aliases,
    git_directory_owned,
    git_url_rewrites,
    repository_owned,
    repository_owned_with_rewrites,
)
from .git_command_options import VALUE_OPTIONS, alias_option, option_value, url_rewrite
from .git_local_preflight import (
    GitConfigurationError,
    exclusive_alias,
    transport_config,
)
from .shell_context import resolve_cwd

NO_ARGUMENT_OPTIONS = {
    "-p",
    "-P",
    "--paginate",
    "--no-pager",
    "--bare",
    "--no-replace-objects",
    "--no-lazy-fetch",
    "--literal-pathspecs",
    "--glob-pathspecs",
    "--noglob-pathspecs",
    "--icase-pathspecs",
    "--no-optional-locks",
    "--help",
    "--version",
    "--exec-path",
    "--html-path",
    "--man-path",
    "--info-path",
}
MAX_ALIAS_DEPTH = 8


@dataclass(frozen=True)
class GitInvocation:
    operation: str | None
    arguments: list[str]
    cwd: str
    cwd_owned: bool | None
    git_dir: str | None
    alias_command: str | None = None
    transport_settings: bool = False
    execution_override: bool = False


def normalize(
    arguments: list[str],
    cwd: str,
    cwd_owned: bool | None,
    git_dir: str | None,
    environment_config: tuple[tuple[str, str], ...],
    remote_urls: tuple[tuple[str, str, str], ...] = (),
) -> GitInvocation | None:
    """Return a policy-ready effective Git invocation, or fail closed."""
    try:
        aliases: dict[str, str] = {}
        rewrites: list[UrlRewrite] = []
        # Environment-provided Git config is merged before command-line options are normalized.
        transport_settings, unknown_settings = False, False
        for key, value in environment_config:
            config = f"{key}={value}"
            alias = alias_option(config)
            is_url_config, rewrite = url_rewrite(config)
            if alias is not None:
                alias_name, command = alias
                aliases[alias_name] = command
            elif is_url_config:
                if rewrite is None:
                    raise GitConfigurationError("git-config-unresolved")
                rewrites.append(rewrite)
            elif transport_config(key):
                transport_settings = True
            else:
                unknown_settings = True
        if unknown_settings and (cwd_owned is not False or transport_settings):
            raise GitConfigurationError("git-config-unresolved")
        return _normalize(
            list(arguments),
            cwd,
            cwd_owned,
            git_dir,
            aliases,
            rewrites,
            set(),
            0,
            remote_urls,
            transport_settings,
            unknown_settings,
        )
    except GitConfigurationError:
        raise
    except (OSError, TypeError, ValueError):
        return None


def _normalize(
    arguments: list[str],
    cwd: str,
    cwd_owned: bool | None,
    git_dir: str | None,
    inline_aliases: dict[str, str],
    rewrites: list[UrlRewrite],
    seen: set[str],
    depth: int,
    remote_urls: tuple[tuple[str, str, str], ...],
    transport_settings: bool,
    execution_override: bool,
) -> GitInvocation | None:
    while arguments and arguments[0].startswith("-"):
        option = arguments.pop(0)
        if option == "--":
            break
        if option in NO_ARGUMENT_OPTIONS:
            execution_override |= option in {"-p", "--paginate", "--icase-pathspecs"}
            continue
        name, value = option_value(option, arguments)
        if name not in VALUE_OPTIONS or value is None:
            return None
        if option == name:
            arguments.pop(0)
        if name == "-C":
            cwd = resolve_cwd(cwd, value)
            cwd_owned = (
                git_directory_owned(cwd, git_dir)
                if git_dir is not None
                else repository_owned(cwd)
            )
        elif name == "-c":
            alias = alias_option(value)
            is_url_config, rewrite = url_rewrite(value)
            if alias is not None:
                key, command = alias
                inline_aliases[key] = command
            elif is_url_config:
                if rewrite is None:
                    raise GitConfigurationError("git-config-unresolved")
                rewrites.append(rewrite)
            elif "=" in value and transport_config(value.partition("=")[0]):
                transport_settings = True
            elif cwd_owned is not False or transport_settings:
                raise GitConfigurationError("git-config-unresolved")
            else:
                execution_override = True
        elif name == "--git-dir":
            git_dir = value
            cwd_owned = git_directory_owned(cwd, git_dir)
        elif name == "--work-tree":
            resolve_cwd(cwd, value)
            execution_override = True
        elif name == "--config-env":
            raise GitConfigurationError("git-config-unresolved")
        elif name == "--exec-path":
            execution_override = True
    if git_dir is not None:
        cwd_owned = git_directory_owned(cwd, git_dir)
    operation = _operation(arguments[0], cwd) if arguments else None
    if arguments and operation is None:
        return None
    rest = arguments[1:]
    invocation = GitInvocation(
        operation,
        rest,
        cwd,
        cwd_owned,
        git_dir,
        transport_settings=transport_settings,
        execution_override=execution_override,
    )
    if operation in {None, "clone"}:
        return invocation
    push_like = operation.casefold() in {"push", "send-pack"}
    if rewrites or push_like:
        # Resolve effective URL rewrites before deciding which repository/remote a push reaches.
        active_rewrites = git_url_rewrites(cwd, git_dir)
        if active_rewrites is None:
            raise GitConfigurationError("git-config-unresolved")
        rewrites = active_rewrites + rewrites
        cwd_owned = repository_owned_with_rewrites(
            cwd, git_dir, rewrites, push_like, remote_urls
        )
    alias_name = operation.casefold()
    aliases = git_aliases(cwd, git_dir)
    if aliases is None:
        raise GitConfigurationError("git-config-unresolved")
    aliases.update(inline_aliases)
    command = aliases.get(alias_name)
    if command is None:
        return replace(invocation, cwd_owned=cwd_owned)
    # A built-in or an installed Git command can take precedence over an alias.
    if transport_settings and not exclusive_alias(operation):
        raise GitConfigurationError("git-config-unresolved")
    if depth >= MAX_ALIAS_DEPTH or alias_name in seen:
        return None
    if command.lstrip().startswith("!"):
        # Shell aliases leave Git normalization and are handed to the shell policy for evaluation.
        return GitInvocation(
            None,
            [],
            cwd,
            cwd_owned,
            git_dir,
            command.lstrip()[1:].strip(),
            transport_settings,
            execution_override,
        )
    try:
        expanded = shlex.split(command, posix=True)
    except ValueError:
        return None
    if not expanded:
        return None
    return _normalize(
        expanded + rest,
        cwd,
        cwd_owned,
        git_dir,
        inline_aliases,
        rewrites,
        seen | {alias_name},
        depth + 1,
        remote_urls,
        transport_settings,
        execution_override,
    )


def _operation(value: str, cwd: str) -> str | None:
    """Expand one Git command-word glob, failing closed on ambiguous matches."""
    if not glob.has_magic(value):
        return value
    matches = glob.iglob(value, root_dir=cwd)
    first = next(matches, None)
    if first is None:
        return value
    return first if next(matches, None) is None else None
