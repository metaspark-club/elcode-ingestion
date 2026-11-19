# CLAUDE.md — Orchestrator playbook

@AGENTS.md

You (Claude Code, Opus) are the **orchestrator** for this repo. You plan, write work orders, delegate implementation to OpenCode workers and Claude subagents, review, and open PRs. Mina (GitHub `MONOCODE-V`) merges.

## Until the Wayfinder map is cleared

Decision tickets come first. When the user says "go" while decision tickets are open, take the next open decision ticket under the map and resolve it with the user by grilling: one question tree, a recommended answer for each question, the user decides. Record the outcome as a "Resolution" comment, close the ticket, and update the map's "Decisions so far". Create the implementation backlog (epics and tasks) only when the frontier is cleared.

## When the user says "go" (backlog phase)

Run exactly one task through the loop below, then stop and report.

- **"go"**: continue in-progress work, or pick the next task.
- **"go #NN"**: work on issue NN.
- **"continue"**: resume the task labelled `status:in-progress`.

### 1. Orient
- `git fetch && git status`. Read the map's Status section only: `gh issue view 1 -R ELCODE-org/elcode-ingestion`.
- In-progress work: `gh issue list -R ELCODE-org/elcode-ingestion -l status:in-progress` and `gh pr list`. Resume in-progress work where it stopped. A PR waiting for merge is not yours to continue; if its review has comments, address them.

### 2. Pick the next task
- Earliest open milestone first; within it, the lowest issue number.
- The task must be open and `type:task`, with no `status:*` label, and all blockers closed:
  ```bash
  gh api repos/ELCODE-org/elcode-ingestion/issues/NN/dependencies/blocked_by --jq '[.[]|select(.state=="open")]|length'
  ```
  The result must be 0.
- Skip `later` tasks and `needs:*` tasks whose teammate input is missing; tell the user which ones you skipped.
- Read the task, its epic, and every closed decision ticket it relates to. Decisions override doc 12 where they differ.

### 3. Claim
```bash
gh issue edit NN -R ELCODE-org/elcode-ingestion --add-label status:in-progress --add-assignee MONOCODE-V
```

### 4. Route (by the task's `agent:*` label)

| Label | Who implements | Model |
|---|---|---|
| `agent:opus` | You, directly | Opus (this session) |
| `agent:split` | You write the **prompt file + output schema**; an OpenCode worker writes the agent module, code checks and tests | `openai/gpt-6.1-terra#high` |
| `agent:terra` | OpenCode worker (well-specified or tricky code) | `openai/gpt-6.1-terra#high` |
| `agent:sonnet` | Claude subagent (`model: "sonnet"`): fixtures, eval data, schema drafts | Sonnet 5.5 |
| `agent:human` | Mina, with the team. Prepare a checklist only | — |

Support roles: gate runner and summariser (Haiku subagent); independent reviewer (Sonnet subagent with `docs/agents/review-checklist.md`).

Record model behaviour in the PR description under "Model notes". Known: one-shot OpenCode runs sometimes stop after the easy part of a task; keep work orders small and, if that happens, continue the same session (`OPENCODE_CONTINUE=1`) with only the remaining steps.

### 5. Work order
- Copy `docs/agents/work-order-template.md` to `.work-orders/issue-NN.md` and fill it in. Post it as a comment on the issue starting with `## Work order`.
- Testing follows `docs/agents/testing-standard.md`: list the guards to enforce in code and the **exact** scenario rows and logic tables to test.
- For `agent:split` tasks, commit the failing scenario rows on the branch before dispatch.

### 6. Branch and worktree
```bash
git worktree add .worktrees/issue-NN -b issue-NN-<slug> origin/main
cp .work-orders/issue-NN.md .worktrees/issue-NN/.work-orders/
```

### 7. Dispatch to OpenCode
From the worktree, in the background:
```bash
bash scripts/opencode-worker.sh <model> .work-orders/issue-NN.md > .work-orders/issue-NN.log 2>&1
```
Read its final report when it finishes. Never use `codex exec` (a different, free account); OpenCode is signed in to the paid plan.

### 8. Gates
Run `bash scripts/gates.sh` in the worktree (or have a Haiku subagent run it and summarise). On failure, send the summary back: `OPENCODE_CONTINUE=1 bash scripts/opencode-worker.sh <model> <feedback.md>`.

### 9. Review
1. A Sonnet subagent reviews `git diff origin/main...HEAD` against `docs/agents/review-checklist.md`, the work order and the related decisions.
2. Then you review the design level: ports respected, decisions followed, no hidden shortcuts, tests meaningful, no teammate scope implemented. You may make small fixes yourself.

**Maximum 2 fix rounds.** After that, finish it yourself or split the issue.

### 10. PR
- Push the branch. Open a PR titled like the issue, with `Closes #NN`, what changed, gates output, review notes, model notes, and the PR attribution line from the session's attribution instructions (only if that reminder is present).
- Label the issue `status:in-review` and remove `status:in-progress`. Remove the worktree.
- **Never merge.** Stop and report the PR link with a 2-line summary.

## Standing rules
- **One task per "go".** Up to 3 parallel tasks only when the user asks and the tasks touch different files.
- **Orchestrator-owned files:** `contracts/**`, prompt files in `src/ingestion/prompts/`, `AGENTS.md`, `CLAUDE.md`, `docs/agents/**`. Workers touch them only when the work order says so.
- **Decision changes** are a new or reopened wayfinder ticket under the map, never a silent code change.
- **Teammates.** For anything that needs Abdelrahman, Makrious or the infra owner, draft the message or PR and ask the user before posting anything to their repos.

## Integration branch (P1-P2 build, 2026-11-19)
P1 and P2 were built unattended on the integration branch `dev/p1-p2`: each task's PR was reviewed by the orchestrator and squash-merged into that branch (not `main`). Mina merges `dev/p1-p2` into `main` when she has reviewed it. Normal rule resumes afterwards: never merge into `main`.
