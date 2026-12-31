# ADR-0015: Container deployment of the application tier

- The Fabric network keeps its own scripts. The application tier (backend, bridge, PostgreSQL, nginx with the React build) is a separate Compose project that joins
  the Fabric Docker network from the outside (`pharmachain_net`, external); only the bridge is attached to it.
- Only the web server publishes a port, bound to localhost by default. TLS is terminated in nginx (override file) or in front of it.
- nginx sets a strict content security policy (no inline scripts or styles), rate-limits login, and strips `/api` so the backend is unchanged.
  Security headers are set at server level only: an `add_header` inside a location would silently drop them for that location (the tests forbid it).
- The backend runs one instance (in-memory live feature state), as a non-root user; migrations run as a one-shot job before it starts.
- The bridge runs as the host user that owns the enrolled keys. It mounts only the peer organizations' directory (not the CA keys). Holding every
  organization's application key in one service is a prototype shortcut.
- Evidence scripts are not part of the deployment: they act through development headers and run against a development-mode backend.
- Not verified here: building and running these images (the tests check the files, their consistency and the shell scripts, not Docker itself).
