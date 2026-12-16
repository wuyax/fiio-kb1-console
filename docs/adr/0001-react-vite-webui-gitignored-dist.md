# React + Vite + Tailwind WebUI with Gitignored Build Output

We refactored the WebUI from zero-build vanilla HTML/CSS/JS into a React 19 + TypeScript + Vite + Tailwind CSS v4 application under `web/`, emitting production assets into `kb1hub/api/web/` which is listed in `.gitignore`. Keeping built bundles out of git prevents noisy minified diff churn in commits while keeping `kb1hub serve` zero-Node at runtime once built, and `ApiServer` returns a guided `503` setup page whenever `index.html` is absent.

## Considered Options

- **Keep vanilla HTML/CSS/JS**: Zero build step, but manual DOM manipulation (`1,099` lines in `app.js`) does not scale cleanly for ordered action steps, live hardware highlight, or interactive settings forms.
- **Commit `kb1hub/api/web/` build artifacts to git**: Convenient for fresh checkouts, but pollutes every frontend PR with hashed JS/CSS asset churn and merge conflicts.

## Consequences

- Fresh source checkouts must run `cd web && pnpm install && pnpm build` before `kb1hub serve` serves the compiled UI (or run `pnpm dev` alongside `kb1hub serve`).
- `tests/test_api.py` uses temporary fixture directories so `kb1hub selftest` stays independent of whether the frontend has been built.
