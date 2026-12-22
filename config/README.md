# Configuration inputs

`ragdev.example.toml` and `.env.example` are secret-free templates. Copy them
explicitly into the intended private runtime configuration; do not overwrite an
existing `.env` or put credentials in tracked examples.

`constraints/` contains the exact Python 3.13 dependency versions used for tests
and releases.

The root `.mcp.json` is an example for Claude Code. Replace its placeholder
address with your server before using it. Keycloak and proxy configuration assets remain under `deploy/`.
