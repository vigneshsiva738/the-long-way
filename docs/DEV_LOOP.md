# Development loop

Every change to The Long Way follows this loop. It is the rule, not a suggestion:
if a step is skipped, the change is not ready to merge.

## 1. Branch

One branch per feature or fix, named by type:

| Prefix | Use for |
| --- | --- |
| `feat/` | new behaviour a user or operator can see |
| `fix/` | a bug or a security issue |
| `chore/` | tooling, dependencies, docs, CI |
| `refactor/` | structure only, no behaviour change |

Never commit to `main` directly. Branch from an up-to-date `main`.

## 2. Build it in small commits

Commit messages use Conventional Commits (`feat(api): …`, `fix(client): …`).
The subject says what changed and why in one line; the body explains anything
non-obvious. Commits are authored with the maintainer's identity.

## 3. Pass the gates locally

Run these from the repository root before every push:

```bash
make -C server install     # once: virtualenv + pinned dependencies
make -C server gate        # lint + format check + tests + client tests
```

`gate` must be green. It runs:

1. `ruff check` — correctness, imports, bugbear, modern syntax.
2. `ruff format --check` — formatting is not a review topic.
3. `pytest` — the full API suite, including the oversell race test.
4. `node --test client/tests` — the client's pure logic (escaping and formatting).

Dependency changes also run `make -C server audit` (known-vulnerability scan). CI runs it on every push.

## 4. Verify the behaviour, not just the tests

Tests are necessary, not sufficient. For anything that changes what a visitor
or customer sees:

* run the server (`make -C server run`) and open <http://localhost:8001>;
* walk the flow you changed on a 390×844 viewport and on desktop;
* for payments and bookings, complete a sandbox checkout end to end.

Write the result (what you checked, what you saw) in the pull request.

## 5. Security checklist for every change

* No secret, token, password or `.env` file is committed. `.gitignore` covers them; check `git status` before committing.
* Anything from the API or the user that reaches `innerHTML` goes through `esc()`.
* New endpoints: auth dependency declared, input validated by a schema, rate-limit class chosen, error goes through the error envelope.
* Changes to auth, pricing, refunds or webhooks get a test that would fail without the change.

## 6. Merge

1. Rebase on `main` (`git fetch && git rebase origin/main`) and re-run `gate`.
2. Merge with `--no-ff` so the feature stays visible in history:
   `git switch main && git merge --no-ff feat/your-branch`.
3. Push `main` and the feature branch.
4. Tick the item in `docs/ROADMAP.md` (if it is on the roadmap) in the same branch.

## 7. After merge

Delete the feature branch locally and on the remote once it is merged.

## Definition of done

* gates green, behaviour verified as in step 4, security checklist ticked;
* tests added or updated for every behaviour change;
* docs (`README`, `server/README.md`, `openapi.json` via `make -C server openapi`) updated when an interface changed;
* no warnings introduced in the test output.
