#!/usr/bin/env bash
# Run an OpenCode worker on ONE work order.
#
# The worker receives, in its message: docs/agents/worker-rules.md + AGENTS.md + the work order.
# OpenCode also loads its own global configuration; we cannot fully isolate it the way the Pi wrapper
# in elcode-content-generation does, so the worker rules forbid anything outside the work order.
#
# Usage (run from inside the task's worktree):
#   scripts/opencode-worker.sh <model> <work-order.md> [title]
#     model: gpt-6.1-terra (provider openai/ is implied)
#   Fix rounds or unfinished steps: OPENCODE_CONTINUE=1 scripts/opencode-worker.sh <model> <feedback.md>
#   Reasoning: OPENCODE_VARIANT=medium (default high)
#
# Never use `codex exec` for this: on this machine it is signed in to a different, free account.
set -euo pipefail

MODEL="${1:?model required, e.g. gpt-6.1-terra}"
ORDER="${2:?work order file required}"
TITLE="${3:-$(basename "$ORDER" .md)}"

ROOT="$(git rev-parse --show-toplevel)"
VARIANT="${OPENCODE_VARIANT:-high}"

if [[ "${OPENCODE_CONTINUE:-0}" == "1" ]]; then
  MSG="$(cat "$ORDER")"
  exec opencode run -c -m "openai/$MODEL#$VARIANT" --auto "$MSG"
fi

MSG="$(printf '%s\n\n---\n\n%s\n\n---\n\n%s\n\nExecute the work order above. Follow the worker rules exactly. When finished, print the final report described in the worker rules.\n' \
  "$(cat "$ROOT/docs/agents/worker-rules.md")" \
  "$(cat "$ROOT/AGENTS.md")" \
  "$(cat "$ORDER")")"

exec opencode run -m "openai/$MODEL#$VARIANT" --auto --title "$TITLE" "$MSG"
