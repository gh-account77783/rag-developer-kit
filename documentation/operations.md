# Run an installation

Work from the installation directory, normally `~/ragdev`. Only trusted
operators should have access to this directory and the Docker daemon.

## Manage files

Use the Documents page as an administrator for shared material or use the
[app client](python.md) for private material. Supported extensions are
`.pdf`, `.docx`, `.txt`, `.md` and `.csv`. Export text as UTF-8. Convert legacy
Word files to DOCX. Decrypt protected PDFs privately and run OCR on scans
before upload. Check page numbers against the submitted file.

The default ceiling is 25 MiB per file, 1000 PDF pages and 10 million extracted
characters. Archive expansion and parser time have separate limits. Split large
documents at meaningful boundaries. Inspect warnings and job status. To replace
a file, upload the same name to the same collection. A failed build keeps
the prior source and indexes available. Deletion hides a document immediately
and schedules cleanup. Backups can still contain the file.

Tables in a PDF keep their rows and columns, whether they have ruled lines or not. A
page that is only a picture has none. Compare important figures with the picture of
the page, which the reader shows beside the text of a source. PDF files added before
0.4.0 have the old text until you add them again.

## Isolate apps and manage accounts

| Identity | Read access | Changes |
| --- | --- | --- |
| App | Its own collections | Create collections, upload and delete with write scope |
| Reader | Shared library | Read only |
| Administrator | All collections | Manage files with write access |

Use one app per trust boundary. Collection filters narrow queries. Two customers
using the same credentials can access the same collections. Enforce your own
user permissions before accessing the library. Keep credentials on the backend.
Disable a compromised app and issue new credentials for a new app. Its new
identity will have a separate library.

```sh
./ragdev admin apps list
./ragdev admin apps disable port
./ragdev admin accounts list
./ragdev admin accounts create reader@example.org
./ragdev admin accounts reset-password reader@example.org
```

A password needs at least 12 characters and must not be the email address. After five
wrong ones an account is locked for a minute, and longer with each further try, up to 15
minutes. The sign-in page then refuses the right password too, with the same words, so that
a stranger learns nothing. Waiting helps, and so does `reset-password`.

Signing out ends the whole session at the sign-in service, in every tab of that browser.
The next person needs a password. People have no account page of their own; use the
commands above.

Use a private terminal and deliver temporary passwords separately. Public sign-up
and email recovery are disabled. Add `--admin` on creation or use
`accounts make-admin EMAIL`. Use `make-reader` to remove that role, `disable`
to suspend access and `enable` to reinstate it. Keep a working administrator.
For a private app file follow [the setup guide](start.md).

## Link files and check sentences

Put `[[North Pier]]` in a schedule and describe North Pier by name in a second
file. With graph search enabled, ask a question involving both. Check the
passages and connection details in the REST response. A shared label alone
cannot establish that two mentions refer to the same place.

- Configure a facts model during setup for background extraction. It receives
  every passage. Budget provider traffic separately from answering.
- `./ragdev admin facts` queues missing work and reports progress. `facts off`
  pauses reading new uploads. `facts on` resumes and requests missing work.
- Use `use_graph=false` for a single query without graph expansion. Set
  `graph_search = false` in `reader.toml` and run `./ragdev restart reader worker`
  to disable graph search throughout the installation.
- `./ragdev admin checks` reports the checking switch. Add `on` or `off` to
  change it. A separate checker receives the question, answer and cited passages.

## Rate limits, cache and monitoring

The default is 300 requests per minute per caller. On HTTP 429 wait the number
of seconds in `Retry-After`. Configure `caller_requests_per_minute` in
`reader.toml`. Zero disables the limit. Provider quotas may be tighter, especially
when extraction and answers share a key. A Docker installation
answers four questions at once and lets four more wait; with Ollama it answers one. Check memory and latency before increasing it.

Redis remembers eligible answers for up to an hour by default. To disable this
set `answer_cache_seconds = 0`. Restart reader and worker after editing settings.
Without Redis the server counts requests in process and skips the answer cache.
An answer from memory is marked in the reader, and has `cached` in its `verification`.

For a new installation run `bash setup.sh --monitoring "$HOME/ragdev"`.
Sign in to [Grafana](http://localhost:3000) as `admin` with the private
`grafana-password` file. The dashboard shows whether the server, the worker and Redis
run, then questions, answer times, failures and tokens. Keep monitoring on loopback. Use
an SSH tunnel for a remote host.

Five alert rules watch for a stopped server, worker or Redis, failing answers and files
that stay on Processing. Grafana lists them under Alerting and names those that fire on the
dashboard. **They tell nobody by themselves**: add a contact point and a notification
policy in Grafana to get a mail or message. The Admin page shows the same parts, with
the command that helps.

`./ragdev down` and `restart` let a question or file that is being worked on finish first,
which can take minutes with a slow model. Press Ctrl+C and run `./ragdev kill` if you
cannot wait; the file is then read again after the next start.

## Give the pages your own look

```sh
./ragdev brand --name "Harbour Help" --color "#1a4d8f" --logo logo.svg
./ragdev brand --contact "help@harbour.example"
```

Give any of the four. The contact stands on the sign-in pages, for people who forgot their
password or have no account. The others apply to the reader and to the sign-in pages. The colour
must be dark enough for white text, and the logo an SVG or PNG file of at most 512 KB.
`./ragdev brand --reset` goes back to the kit's look. Browsers may show an earlier logo
or colour for up to an hour.

The files are in the `brand` folder of the installation, which upgrades leave alone and
backups do not include. For more than a colour, write your own rules at the end of
`brand/brand.css`, which every page loads last, and restart the reader. The next
`brand` command writes that file again, so keep a copy. Without Docker, set `brand_dir`
and copy the folder into the Keycloak theme as `themes/ragdev/login/resources/brand`.

## Back up and restore

1. Verify free space for uncompressed copies and the archive. Run `./ragdev backup`.
   Services stop while the copy runs. Record the printed path and release version.
2. Store an encrypted copy off the host. The archive contains documents, indexes,
   accounts, service secrets and settings. Retain the matching launcher, images
   and model versions separately. Model downloads, cache contents, monitoring
   history and external import folders are outside the backup.
3. Restore only a trusted archive for this project with the matching release.
   Run `./ragdev restore /private/path/to/backup.tar.gz`. It needs free space for
   a second copy: the backup is unpacked into new volumes and compared before
   anything stops. If a step fails, the data from before is used again.
   After success it prints the command that removes the previous volumes. They
   still hold documents and accounts, so run it once you no longer need them.
4. Check `./ragdev ps`, sign in, look up a known document and ask about it.
   Confirm an app still sees only its own library. Set a retention policy
   that accounts for deleted material.

## Uninstall

This deletes every document, account and setting of the installation. Make a
backup first if you may want them again. From the installation directory:

```sh
./ragdev down -v
cd .. && rm -r ragdev
```

`down -v` removes the containers and their data volumes; the second line removes
the private settings, keys and downloaded models. If you ever restored a backup,
also remove the volumes it kept: `docker volume ls --filter
label=com.docker.compose.project=ragdev` lists them. After an Ollama
installation it may need `sudo`, because a container saved the models. Images stay until you remove
them with `docker image rm`.

## Upgrade from an earlier release

Take a separate backup first.

From an image installation use `./ragdev upgrade 0.4.1`, substituting the target
version. Without a version the launcher resolves the latest release.

An installation that began as GraphMind 0.1 goes to 0.3.3 first, with the
`setup.sh` of that release. The names from 0.1 are no longer read from 0.4 on. If
its settings still use them, the upgrade stops before it changes anything and
says which lines to write instead. In `reader.env`, `identity.env` and
`host-admin.env`, begin the names with `RAGDEV_` in place of `GRAPHMIND_`.

The installer fetches matching application and identity images, takes a backup
and starts the new release. It counts as done when the page opens, the worker keeps
running, and every store holds what the records say. A failed activation triggers restoration of the previous
launcher, configuration and data. Keep the backup even if rollback succeeds.
If recovery fails, preserve the installation and archive, check disk space and
previous images, and recover with the matching release. Never initialize a fresh
project over existing volumes.

The `/v1` app contract stays compatible. Breaking API changes belong in `/v2`.
Data upgrades during 0.x are best effort. Read each release's re-upload and
re-index instructions first. No planned rebuild is required for the rename in 0.2.

## Troubleshoot by symptom

| Symptom | First check |
| --- | --- |
| Installer rejects a path | Use a directory under the Linux home directory. Windows mounts may ignore private permissions. |
| Reader fails to start | Check `./ragdev ps` and inspect `./ragdev logs --tail 50 reader` privately. Check storage, ports and free memory. |
| Sign-in loops | Match the configured hostname and issuer exactly. Verify clock, browser cookies, proxy and account state. |
| Upload stuck | Inspect `./ragdev admin status` and worker health. Check disk and job error code before retrying. |
| Nothing found | Check caller, collection, active version, query filters and index readiness. Search for a phrase in the file. |
| Answer delayed | Check `./ragdev admin models`, queue depth, provider quotas and local memory. This probe calls the configured models. |
| Embedding mismatch | Before any file is indexed you can change the embedding model freely: edit the settings and restart. Afterwards restore the original model, or [rebuild the library](models.md). `admin embedding-status` checks both the indexes and the stored vectors. |

See [error codes](errors.md) and [all settings](settings.md). Never share raw logs,
rendered Compose files, bearer headers, authorization redirects or private app files.
