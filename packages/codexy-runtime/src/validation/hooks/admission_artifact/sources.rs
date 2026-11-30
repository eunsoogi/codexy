#[derive(Clone, Copy, Debug)]
pub(super) struct Source {
    pub(super) path: &'static str,
    pub(super) contents: &'static str,
}

macro_rules! source {
    ($path:literal) => {
        Source {
            path: $path,
            contents: include_str!(concat!(
                "../../../../../../plugins/codexy-github/hooks/",
                $path
            )),
        }
    };
}

pub(super) const LAUNCHERS: &[Source] = &[
    source!("codexy-hook-runtime.sh"),
    source!("codexy-destructive-command.sh"),
    source!("codexy-destructive-command.cmd"),
    source!("codexy-title-check.sh"),
    source!("codexy-title-check.cmd"),
];

// This is the one compile-time source map. The runtime closure derives which
// pinned files the shipped entrypoint actually imports.
pub(super) const POLICY_SOURCES: &[Source] = &[
    source!("codexy-destructive-command.py"),
    source!("codexy-title-check.py"),
    source!("codexy_policy/__init__.py"),
    source!("codexy_policy/envelope.py"),
    source!("codexy_policy/destructive_command.py"),
    source!("codexy_policy/title_check.py"),
    source!("codexy_policy/title_api.py"),
    source!("codexy_policy/title_graphql.py"),
    source!("codexy_policy/title_merge.py"),
    source!("codexy_policy/title_nested.py"),
    source!("codexy_policy/title_nested_fields.py"),
    source!("codexy_policy/title_nested_parser.py"),
    source!("codexy_policy/title_nested_shell.py"),
    source!("codexy_policy/title_shell.py"),
    source!("codexy_policy/titles.py"),
    source!("codexy_policy/execution_context.py"),
    source!("codexy_policy/execution_context_types.py"),
    source!("codexy_policy/execution_filesystem.py"),
    source!("codexy_policy/executable_digest.py"),
    source!("codexy_policy/executable_identity.py"),
    source!("codexy_policy/filesystem_state.py"),
    source!("codexy_policy/git_command.py"),
    source!("codexy_policy/git_command_options.py"),
    // Keep the local preflight classifier in the pinned destructive-hook closure.
    source!("codexy_policy/git_local_preflight.py"),
    source!("codexy_policy/git_options.py"),
    source!("codexy_policy/invocation.py"),
    source!("codexy_policy/invocation_options.py"),
    source!("codexy_policy/invocation_wrappers.py"),
    source!("codexy_policy/repository.py"),
    source!("codexy_policy/repository_aliases.py"),
    source!("codexy_policy/shell_destructive.py"),
    source!("codexy_policy/shell_destructive_opaque.py"),
    source!("codexy_policy/shell_destructive_policy.py"),
    source!("codexy_policy/shell_entry.py"),
    source!("codexy_policy/shell_evaluator.py"),
    // Keep credential classification available inside the packaged shell evaluator.
    source!("codexy_policy/shell_credentials.py"),
    source!("codexy_policy/shell_git.py"),
    source!("codexy_policy/shell_heredoc.py"),
    source!("codexy_policy/shell_opaque.py"),
    source!("codexy_policy/shell_reflog.py"),
    // Keep the parser's split redirection implementation inside the packaged import closure.
    source!("codexy_policy/shell_redirections.py"),
    source!("codexy_policy/shell_segments.py"),
    source!("codexy_policy/shell_builtins.py"),
    source!("codexy_policy/shell_brace_expansion.py"),
    source!("codexy_policy/policy_diagnostics.py"),
    source!("codexy_policy/shell_context.py"),
    source!("codexy_policy/shell_groups.py"),
    source!("codexy_policy/shell_sequence.py"),
];
