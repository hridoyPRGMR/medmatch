# COD Reconciliation Desk Frontend

Next.js interface for the bilingual intake workflow and COD case desk. The
intake page supports Banglish/Bangla context, an optional tracking-code hint,
client-side image resizing, and synthetic sample slips. The case desk lists
cases by status and displays proof, extracted fields, duplicate references,
Bangla follow-ups, and human review actions.

For Docker setup, database migrations, sample scenarios, and the API contract,
see the [repository README](../README.md).

## Local development

Start the API and PostgreSQL as described in the repository README, then run:

```powershell
npm ci
npm run dev
```

The development server is available at `http://localhost:3000`. The default
API proxy points to `http://localhost:8000`; set `API_PROXY_URL` to override it.

## Checks

```powershell
npm run lint
npm run build
```
