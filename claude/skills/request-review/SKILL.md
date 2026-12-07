---
name: request-review
description: Open a pull request with gh for a teammate or maintainer to review, together with one review of line comments on the diff that tell the reviewer where to look hardest and why, and reviewers proposed from who wrote and reviewed the changed code. Writes the PR title and description, the comments as text anchors, and a script the user runs outside the sandbox. Use whenever the user asks to open, create or prepare a PR or draft PR, to "request review", to add line or inline comments that guide, steer or give reviewers a running start, to pick or add reviewers, to write a "script that creates the PR", or to refresh a PR's description and its comments after a force-push or rebase. Not for reviewing someone else's PR (code-review, hunk-review) or for an agent's tuios worktree (tuios review).
---

# Request review

The user opens PRs with a description plus a set of line comments posted as
one review, pointing teammates at the parts that need the most careful
reading. Reviewers have said this works well. Inside the sandbox `gh` cannot
push or write to private repos, so the agent prepares everything and the user
runs one script.

The bundled script, `scripts/request-review.sh` in this skill's folder
(`~/.claude/skills/request-review/scripts/request-review.sh`), does the GitHub
part. The agent writes two files for it and checks them with `--dry-run`.

## 1. Make the branch reviewable

Before writing anything, look at `git log origin/<base>..HEAD` and the diff
the reviewer will get.

- **Only the feature in the diff.** A commit for test setup, tooling or an
  unrelated fix does not belong in what teammates review. Propose splitting it
  off: onto the base branch first (with `[skip ci]` in its message if CI need
  not run), then rebase the feature branch onto it. The user pushes the base
  branch; don't write a push-to-master step into the script.
- **History as the user wants it to look**: usually one or a few commits by
  the user. Offer to squash iteration commits.
- **No agent attribution** in commits, code, description or comments:
  grep the diff, the messages and your drafts for
  `claude|anthropic|cursor|copilot|codex|co-authored-by` and rewrite hits.
- **Signed commits.** If a commit is unsigned, give the user
  `resign-commits <remote>/<base>` to run (see AGENTS.md).
- **Clean tree, on the branch.** Comments are anchored to HEAD. Never check out
  another ref in the user's working tree to measure or build something; use a
  separate worktree in the scratchpad, so a stopped script can't leave them on
  a detached HEAD.

## 2. Write the files

Put them in a git-ignored folder **inside the repo**, `.tmp/pr-<slug>/`
(slug: the Jira key or task, e.g. `pr-cds-5213`). The user runs the script
from their own shell, outside the sandbox, where the session scratchpad is an
awkward path. Check `git check-ignore -q .tmp/x`; if it isn't ignored, add
`.tmp/` to `.git/info/exclude` (not to `.gitignore`, which would become part
of the diff).

### `body.md`: title and description

First line `# <title>`, the rest is the description. Follow the repo's PR
template (`.github/pull_request_template.md`) and its title convention (look
at merged PR titles with `git log --oneline origin/<base>`).

- Write it as if the PR were opened fresh, describing the change as it now
  stands. Don't mention approaches tried and dropped or how many rounds it took.
- Reference the Jira key (`CDS-1234`) in the title or body. The nsbno repos
  autolink `CDS-` keys, so a bare key is enough there; elsewhere add a link.
- Say how to verify, what was tested and what wasn't.
- Say decisions that are the team's own as the team's own. Don't defer to a
  partner ("align with X on the format") for a call that is ours.
- No customer or partner names in a public repo.

### `comments.json`: the review

```json
{
  "body": "Pointers for the review. The change is the three call sites of `ownOr` in `holdToPane`; the rest is the test and its control.",
  "comments": [
    {
      "path": "src/waf/validate.ts",
      "anchor": "const bytes = utf8Length(searchString)",
      "body": "**Focus: bytes or characters.** The API reference says 200 bytes, the quotas page 200 characters. This counts UTF-8 bytes, the stricter reading. OK to stay strict?"
    }
  ]
}
```

- `anchor` is a literal piece of the line at HEAD; the script turns it into a
  line number, so the file survives rebases. Pick text unique in the file, or
  add `"nth": 2` for a later occurrence. The line must be inside the diff
  (a changed line or within three lines of one): GitHub refuses others.
- `body` (the review summary) tells the reviewer where the real change is and
  what is only scaffolding, test or move.

What makes a good comment, from the PRs that went well:

- **Point at risk and decisions**, not at what the code plainly says. Where a
  reviewer should read meticulously: a security boundary, an edge case, a
  behaviour change hidden in a refactor, a new public API, a choice between
  two readings of a spec.
- **Ask the question you want answered.** "Is the constructor the right place,
  or would you rather have `addValidation`?" gets a reply; a statement gets a
  thumbs-up.
- **Give the why and the evidence**: the doc quoted, the alternative weighed,
  the test that covers it. Name tests and functions in backticks.
- **Label moves and pure refactors** so reviewers can skim them ("Moved out of
  `BookingListTable.tsx` so both lists share it").
- Roughly 4 to 10 comments. A comment on every hunk drowns the important ones.
- A leading `**Focus: <topic>.**` helps when the review spans many files.
- If the change was discussed in a Hunk or tuios review session, digest the
  notes that still matter into comments.

## 3. Show the drafts

Open `body.md` with the `draft-pane` skill. For the comments, render a
markdown preview (`.tmp/pr-<slug>/comments-preview.md`, not the raw JSON):
per comment a heading `path:line`, the surrounding lines of the diff in a
```diff fence, then the comment. Open it in a second pane below the first.
Revise from the user's notes in the same files.

## 4. Dry run, then hand over

Run the dry run yourself; it makes no GitHub call:

```sh
~/.claude/skills/request-review/scripts/request-review.sh open .tmp/pr-<slug> --dry-run
```

Fix any `anchor not found` or `outside the diff` it reports, and pass the
reviewers you propose to the dry run too, so its `Reviewers:` line shows them.
Then give the user the command, ready for the `!` prefix:

```sh
! ~/.claude/skills/request-review/scripts/request-review.sh open .tmp/pr-<slug> --push --reviewer <login> --reviewer <login>
```

### Reviewers

Propose one to three people who know the code the PR changes, and say why
each, so the user can drop or swap names before running the command:

- **Who wrote and reviewed this code.** List the merged PRs that touched the
  changed paths (`git log --format='%s' origin/<base> -- <path>` gives the PR
  numbers), then read each one's author and reviewers:
  `gh pr view <N> --json author,reviews`. Weigh PRs that changed the code's
  behaviour above repo-wide chores (dependency bumps, tooling moves) that only
  passed through it, and skip release bots.
- **Whose change this one follows from.** When the PR fixes or adapts to an
  earlier PR, its author knows why it changed.
- **Leave out** the user, and anyone `CODEOWNERS` already requests on its own;
  name those in the summary so the user knows who else gets the request.
- For a private repo the agent's `gh` cannot read, use `git log` authors on
  the changed paths instead, and say the logins are guesses from commit names.

`--reviewer` takes a user login or `org/team`, repeated or comma-separated.
The script requests the reviews after posting the line comments, so they are
in place when the notification arrives; on a PR that is already open it adds
the reviewers too.

### Other options

- `--draft` opens a GitHub draft, which does not notify `CODEOWNERS` until it
  is marked ready. Use it only when the user wants a GitHub draft or the repo
  works that way; "draft a PR" usually means "prepare one".
- `--push` pushes the branch with `-u`; leave it out when the user pushes
  themselves, e.g. a `--force-with-lease` after a rebase. Without `--push`
  the script stops if origin's branch is not at HEAD.
- `--base B` when the base is not the default branch.
- `--repo owner/repo` and `--head owner:branch` for a PR from a fork to an
  upstream (e.g. `--repo Gaurav-Gosain/tuios --head jonasws:fix/x`).

The script reuses an open PR for the branch and skips the review when it finds
its own marker, so running it twice is safe.

If the work has a Jira issue, offer to link the PR on it and move it to
review (`twg`; for the link pass `--application-name GitHub
--application-type com.github`, see AGENTS.md).

## 5. After a force-push

When the branch changes after the review was posted, edit `body.md` and
`comments.json` to match, dry-run, and give the user:

```sh
! ~/.claude/skills/request-review/scripts/request-review.sh update .tmp/pr-<slug>
```

`update` replaces title and description, resolves the user's own unresolved
threads that GitHub marks outdated, and reposts those whose text is unchanged
in `comments.json` on their current lines. A comment whose wording you
changed is resolved but not reposted; if it should stay, tell the user to run
`open` on a folder holding just that comment, or post it by hand.
Other people's threads are never touched.
