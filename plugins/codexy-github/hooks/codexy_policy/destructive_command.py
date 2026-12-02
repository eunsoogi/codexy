"""Destructive shell, filesystem, and Git command admission."""

import os

from .envelope import Request
from .policy_diagnostics import describe
from .shell_entry import context as shell_context
from .shell_evaluator import credential_exposure
from .shell_destructive import denial
from .shell_opaque import unresolved_alias_transition, unresolved_protected_effect


def forbidden(request: Request) -> bool | str:
    data = request.tool_input
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("command"), str)
        or not isinstance(request.cwd, str)
    ):
        return describe("UNRESOLVED_TARGET")
    command = data["command"]
    runtime_environment = tuple(
        (key, os.environ.get(key, "")) for key in ("HOME", "PATH", "USER")
    )
    runtime_environment += tuple(
        (key, "")
        for key in (
            "GIT_EXTERNAL_DIFF",
            "GIT_PAGER",
            "GIT_EXEC_PATH",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
        )
        if "CODEXY_PRESENT_" + key in os.environ
        or (
            key in os.environ
            and (key != "GIT_PAGER" or os.environ[key] not in {"", "cat"})
        )
    )
    if "CODEXY_PRESENT_GIT_CONFIG_OVERRIDE" in os.environ or any(
        key in os.environ
        for key in (
            "GIT_CONFIG_GLOBAL",
            "GIT_CONFIG_SYSTEM",
            "GIT_CONFIG_NOSYSTEM",
            "GIT_CONFIG_PARAMETERS",
            "GIT_CONFIG",
        )
    ):
        runtime_environment += (("CODEXY_PRESENT_GIT_CONFIG_OVERRIDE", ""),)
    git_config_environment = tuple(
        (key, value)
        for key, value in os.environ.items()
        if key.startswith("GIT_CONFIG_")
    )
    context = shell_context(
        request.cwd,
        os.environ.get("GH_REPO") or None,
        os.environ.get("GIT_DIR") or None,
        os.environ.get("GIT_COMMON_DIR") or None,
        git_config_environment,
        runtime_environment,
    )
    # Report credential exposure and unresolved protected effects before known mutation classes.
    if credential_exposure(command, context):
        return describe("CREDENTIAL_EXPOSURE")
    if unresolved_protected_effect(command, context) or unresolved_alias_transition(
        command, context
    ):
        return describe("UNRESOLVED_PROTECTED_EFFECT")
    denied = denial(command, context)
    if denied:
        return describe(
            "DESTRUCTIVE_EFFECT", denied if isinstance(denied, str) else None
        )
    return False
