# ADR-0012: Frontend (React, TypeScript, Vite)

- The browser talks only to the Vite origin; `/api/*` is proxied to the backend (no CORS configuration).
- The QR code of a pack must open a PAGE, so set PHARMACHAIN_PUBLIC_URL to the frontend origin; `/v/:serial` calls `GET /api/v/:serial`.
- A scan is counted by the server on GET, so ScanPage requests it exactly once per page load (also under React StrictMode); a reload counts again by design.
- The access token is kept in sessionStorage (cleared when the tab closes). This is exposed to any script injected into the page, so the app avoids
  rendering unescaped HTML and must ship with a strict Content-Security-Policy before any production use (not yet configured).
- The role gate in the UI is a convenience only; the backend enforces every permission.
- Done: login, public batch and pack verification, auditor screens. Not done: manufacturer, wholesaler/distributor and pharmacy dashboards (they need new
  backend endpoints for registration, inventory, receiving and history), participant administration, accessibility review, end-to-end browser tests.
