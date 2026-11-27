# AGENTS.md — AI Development Instructions for Basewise

Follow these rules strictly for all tasks in this repository:

## Context & Verification
- Read `BASEWISE_PROJECT_CONTEXT.md` before starting project tasks.
- Inspect the relevant source files before proposing or making changes. Documentation is context, not a substitute for verifying actual implementation.
- Understand the existing architecture before proposing any redesign.

## Scope & Change Discipline
- Work only on the task explicitly assigned; ask for approval before expanding task scope.
- Preserve the existing Basewise roadmap and milestone order.
- Do not implement unrelated features, duplicate existing functionality, or unnecessarily modify files outside task scope.
- Do not change architecture, dependencies, API contracts, or database structure without explicit user approval.
- Before implementation on non-trivial tasks, explain the proposed plan and wait for confirmation if needed.

## Security & Database Safety
- Never read, print, expose, commit, or unnecessarily modify `.env` files, secrets, API keys, passwords, tokens, or database credentials.
- Never perform destructive database operations (`DROP`, `DELETE`, `TRUNCATE`, `ALTER`, schema mutations, etc.).

## Testing & Reporting
- After implementation, run the relevant tests and report the actual observed results (including scope and any failures or skipped live-DB tests).
- Never claim tests passed unless you actually executed them after your final edit and observed them pass.
- Clearly report changed files, key decisions, issues encountered, and any remaining work.
- Do not commit or push to Git/GitHub unless explicitly instructed by the user.
