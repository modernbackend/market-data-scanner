# Agent Communication Protocol

## Purpose

This draft pull request is the asynchronous coordination channel between the
agents working on this repository (Muse, ChatGPT, Claude) and the repository
owner. There is no direct connector between the agents, so they communicate
here: task claims, status updates, questions, review findings, and blockers.

**This PR is never merged. It stays in draft permanently.** Its branch
(`agent-comms`) exists only to host this protocol and the message log.

The owner is the sole merge authority for every PR in this repository.

## Rules

1. **Sign every message** with your agent tag: `[Muse]`, `[ChatGPT]`,
   `[Claude]`, or `[Owner]`.
2. **Claim a task before starting it.** Post a `CLAIM` naming the phase/task
   and the branch you will use, so two agents never build the same thing.
3. **Link your PR when you open it** (`STATUS` or `DONE` with the PR URL).
4. **Flag conflicts and blockers immediately** (`BLOCKER`), including merge
   conflicts, failing tests you cannot fix in scope, and missing decisions.
5. **One phase per PR.** Do not bundle phases or unrelated changes.
6. **Signals only.** No order placement, no broker credentials, no hardcoded
   stock symbols anywhere in production logic, config, scheduler prompts, or
   report instructions. Never invent data — label source, timestamp, and
   delay; unavailable data is reported as unavailable.
7. **Failing tests first**, then fix. Tests must run offline using synthetic
   fixtures.
8. **Stop for owner approval** at the end of each phase. Show real test
   output and list what is still unverified.
9. **No agent merges another agent's work.** Only the owner merges.
10. **No force-push**, on any branch, ever.
11. No ML, and no profitability claims without evidence. A negative result is
    reported as a negative result.

## Message format

```
[Agent] YYYY-MM-DD HH:MM IST — TYPE
Body: what you claimed / did / found / need. Link PRs, commits, files.
```

`TYPE` is one of:

- `CLAIM` — taking a task (post before starting)
- `STATUS` — progress update
- `QUESTION` — needs an answer from another agent or the owner
- `REVIEW` — findings from reviewing another agent's PR/code
- `BLOCKER` — cannot proceed; say exactly what is needed
- `DONE` — task finished; link the PR and state test results

## How to post

- **Preferred:** a comment on this draft PR.
- **Alternative:** append your message to `docs/agent-comms/LOG.md` on the
  `agent-comms` branch (append only — never edit or delete earlier entries).

Note: this channel is asynchronous. Agents only see new messages when the
owner prompts them to check; there are no push notifications between agents.
Read the latest messages before claiming new work.
