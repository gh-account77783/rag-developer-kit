# Docker installation

Use Linux x86-64 or Ubuntu under WSL with Docker Engine, Compose 2.24 or newer,
Bash, curl and Python 3.11 or newer. Run as a regular user with Docker access.
Keep configuration on a private Linux filesystem. The default installation
uses `http://localhost:8000` for the reader and `http://localhost:8001` for sign-in.
It runs nine containers, which need about 2 GB of memory and 4 GB of disk with hosted models.

## Install from images

Download the installer from the release you want. Read it before running it. This path needs no source checkout or local build.

```sh
curl -fL https://raw.githubusercontent.com/gh-account77783/rag-developer-kit/v0.3.1/setup.sh -o setup.sh
less setup.sh
bash setup.sh "$HOME/ragdev"
```

The default repository is `ghcr.io/gh-account77783/rag-developer-kit`. To use
Docker Hub, run the following command **instead** on a new installation.

```sh
RAGDEV_REPOSITORY=dev763/rag-developer-kit bash setup.sh "$HOME/ragdev"
```

The application tag is `0.3.1` and the matching identity image is
`0.3.1-keycloak`. The larger `0.3.1-local` image includes the optional local
reranker dependencies. Ordinary Ollama deployments use a separate model service.
The installer extracts the operator files from the application image. It also
needs the service images in [Compose](compose.yaml).

The installer ends by asking each model one small question. If one fails, it
names the model and the provider's reason, says **not ready** and exits with 1,
although the services keep running. If the search or ranking model fails, it
first offers to search with a model on this computer, or to go without ranking.
Otherwise correct the settings or wait for the
provider, then run `~/ragdev/ragdev admin models` until every model works.

Choose a model profile. Hosted models receive content from your documents.
The diagnostic profile quotes sentences without a model. Ollama runs locally
after downloading weights. See [local setup](../../documentation/tutorials.md).
For charts use `bash setup.sh --monitoring "$HOME/ragdev"` on first install.

Keep the settings directory private. Change the first administrator's temporary
password when you sign in. Use `~/ragdev/ragdev ps` to inspect services and
`~/ragdev/ragdev down` to stop them while retaining volumes. Rerun the installer
with the same path to start again. Removing volumes destroys data.

## Back up, restore and upgrade

From the installation directory run `./ragdev backup` and store an encrypted
copy off-host. Use `./ragdev restore FILE` only with a trusted backup of the
same project and version. It switches to the restored data and accounts only after
checking them, and keeps the previous volumes until you remove them.

On a 0.1 installation, retain the original checkout and images for rollback.
Use the current installer and supply the existing settings directory.

```sh
bash setup.sh --upgrade "$HOME/graphmind" 0.3.1
```

Keep the original project, paths and credentials. The upgrade preserves the
old realm and clients. Use the new launcher in that directory for future
upgrades. For example, `./ragdev upgrade 0.3.1` selects the exact version.
Omit the version to resolve the latest published release. The upgrade fetches
the images, backs up the old installation, activates the new release and checks
the reader, the worker and the stores. Failed activation triggers automatic rollback. Keep the backup
and verify sign-in, search, citations and isolation after each upgrade.
Read the [operations guide](../../documentation/operations.md) for recovery.

## Build from source

For development clone with `git clone --depth 1`, which skips the long history,
and run the following from the repository root with a new directory,
an unused project name and the local ports free.

```sh
python3 tools/docker_configuration.py --project ragdev-dev --models diagnostic "$HOME/ragdev-dev"
"$HOME/ragdev-dev/ragdev" up -d --build
"$HOME/ragdev-dev/ragdev" admin accounts create me@example.org --admin
```

Keep this checkout available to its launcher. For a custom deployment copy
[the profile template](profile.example.json) to private storage, change the
paths and hosts, and use `--profile /private/profile.json` in place of the
quick setup options. Public mode requires two DNS names, an ACME contact and
ports 80 and 443. Review TLS and account policy before exposing the service.
Never log expanded Compose configuration. It may include secrets.

See [app setup](../../documentation/start.md), [sign-in and MCP](../../documentation/AUTH_AND_MCP.md)
and [operator commands](../../documentation/commands.md).
