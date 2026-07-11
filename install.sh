#!/usr/bin/env sh
set -eu

agent="codex"
destination=""
force=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --agent)
      if [ "$#" -lt 2 ]; then
        echo "--agent requires a value." >&2
        exit 2
      fi
      agent="$2"
      shift 2
      ;;
    --dest)
      if [ "$#" -lt 2 ]; then
        echo "--dest requires a path." >&2
        exit 2
      fi
      destination="$2"
      shift 2
      ;;
    --force)
      force=1
      shift
      ;;
    -h|--help)
      echo "Usage: sh install.sh [--agent codex|claude|gemini|generic] [--dest PATH] [--force]"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

case "$agent" in
  codex|claude|gemini|generic)
    ;;
  *)
    echo "Unknown agent: $agent. Expected codex, claude, gemini, or generic." >&2
    exit 2
    ;;
esac

if [ -z "$destination" ]; then
  case "$agent" in
    codex) destination="${CODEX_HOME:-$HOME/.codex}/skills" ;;
    claude) destination="$HOME/.claude/skills" ;;
    gemini) destination="${GEMINI_CLI_HOME:-$HOME}/.gemini/skills" ;;
    generic) destination="${AGENT_SKILLS_HOME:-$HOME/.agents/skills}" ;;
  esac
fi

repo_root="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
source_dir="$repo_root/daily-work-planner"

if [ ! -f "$source_dir/SKILL.md" ]; then
  echo "Cannot find SKILL.md at $source_dir/SKILL.md. Run this script from the repository root." >&2
  exit 1
fi

mkdir -p "$destination"
destination_abs="$(CDPATH= cd -- "$destination" && pwd)"
target="$destination_abs/daily-work-planner"

if [ -e "$target" ]; then
  if [ "$force" -ne 1 ]; then
    echo "Target already exists: $target. Re-run with --force to replace it." >&2
    exit 1
  fi
  case "$target" in
    "$destination_abs"/daily-work-planner)
      rm -rf "$target"
      ;;
    *)
      echo "Refusing to remove target outside destination: $target" >&2
      exit 1
      ;;
  esac
fi

cp -R "$source_dir" "$target"

echo "Installed Daily Work Planner skill for '$agent' to:"
echo "$target"
echo ""
case "$agent" in
  codex) echo 'Restart Codex, then use: Use $daily-work-planner to plan my work session.' ;;
  claude) echo 'Start or reload Claude Code, then use /daily-work-planner or ask it to plan a work session.' ;;
  gemini) echo 'In Gemini CLI run /skills reload, then ask it to plan a work session.' ;;
  generic)
    echo "Point your agent at one of these entrypoints:"
    echo "  - $target/AGENTS.md  (generic agent instructions)"
    echo "  - $target/SKILL.md   (Agent Skills format)"
    ;;
esac
