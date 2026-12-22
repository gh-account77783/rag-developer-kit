# Keycloak identity service

RAG Developer Kit uses Keycloak 26.7.5 as its only credential, account, grant, token,
verification, and identity-link authority. PostgreSQL 17 is the selected
same-host production database candidate. Keycloak's development-file database is
not accepted for a release installation.

The realm template is configuration input, not a secret-bearing deployment
artifact. Materialize it into a private run directory after replacing its
environment placeholders. The `RAGDEV_IDENTITY_*` placeholders deliberately
match the application environment names; the same generated value configures
each client at both ends. Never commit the rendered file. The Google provider
is disabled in the template so an incomplete client configuration cannot be
exposed accidentally.
The template explicitly defines its `email` and minimal `profile` scopes; do not
assume realm import creates referenced built-in scopes. Email/verified-email and
subject mappers must reach access tokens and introspection, and both browser and
MCP clients must have the three declared default scopes assigned on read-back.
This does not add first/last-name profile requirements.
The resource audience mapper must use only `included.custom.audience`, equal to
the public MCP URL. Do not also set `included.client.audience`: Keycloak 26.7.x
gives that field precedence and omits the custom URL, so RAG Developer Kit correctly
rejects the resulting token. Read-back alone is insufficient; verify the actual
authorization-code token through introspection against the exact public URL.
Use a separate `ragdev-introspection-client-audience` mapper for the
`ragdev-resource` client audience: Keycloak requires that audience for this
resource client's introspection to return active. Both audiences must reach the
same real access token; never combine their settings in one mapper.

Before integration testing, the host operator must:

1. Set the public RAG Developer Kit URL and matching MCP resource URL.
2. Generate independent random secrets for the web, resource-introspection, and
   host-admin clients.
3. Import the realm, then apply `ragdev-user-profile.json` through the private
   administration console's User profile JSON editor or
   `PUT /admin/realms/ragdev/users/profile`. Read that endpoint back and verify
   the configuration before starting the reader. Realm import alone is not
   sufficient: the default profile requires first/last names and does not manage
   RAG Developer Kit's security attributes. The supplied profile requires email, uses
   email as username through the realm setting, and makes security attributes
   administrator-only; unmanaged attributes remain disabled. Profile setup needs
   the bootstrap operator's realm-management permission, not the application's
   host-admin service account. Then grant only `query-users`, `view-users`,
   `manage-users`, `query-clients`, `view-clients` and `manage-clients` from
   `realm-management` to the `ragdev-admin` service account. The client roles let
   `ragdev admin apps` create, disable and enable app credentials; leave them out if you
   manage apps in Keycloak yourself. Do not grant realm administration.
4. Leave public registration and email password resets disabled. Keep verified email required.
5. For optional Google sign-in, configure the exact broker callback before enabling the provider.
6. Keep the Keycloak administration console and PostgreSQL on host-private
   interfaces. Only the realm's required public OIDC endpoints pass through the
   HTTPS proxy.
7. Restrict anonymous dynamic client registration. Claude Code uses the
   pre-registered public PKCE client `ragdev-claude-code` and callback
   `http://localhost:8765/callback`.

Deleting a RAG Developer Kit account is implemented as a retained record with
`graphmind_status=deleted`, `enabled=false`, a deletion timestamp, an incremented
credential epoch, and revoked sessions. The host `restore` command is the only
path back from that state. The Keycloak account-deletion capability must stay
disabled because physical deletion conflicts with the accepted retention rule.

Account CLI mutations are serialized by a host-local lock and read back after
update and session revocation. Do not bypass them with concurrent console/API
user edits. Test deleted -> disable -> enable denial, repeated delete, explicit
restore, security-attribute persistence across restart, and attempted reader
attribute edits against real Keycloak. These assets have offline contracts and
recorded real profile/registration proof. Repeat affected deployment checks
after changes; broader account/broker/security variants remain release work.
The JSON deliberately omits `unmanagedAttributePolicy`: disabled is the default.
The pinned 26.7.5 REST parser rejects the literal UI label `DISABLED`; its
[configuration enum](https://raw.githubusercontent.com/keycloak/keycloak/26.7.5/core/src/main/java/org/keycloak/representations/userprofile/config/UPConfig.java)
only represents enabled/admin-view/admin-edit overrides. Profile PUT returns
200 with the normalized configuration, which must still be read back and checked.
The reader process must not receive `RAGDEV_IDENTITY_ADMIN_CLIENT_SECRET`.
Use a separate private host-account CLI environment. Listing uses paginated
`first`/`max` requests rather than Keycloak's default first 100 users and rejects
an explicit 10,000-account overflow/repeated page. Pagination follows the pinned
[Admin REST API](https://www.keycloak.org/docs-api/26.7.5/rest-api/index.html#_users).

## Password changes

An administrator can issue a one-time password with
`ragdev accounts reset-password EMAIL`. The Keycloak event listener built by
`tools/build_keycloak_revocation.py` increments the credential epoch, advances
the user?s token cutoff and ends online and offline sessions for password changes.
A failure marks the transaction for rollback. The bootstrap step verifies the
listener and disabled reset policy before the proxy starts. Keep the listener
installed when updating Keycloak.
