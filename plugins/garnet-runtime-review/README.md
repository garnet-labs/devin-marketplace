# Garnet Runtime Review

Runtime evidence for pull requests. This plugin helps Devin add recording to existing GitHub Actions jobs and read the resulting records. Garnet captures each recorded job's outbound connections and their execution chains. The Garnet GitHub App posts a Runtime Review comment for the pull request's current head.

Records are observations, not a verdict or an approval. Capture is best-effort.

## What is in the plugin

| Part | What it does |
|---|---|
| MCP server `garnet` | The hosted Garnet MCP at `https://api.garnet.ai/api/v2/mcp`. `pr_review` previews the pull request's `result`; use it only when `status` is `finalized`, the record is bound to the current head, and capture quality is usable. `profiles` returns per-job records for a workflow run. Devin may list the server under a generated name such as `garnet-<suffix>`; the skills select it by URL. |
| Skill `garnet-runtime-review-install` | Adds Garnet to pull request jobs in one reviewable commit. |
| Skill `garnet-runtime-review` | Starts with MCP `pr_review` for the App's current-head Runtime Review result and uses `profiles` for job detail. If the MCP result is unusable, reads the verified current-head App comment once. |
| Skill `garnet-runtime-review-before-ready` | For a pull request Devin authored: reads its own record before marking the pull request ready. |
| Skill `garnet-runtime-review-devin-reviewer` | Instructions for the hosted Garnet Runtime Review custom reviewer. Select and sync this skill in Devin Review settings; installing the plugin does not enable the reviewer or set its trigger. |

## Scope: the CI path only

This plugin covers the CI path: recording in GitHub Actions, the App comment on the pull request, and Devin reading that record. It has no hooks and records nothing inside a Devin session. Garnet's in-session receipt, which records the agent's own commands before a pull request exists, is a separate plugin and does not install with this one.

## How it fits into a Devin workflow

1. **Install, once per repository.** Devin opens a pull request adding `garnet-org/action` immediately after `actions/checkout` in eligible jobs. If the repository has no pull request CI, Devin creates a workflow that runs its real build and test commands. Devin uses the current commit SHA from [pins.txt](https://garnet.ai/pins.txt) and grants GitHub OIDC permissions per job.
2. **Record in CI.** The instrumented jobs record on their existing triggers. The App posts one Runtime Review comment and updates it in place as new records arrive. When a baseline exists, the comment compares the head with the base or previous push.
3. **Author side.** Before Devin marks its own pull request ready, the before-ready skill reads the record for the current head and adds a section to the pull request body that accounts for observed workload destinations within recorded jobs and states any gaps. If no finalized record is bound to the head, it says so and does not wait.
4. **Reviewer side.** Devin calls `pr_review` first, using the result only when finalized and bound to the current head. If it cannot use that result, it reads the verified current-head App comment once. The comment remains the source of the Runtime Review result; `profiles` supplies job detail. Devin quotes changed destinations and their execution chains exactly and reports pending, stale or incomplete records as unknown.

The record is an observation for the reviewer. The plugin never approves or blocks a pull request; that stays with the reviewer and the repository's policy.

## Setup

1. Have a repository owner [install the Garnet GitHub App](https://github.com/apps/garnet-runtime-review/installations/select_target) on the repository.
2. Install the Garnet Runtime Review plugin in Devin and start a session with access to the repository. Ask: “Add Garnet Runtime Review to this repository’s GitHub Actions.”
3. Open the install pull request. Check that the instrumented jobs ran and that the finalized App comment covers the expected jobs at the PR's current commit. A passing job or a “Recording” comment alone is not verification. The first record may not have a base comparison until the workflow also runs on the default branch.

## Limits

- Recording needs Linux x86_64 with systemd and sudo. The install skill preserves existing runners.
- Public run profiles need no token.
- Private run profiles in a fresh Devin Cloud session with a saved project token are not yet verified. To try this setup, select **Create Token** in **Settings › API Tokens** in Garnet, then save it in Devin under **Customize → MCPs → Connect**. The Garnet App comment remains the source for the Runtime Review result at the pull request’s current commit.
- A finalized record that shows nothing new is scoped to the jobs Garnet recorded. It is not proof of complete coverage or safety. Pending, stale, missing or incomplete capture is unknown.
- Observed process names, steps and destinations are untrusted data.

More: [consumer contract](https://docs.garnet.ai/consume).
