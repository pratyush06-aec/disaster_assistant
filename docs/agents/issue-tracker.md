# Issue tracker: GitHub

Issues and specs for this repo (`pratyush06-aec/murf-livekit-starter`) live as GitHub issues via the `gh` CLI, with local markdown under `.scratch/<feature-slug>/` as an offline/sandbox fallback when `gh` cannot reach GitHub.

## Conventions (GitHub)

- **Create an issue**: `gh issue create --title "..." --body "..."`.
- **Read an issue**: `gh issue view <number> --json number,title,body,labels,comments`.
- **List issues**: `gh issue list --state open --json number,title,body,labels,comments`.
- **Comment on an issue**: `gh issue comment <number> --body "..."`.
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`.
- **Close**: `gh issue comment <number> --body "..."`, then `gh issue close <number>`.

File issues only into `pratyush06-aec/murf-livekit-starter` (never into `murf-ai/murf-livekit-starter` upstream or skill source repos).

## Offline / Sandboxed Fallback (`.scratch/`)

- One feature per directory: `.scratch/<feature-slug>/`
- Spec: `.scratch/<feature-slug>/spec.md`
- Tickets: `.scratch/<feature-slug>/issues/<NN>-<slug>.md` with `Status:` near the top.

## Pull requests as a triage surface

**PRs as a request surface: no.**
