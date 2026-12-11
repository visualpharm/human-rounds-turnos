# Development environment and tests: the detail moved out of CLAUDE.md

`CLAUDE.md` keeps the rule of each item below (what to run, what is forbidden) and links here for the rest. The text below is the former `CLAUDE.md` wording, moved on 2026-11-06 to keep that file under its size limit (`tests/test_claude_md_size.py`).

## Postgres lanes

- Postgres: two local lanes on the dev machine, both loopback-only. `DATABASE_URL` (app/dev lane) is the Homebrew Postgres on `localhost:5432` — trust-auth, so its password is a non-secret placeholder. `TEST_DATABASE_URL` (test lane, what `_dbtest.py` runs against) is HSI's `postgresql` docker container on `127.0.0.1:5433` — SCRAM auth, vault-managed; see CLAUDE.local.md. Schema auto-creates.

## The test lane and the hub (`colima`)

Rule in `CLAUDE.md`: start the test lane only with `bash scripts/test-db-up.sh`. Why:

> The hub stops every process carrying a session's `HUB_TREE` stamp when that executor is retired (`end_tree`), and a hostagent started from an executor's shell inherits it: the VM and the test Postgres die with the executor, under everyone else's pre-commit (28.10: four stops). The script strips the stamp. Detail → [colima-dies-with-the-executor.md](../solutions/dev/colima-dies-with-the-executor.md)

The lane's disk (2026-11-07: the VM disk at 100%, every routes tier red with DiskFull). `scripts/lane_janitor.py` runs from `test-db-up.sh` and from `pre-commit.sh` before the routes tier and never fails either one. It drops idle `sana_turnos_test_<suffix>` databases older than a day, without FORCE, and then runs `colima ssh -- sudo fstrim -av`, so the freed blocks go back to the Mac. Past 85% full it prints the steps to free the disk. The routes runner reclaims the databases of a run whose runner pid is gone after 5 minutes rather than 2 hours (`_routes_fixture._DEAD_RUNNER_GRACE_SECONDS`): pre-commit's reaper KILLs the runner 10 s after TERM, often before the runner's own drop. A disposable Postgres container anywhere on this VM is removed with `docker rm -f -v` or `docker stop`. A bare `docker rm -f` of a `--rm` container skips its auto-remove and leaves its anonymous data volume; that is how 281 volumes from Lira's local CI filled the disk. Tests: `tests/test_lane_janitor.py`, `tests/test_test_db_up.py`, `tests/test_routes_run_isolation.py`.

## Browser e2e (`npm run e2e`)

Workers, retries and the failure artifacts (the fixed part of the `CLAUDE.md` line is the flaky-fails rule):

> One worker per core for a bare run (`PW_WORKERS`; local-ci, the `e2e-asgi` profile and the GitLab e2e job cap it at 4), `retries: 2`, and a test that fails once and passes on a retry still FAILS the run (`PW_FAIL_ON_FLAKY=0` lets it pass; the HTML report in `playwright-report/`, and in `test-results/` the screenshot and page snapshot of every failed attempt and the trace of the first retry, stay).

The specs, the config and the fixtures:

> `npm run e2e` is **@playwright/test** (`playwright.config.mjs`; specs `tests/e2e/*.spec.mjs`; fixtures `tests/e2e/lib/fixtures.mjs` on top of `lib/harness.mjs`)

Running one file, and the developer variant:

> One file: `python3 scripts/turnos_managed_exec.py --profile e2e-focused --test tests/e2e/<name>.spec.mjs` (one worker). A bare `npx playwright test` fails with «no TEST_DATABASE_URL»: only the managed executor hands the lanes over. `npm run e2e:dev` skips instead of failing when Chromium/Postgres are missing.

## Backend shards

> A test helper that connects or hashes per row is what made the heaviest files slow, not the files.

## Reference-pack tests

> The tests that read the reference deployment's real data (`tests/_packtest.py`) skip in every managed profile, which scrubs the environment. `--profile backend-reference-pack` (local-ci's «reference-pack» surface) runs them with the private pack: `scripts/run_reference_pack.py` looks for the private data repository's `packs/` beside the checkout, never in caller input, and runs each file that selects the pack on a database of its own; `--test tests/test_x.py` runs one. A machine without the pack prints `reference pack: not on this machine, N files skipped` and passes. The pack's catalog is the hospital team's own edits and moves, so these tests choose their subject by data shape (a service of a given mode, a doctor at two centers), never by a real name: the public tree must not carry one (`test_public_tree_hygiene`).

## Coverage floors

> `coverage` comes from `scripts/requirements-ci.txt` (CI only) and c8 from `npm ci`; in CI both are required, on a developer machine `ci_local.sh` skips the measurement with a loud warning when one is missing (`TURNOS_COVERAGE=0` skips it on purpose). The frontend test count has its own floor, `min_js_tests`.

## Generated snapshots

What `tests/snapshots.json` holds (the sentence after «holds the values tests compare with what the code produces:»):

> holds the values tests compare with what the code produces: one hash per server-rendered page with the content-hashed asset URLs masked (the URLs themselves are checked against the files), the route census counters, who owns each table (a module's `db_tables`, else platform), the connector list, and the permission each admin route needs. After

## Storybook

> A panel screen is only story-able once its render lives in a module that owns its own `css` string; extracting the module IS the work. Config in `.storybook/`, stories in `stories/`. Visual regression → Chromatic (`npm run chromatic`, skips itself without `CHROMATIC_PROJECT_TOKEN`).


## Browser e2e rules

Moved here from CLAUDE.md (2026-11-27), unchanged:

- Browser e2e: `npm run e2e` is **@playwright/test**. A test that fails once and passes on a retry still FAILS the run (`PW_FAIL_ON_FLAKY=0` lets it pass); workers, retries and the failure artifacts → [entorno-y-pruebas.md](docs/architecture/entorno-y-pruebas.md). One spec file = one app + one throwaway database: every file starts with `test.use({ appOptions: { dbName: "sana_turnos_test_…", …setupHarness options } })` (unique per file, pinned by `tests/e2e-spec-isolation.test.mjs`, which also bans `waitForTimeout`); tests that hand state to each other declare `test.describe.configure({ mode: "serial" })`; waits are retrying `expect`s, never sleeps (`holdsFor` for «nothing happens for N ms»).


## Visual baselines

Reference screenshots of the screens parallel edits break most, so a screen already fixed cannot silently regress. Specs `tests/e2e/visual-baseline-public.spec.mjs` (home, Servicios, Centros, Médicos, a service page, the booking wizard's first step, Confirmá, Mis turnos) and `tests/e2e/visual-baseline-panel.spec.mjs` (Solicitudes, Pacientes de hoy, Pacientes), each at 390 and 1440; shared code in `tests/e2e/lib/visual.mjs`. Pictures: `tests/visual/baselines/<screen>-<width>.png` (22 files).

- **Deterministic:** each spec has its own app and database; both pin `core.clock` (`clockAt` = `CLOCK_AT` in `lib/visual.mjs`, a Tuesday) and the browser (`pinBrowserClock`); the fixture's `--clock-at` makes the queue's «today» the pinned day. The synthetic pack and the fixture's fictional people are the seed; fonts awaited, animations and caret off, `reducedMotion`. Requests and Mis turnos are still stamped by Postgres' `now()`, so `freezeVolatile` rewrites dates, hours and ages to fixed text before the picture.
- **Compared** with `maxDiffPixelRatio` 0.002 and `threshold` 0.15. A failing diff leaves `<name>-expected.png`, `-actual.png` and `-diff.png` in `test-results/<test>/` (the log folder, `PW_OUTPUT_DIR` overrides) and in the HTML report.
- **Layout rules:** in the same profile the ui-design-polish scripts (`~/.claude/scaffolding/checks/ui-layout-check.mjs`, `ui-repeat-check.mjs`; the rules stay in the skill) run over the same screens at both widths. Findings of severity 2+ are a ratchet against `tests/visual/rules-known.json`: a NEW finding fails the run even when the baseline was updated; known ones are the debt to pay down.
- **Run:** `python3 scripts/turnos_managed_exec.py --profile e2e-visual-asgi` (about 4 min on 1 worker). Only this profile runs them: `playwright.config.mjs` ignores the two specs unless `VISUAL_RUN=1` (set by both visual profiles), so `npm run e2e` and local-ci skip them (the pictures are one machine's pixels; another container diffs ~9%). The layout-rule tests skip with a message when the skill's helper scripts (`~/.claude/scaffolding/checks`) are absent. Heavy browser runs: 23:00–07:00 ART.
- **Update (deliberate):** `python3 scripts/turnos_managed_exec.py --profile e2e-visual-update-asgi` rewrites the pictures and `rules-known.json`; read the new pictures, then commit them with a message that says why the screen changed. Nothing else writes them (`updateSnapshots` is `none` unless `VISUAL_UPDATE=1`).
- **Proofs (2026-12-01):** green on main; a 4px padding on list rows turns Médicos red at both widths (12 756 px different at 390); an element wider than the viewport turns the layout rules red (`horizontal-overflow`). **2026-12-02:** a `·` in a list string turns `tests/copy-lint.test.mjs` red naming the rule (`separator-dot`) and the catalog key; `h1{position:relative;top:20px}` turns 18 of the 24 visual tests red with `-diff.png` pictures.
- **Intended change, step by step:** (1) before the change, the profile is green on main; (2) after it, `e2e-visual-asgi` is red on the screens you meant to change and ONLY those: open `test-results/<test>/<name>-diff.png` and name the commit that explains each one; a diff no commit explains is a regression, fix it, do not accept it; (3) at night, `e2e-visual-update-asgi`; (4) `git diff --stat tests/visual` and read each new picture next to the old one (`git show HEAD:tests/visual/baselines/<name>.png`); revert with `git checkout` the pictures you did not mean to change (a re-shoot rewrites all 22, noise under the tolerance included); (5) commit pictures and `rules-known.json` with the change, the message saying why the screen changed; (6) run `e2e-visual-asgi` again: green.
- **Nothing in a picture may depend on the day it was taken:** the browser's clock is pinned like the server's (`pinBrowserClock`, both specs), and `freezeVolatile` rewrites weekdays (a text naming two or more days is a schedule and keeps its days and their order), «mar 2 dic», «Hoy/Mañana, » and hours to fixed text; the ratchet key leaves out a finding's quoted label and the width it «needs». A new line that shows a date or a relative day is a new rule in `freezeVolatile`, not a re-shoot every morning.
- **Nightly (2026-12-02):** the hub schedule job `visual-nightly` (03:00 ART) runs `~/.claude/artifacts/pinamar-turnos/visual-nightly/run.sh`: fetch, a dedicated detached worktree `.claude/worktrees/visual-nightly-main` on `origin/main`, the profile `e2e-visual-asgi`, diffs kept in `~/.claude/artifacts/pinamar-turnos/visual-nightly/<date>/results`. Green: silent and `last-green.sha` moves. Red: one message to pinamar-turnos with the screens that moved, the diff paths and `git log last-green..origin/main`. The baselines are this machine's pixels (munk): a re-shoot on another machine is never committed.


## Backend shards and lane balance

Moved here from CLAUDE.md (2026-11-27), unchanged:

- CI runs the backend suite as parallel shards (`scripts/run_backend_shards.py`: own database and fresh interpreter per test file; `TURNOS_BACKEND_SERIAL=1` for the one-process run). **A test file must pass alone** (`unittest discover -s tests -p test_x.py`): set what it needs itself and never lean on what a neighbour left in `os.environ` or `DATABASE_URL`. The lanes are balanced by `scripts/backend_test_timings.json`; when a run ends with a `lane balance:` line naming it (or many files changed speed), refresh it with `python3 scripts/update_backend_timings.py` (median of the last green `main` runs, needs `glab`). Detail → [backend-tests-run-in-parallel-shards.md](docs/solutions/dev/backend-tests-run-in-parallel-shards.md).


## Coverage floors

Moved here from CLAUDE.md (2026-11-27), unchanged:

- **Coverage floors:** the sharded backend runs under coverage.py (branches) and the frontend under c8; `scripts/coverage_floor.json` holds `min_tests` and a line/branch floor per package or directory, and `python3 scripts/coverage_floor.py check` turns a drop red. A new package/directory or a better run → `python3 scripts/coverage_floor.py write --summary … [--kind js]` (floors only go up; `--lower` for a deliberate drop). Where `coverage` and c8 come from, and when the measurement is skipped → [entorno-y-pruebas.md](docs/architecture/entorno-y-pruebas.md). Detail → [coverage-floors-ratchet.md](docs/solutions/dev/coverage-floors-ratchet.md).

## Test hygiene and long runners

Moved here from CLAUDE.md (2026-11-28), unchanged in substance:

- `scripts/hygiene_floor.json` caps, per test file, the `os.environ` writes, `patch.dict` calls and blind pauses; growth, or any in a new file, is red in `tests/test_hygiene_ratchet.py` (`scripts/hygiene_ratchet.py write` lowers it). Use `tests/_env.py` for variables and `app/core/clock.py` + `tests/_clock.py` for time.
- `pre-commit.sh` and `run_routes_tests.sh` source `scripts/orphan_guard.sh` (own process group; trap + watcher reap every child when the runner or its parent dies), but a `run_in_background` pre-commit or local-ci still gets an explicit timeout covering the whole run. A new long shell runner sources the guard the same way and wraps long foreground steps in `orphan_guard_run` (`tests/test_orphan_guard.py`).
- Generated snapshots: after a deliberate change that moves one (a new route, table, connector or page copy) run `python3 tests/snapshots.py --write` and read what it lists as changed; `--check` reports a stale file. What stays by hand: `module.json` (routes, `db_tables`), `core/permissions._PREFIXES`, and the table's entry in `DATA_MAP.md` (`test_data_map` fails until the table is named there). `tests/tier4_composition_inventory.json` is a snapshot too.
- Storybook: `npm install` then `npm run storybook` (http://127.0.0.1:7500); stories import the real canonical ES render modules or call a real `window.Sana*` render function, never reimplemented markup: a story that hand-rolls the HTML stops catching the regression it exists for.

## Working with the gate: the commit lock, the hooks and a moving main

Lessons from executor sessions (2026-12-02). None of them is a product rule; each one cost a session an hour or a wrong claim.

- **The pre-commit lock is a strict queue, not a mutex.** A commit goes through the lock wrapper (`precommit-lock.sh run --name <name> -- <cmd>`, kept outside the repo, five places in `precommit.slots`; more than five exhausted the Postgres connections of the test lane). Exit code **75** means «a ticket is ahead of you», even when nothing runs: it is the queue, not a failure; wait and call again with a timeout that covers the whole wait (7000 s or more) and without `--once`. A `run` that was cut leaves a process holding the name and the place: `ps`, kill it, then retry. A bare `git commit` queues behind the hook and dies on its timeout. Under load 70+ a pre-commit takes one to two hours; day work stays on single files and spec runs, the full gates run at night (23:00–07:00 ART).
- **The hook refuses what it cannot read.** In a Claude session `.claude/hooks/managed-credential-boundary.py` and the shell guard refuse globs, `?`, `[]`, `{}`, `$(`, redirections, heredocs and inline `python3 -c`, even inside quotes. The way round is a small script written to a file and run as `python3 -I <file>` with `subprocess` and an argument list; a message text goes to a file, never into the command line. A new profile goes in the hook's `_PROFILES`, and `tests/test_credential_boundary.py` pins the equality with the executor's `PROFILES`. The backend profile takes one `tests/test_*.py` file; a route test that needs the database goes through the `routes` profile.
- **A `stash@{N}` is not a name.** The stash stack is shared by every worktree, so index N moves under you. Drop or apply by SHA (`git stash list --format='%H %gs'`, then `git stash apply <sha>`), tag your own entry with a unique message, and put a tag on the commit before dropping a stash that held the only copy.
- **Proving «red without the fix».** Set the fix aside with `git stash push -m <unique-tag> -- <file>` (or work on a copy of the file), run the test red, restore by SHA, run it green. `git checkout HEAD -- <file>` throws away the index entry too and loses staged work.
- **«Is that branch already in main?» is answered by patch-ids, not by words.** `git fetch`, then `git cherry -v origin/main <branch>` (a `-` line is already in main), `git merge-base --is-ancestor`, or `git log origin/main -S<string>`. The local `main` of a worktree lags; a rebase rewrites SHAs, so a rebased chain looks unmerged to `git cherry` when only its subject lines differ. A WIP that was never committed is saved as a commit without the hook: `git add <explicit paths>`, `git write-tree`, `git commit-tree -p HEAD <tree>`, `git branch rescue/<name>`; never `git add -A`, never `SKIP_PRECOMMIT`. Detail → [branch-supersession-and-wip-rescue.md](../solutions/dev/branch-supersession-and-wip-rescue.md).
- **A gate that outlives main.** The full gate takes up to 80 minutes and `main` keeps moving. `git fetch` before the start and every ~15 minutes; when `origin/main` moved into files you touch, stop, rebase and restart the gate rather than push a result for a SHA that no longer exists. A conflict in the decision log keeps both entries (`decisions_index.py --write` after). Run the gate again on the final SHA: a rebase, an amend and a cherry-pick skip the hook, and `rebase --continue` does not run it.
- **A red gate under load is not yet a bug.** Time-sensitive tests (queue, module start, ASGI) go red by themselves at load 150+. Run the red file alone, then the same file on a clean `main`, and only then call it a regression; do not re-run the whole local-ci to find out. A change that alters how something loads breaks the specs that pinned the old way: `grep` the symbols in `tests/` and `tests/e2e/` before the gate, and a new field in a queue row goes into the contract test that lists the row's fields.
- **The extension's e2e piles up appointments.** `extensions/hsi-humanizador/test/e2e-hsi.mjs` books the fixed patients on the HSI **test** copy and does not clean up, so a second run finds them already booked. Reseed the test HSI before a clean run and read the line of the scenario you changed, not only the exit code.
- **Delete your own worktree last.** A background smoke or a snapshot reads from the copy: remove it only after the last reader has finished, and write the outcome line before the removal; a Bash hook that resolves `$CLAUDE_PROJECT_DIR` blocks every command once the copy is gone.
