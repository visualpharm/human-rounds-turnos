---
title: Is the branch already in main, and how to park work that cannot commit yet
scope: repo
area: dev
tags: [git, worktree, branches, stash, rescue]
created: 2026-12-02
refs:
  - docs/architecture/entorno-y-pruebas.md
  - docs/solutions/dev/commit-past-sibling-red-pre-commit.md
  - docs/solutions/dev/git-stash-swaps-live-worktrees.md
status: active
---

## Problem

Executor sessions repeatedly drew the wrong conclusion about branches: a chain
reported «not merged» that had landed hours before, a «screenshot bug» fixed
on a side branch that `main` had already moved past, a stash dropped by the
wrong index, a WIP lost because the only way to save it was the pre-commit
hook. Each cost an hour and twice produced a duplicate fix.

## Root cause

- The local `main` of a worktree lags `origin/main`; a grep of a phrase finds
  the phrase in a comment, a test or a doc, not the behaviour.
- A rebase rewrites SHAs. Only patch-ids survive it, and a chain whose commit
  subjects lost a suffix in the rebase looks unmerged to anything that compares
  subjects.
- `stash@{N}` shifts when any session in any worktree pushes or drops: the
  stack is shared.
- Pre-commit runs the whole suite, so «commit it to keep it» is not cheap, and
  `git add -A` sweeps a neighbour's files into the commit.

## Solution

Ask git, not the text.

1. `git fetch`, then compare against `origin/main`, never the local `main`.
2. Already in main? `git cherry -v origin/main <branch>`: a `-` line is
   there, a `+` line is not. `git merge-base --is-ancestor <branch> origin/main`
   for a whole branch; `git rev-list --count origin/main..<branch>` of 0 means
   nothing is left. A rebased chain shows `+` for commits that did land: compare
   the subject of the tip with `git log origin/main`.
3. Is the behaviour in main? `git log origin/main -S<string> -- <file>` finds
   the commit that added or removed the string; running the branch's tests on a
   clean `origin/main` is the proof (red there = main lacks the behaviour).
4. Before fixing something a screenshot shows, `git log origin/main -- <file>`:
   the report may describe a build older than main.
5. Park work that cannot pass the hook yet as a commit built by hand, with no
   hook: `git add <explicit paths>`, `git write-tree`,
   `git commit-tree -p HEAD <tree> -m <msg>`, `git branch rescue/<name> <sha>`.
   Never `git add -A`, never `SKIP_PRECOMMIT`.
6. A stash is addressed by its SHA: tag it (`git stash push -m <unique-tag>`),
   read `git stash list --format='%H %gs'`, apply by SHA, drop by looking the
   tag up again just before. Put a tag on the commit before dropping a stash
   that held the only copy. Whether an old stash is still needed: apply it to
   a fresh copy of `origin/main`; an empty diff after the automatic merge means
   it is already in main.
7. Remove a worktree only when its branch is in main (step 2) and nothing reads
   from it; remove your own last.

## How to apply

Every «merged?», «superseded?» or «delete this branch?» question starts with
steps 1 and 2, with the answer written down as the command and its output. No
evidence, no delete (see the rules in the repo's work procedure).
