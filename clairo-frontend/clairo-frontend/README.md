# CLAIRO frontend

The React and Vite client for CLAIRO. The [main README](../../README.md) covers the whole project.

## Run it

Start the backend first (see the main README), then in this folder:

```bash
npm install
npm run dev
```

Open http://localhost:5173.

The app calls `http://localhost:8000` by default. To use another API, set `VITE_API_URL` when you build or start the dev server:

```bash
VITE_API_URL=https://your-api.example.com npm run dev
```

Anything in a `VITE_*` variable ends up in the public bundle, so never put a secret there.

## Where things are

- `src/api.js` makes every API call. It attaches the login token, turns errors into readable messages and polls background jobs.
- `src/auth/` has the sign-in screen and session handling.
- `src/components/` has one panel per tab: claim intake, claims, appeal letter, prior auth, analytics, policies, database and the admin audit log.
- `src/components/clairo-intake/` has the claim workspace shown after an upload.

## Checks

```bash
npm run lint
npm run build     # type-checks, then builds
```
