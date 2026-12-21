# Changes and compatibility

## 0.2.0 (21 December 2026)

- Install and upgrade from versioned Docker images. The launcher backs up
  data and settings and attempts automatic rollback on failed activation.
- Use `ragdev`, `rag_developer_kit`, `RAGDEV_*`, `ragdev.toml`, `[ragdev]`
  and engine ID `graph` for new installations. The Python client package is
  `rag-developer-kit-client`. The `ragdev` distribution installs the server.
- Existing 0.1 installations keep their storage, realm, client names and
  settings. During 0.2, the old `graphmind` command and import, `GRAPHMIND_*`,
  `graphmind.toml`, `[graphmind]`, `gm` launcher on migrated installations and
  old engine ID are deprecated compatibility paths. Update scripts while both
  names work. Existing app calls under `/v1` stay compatible.
- Removed obsolete prototype and email reset components. Administrators issue
  temporary passwords. Password changes still revoke existing sessions.
- Added executable tutorials, generated references and deployment guidance.

**Upgrade impact.** The rename requires no planned re-upload or re-index.
Preserve the installation directory and make a backup. Follow the
[existing installation procedure](documentation/operations.md) before changing
any names. Changing embedding identity separately requires rebuilding the index.

## 0.1.0

First published server package and Docker image. Includes the browser reader,
Keycloak sign-in, document ingestion, graph search, REST and MCP. Internal
commands, settings and package names used `graphmind`.

## Version policy

The `/v1` API stays compatible for apps. Breaking API changes go to `/v2`.
Data upgrades during 0.x are best effort. Each release describes any required
re-upload or re-index. Test backup and restore on your own installation before
upgrading, and keep the previous images available for recovery.
