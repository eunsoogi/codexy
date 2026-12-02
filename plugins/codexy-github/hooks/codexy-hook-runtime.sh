#!/bin/sh
entrypoint=${1-}
event=${2-}
kind=${3-}
case "$entrypoint" in
codexy-destructive-command.py) [ -z "$kind" ] ;;
codexy-title-check.py)
	case "$kind" in
	issue | pr | merge | shell | nested) ;;
	*) exit 1 ;;
	esac
	;;
*) exit 1 ;;
esac
case "$event" in
PreToolUse | PermissionRequest) ;;
*) exit 1 ;;
esac

# Launch from an empty environment so unrelated caller variables cannot alter policy execution.
plugin_root=${PLUGIN_ROOT-}
[ -n "$plugin_root" ] || plugin_root=${0%/hooks/codexy-hook-runtime.sh}
runtime_home=${HOME-}
runtime_user=${USER-}
set -- /usr/bin/env -i PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin HOME="$runtime_home" USER="$runtime_user"
# Prefer a system Python 3.10+ and avoid inheriting site packages or user startup hooks.
python=
for candidate in /usr/local/bin/python3 /usr/bin/python3; do
	[ -x "$candidate" ] || continue
	/usr/bin/env -i PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin HOME="$runtime_home" USER="$runtime_user" "$candidate" -I -B -c \
		'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null && python=$candidate && break
done
[ -n "$python" ] || exit 1
[ -z "${GH_REPO-}" ] || set -- "$@" "GH_REPO=$GH_REPO"
[ -z "${GIT_DIR-}" ] || set -- "$@" "GIT_DIR=$GIT_DIR"
[ -z "${GIT_COMMON_DIR-}" ] || set -- "$@" "GIT_COMMON_DIR=$GIT_COMMON_DIR"
# Forward presence only. The policy must account for external execution and
# redirected Git state without importing the caller's executable or path values.
[ "${GIT_EXTERNAL_DIFF+x}" != x ] || set -- "$@" CODEXY_PRESENT_GIT_EXTERNAL_DIFF=1
case "${GIT_PAGER-}" in
'' | cat) ;;
*) set -- "$@" CODEXY_PRESENT_GIT_PAGER=1 ;;
esac
[ "${GIT_EXEC_PATH+x}" != x ] || set -- "$@" CODEXY_PRESENT_GIT_EXEC_PATH=1
[ "${GIT_WORK_TREE+x}" != x ] || set -- "$@" CODEXY_PRESENT_GIT_WORK_TREE=1
[ "${GIT_INDEX_FILE+x}" != x ] || set -- "$@" CODEXY_PRESENT_GIT_INDEX_FILE=1
[ "${GIT_CONFIG_GLOBAL+x}${GIT_CONFIG_SYSTEM+x}${GIT_CONFIG_NOSYSTEM+x}${GIT_CONFIG_PARAMETERS+x}${GIT_CONFIG+x}" = "" ] ||
	set -- "$@" CODEXY_PRESENT_GIT_CONFIG_OVERRIDE=1
# Preserve only the bounded Git config environment that Git itself needs in linked worktrees.
if [ "${GIT_CONFIG_COUNT+x}" = x ]; then
	set -- "$@" "GIT_CONFIG_COUNT=$GIT_CONFIG_COUNT"
	case "$GIT_CONFIG_COUNT" in
	'' | *[!0-9]*) ;;
	*)
		config_index=0
		config_key_set=
		config_value_set=
		config_key=
		config_value=
		# Git numbers these paired variables from zero; cap the scan to reject hostile counts.
		while [ "$config_index" -lt "$GIT_CONFIG_COUNT" ] && [ "$config_index" -lt 65 ]; do
			eval "config_key_set=\${GIT_CONFIG_KEY_${config_index}+x}"
			eval "config_value_set=\${GIT_CONFIG_VALUE_${config_index}+x}"
			if [ "$config_key_set" = x ]; then
				eval "config_key=\${GIT_CONFIG_KEY_${config_index}}"
				set -- "$@" "GIT_CONFIG_KEY_${config_index}=$config_key"
			fi
			if [ "$config_value_set" = x ]; then
				eval "config_value=\${GIT_CONFIG_VALUE_${config_index}}"
				set -- "$@" "GIT_CONFIG_VALUE_${config_index}=$config_value"
			fi
			config_index=$((config_index + 1))
		done
		;;
	esac
fi

if [ -n "$kind" ]; then
	output=$("$@" "$python" -I -B "${plugin_root}/hooks/${entrypoint}" --event "$event" --kind "$kind" 2>/dev/null) || exit 1
else
	output=$("$@" "$python" -I -B "${plugin_root}/hooks/${entrypoint}" --event "$event" 2>/dev/null) || exit 1
fi
[ -z "$output" ] || printf '%s\n' "$output"
