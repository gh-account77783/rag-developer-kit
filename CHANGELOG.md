# Changes and compatibility

## 0.4.2 (25 December 2026)

Corrections, and a contact on the sign-in pages.

**Answers**
- An answer about an empty cell shows the row of the table also when the page explains what an
  empty cell means. In 0.4.1 only that explanation was shown.
- A long question above its answer is folded and opens with the keyboard. In 0.4.1 it
  scrolled, and the keyboard could not reach it.
- On a phone a quoted row stands as a list, each value with the name of its column. Before,
  the last columns were cut off.

**Signing in**
- `./ragdev brand --contact "help@example.org"` names who helps with a forgotten password.
- On a narrow or enlarged page the password form no longer breaks words, and "Sign out"
  no longer covers the name.

**Setup and documentation**
- Setup asks again after a wrong number. Before, it stopped.
- The REST guide shows how to get a token and make a first call.
- Admin says what happens to request limits while Redis is stopped.

**Upgrade impact.** Run `./ragdev upgrade 0.4.2`. No re-upload or re-index.

## 0.4.1 (25 December 2026)

A correction to signing in, which everyone on 0.4.0 should install, and clearer recovery.

**Signing in**
- In 0.4.0 a locked account got another message than a wrong password. After five wrong
  attempts anybody could tell whether an email address has an account. Nobody could sign in
  that way. Both say the same again, as in every release before.

**Answers**
- When an answer rests on a row of a table, that row is shown, also when the cell in question
  is empty. Before, only the names of the columns could appear.
- The question stands above its answer, so an answer cannot be taken for that of a question
  you are still writing.

**Files and Admin**
- "Read again" on a file that failed. It uses the original that was kept and the search model
  in use now, so there is no need to upload it again.
- Admin says when it last looked. When it cannot look again, the states turn grey.

**Setup and charts**
- Running setup again restarts a server that still has older settings, for example when
  `./ragdev use search-here` was broken off.
- Chart titles name the time that each point covers.

**Upgrade impact.** Run `./ragdev upgrade 0.4.1`. No re-upload or re-index.

## 0.4.0 (24 December 2026)

Pages that a team can use: tables that stay tables, sign-in in the kit's look, and a phone layout.

**Tables in PDF files**
- Rows and columns are kept, with or without ruled lines, also where a cell is empty or has
  several lines. Before, a table became a list of single words. Every passage of a long table
  begins with its column names.
- A source shows its table as a table, with the row that the answer rests on marked, and the
  page of the PDF as a picture beside it.
- What does not clearly look like a table is read as before, and no text is ever left out.

**Sources and files**
- When two files have the same name, the answer, its sources, the REST API, the Python client
  and MCP say which app or collection each belongs to. So does the question before deleting one.
- A sentence that failed its check is not remembered, so asking again checks it anew.
- "Clear" also empties the file filter. A deleted file is no longer offered for download.

**Signing in**
- The sign-in pages look like the kit. They say what a new password needs before you type it,
  what to do after several wrong attempts, and whom to ask for a new password.
- `./ragdev brand --name NAME --color "#1a4d8f" --logo FILE` puts your own name, colour and
  logo on every page, the sign-in pages included.

**Small screens and zoom**
- Files, models and people are cards on a phone, with every button in sight. The list of files
  to search is folded away. Nothing is cut off at 200% zoom.

**Admin and charts**
- Admin shows how much each app asked in the last 30 days: questions, how many had no answer or
  failed, time and tokens. People are counted together, never one by one.
- Charts count refused files apart from other failures, and a cancelled question is none.
  Answer times are measured in finer steps, and the stages stand side by side.

**The names from 0.1 are gone**
- `graphmind` as a command, import, engine name, `graphmind://` link and settings section, and
  `GRAPHMIND_*` variables are no longer accepted. An old setting is refused with the line to
  write instead, never ignored. Data and accounts from 0.1 still open.

**Upgrade impact.** Run `./ragdev upgrade 0.4.0`. No re-index is needed. PDF files added before
keep their old text until you add them again, which is worth doing for those with tables. An
installation that began with 0.1 goes to 0.3.3 first; see
[operations](documentation/operations.md#upgrade-from-an-earlier-release).

## 0.3.3 (24 December 2026)

A correction to signing out, and pages that notice when an answer is out of date.

**Signing out**
- Signing out now also ends the session at the sign-in service. In every earlier release that
  session stayed alive if somebody had opened Keycloak's own account page in the same browser,
  so the next "Sign in" there needed no password. The kit never links to that page, and it is
  now closed. If people share computers, upgrade.

**Answers**
- When a file behind the answer on screen is deleted or replaced, the answer and the opened
  source say so, with "Ask again". The list of files is read again after each answer.
- Chosen files stay at the top of the list whatever the filter says. "Clear" clears them too.
- "No supported answer" says what to try next, and whether it came from memory.
- After too many requests the page says how many seconds to wait.
- Opening a source moves the keyboard into it, Escape closes it, and long passages scroll by keyboard.

**Setup and settings**
- Setup ends with one list: how to sign in, the charts, the models in use, and what was left
  out with the exact line that turns it on.
- The folder of downloaded models belongs to you, not to root.

**Admin and charts**
- App collections show the name of their app, from the app's next request on.
- Facts and passages are counted together, also while a file is being replaced.
- A request that the browser gave up is no server error.
- Shorter chart titles, and the number of answers and sentences beside each figure.

**Upgrade impact.** No re-upload or re-index. Run `./ragdev upgrade 0.3.3`.

## 0.3.2 (23 December 2026)

Corrections after a second test by newcomers: the pages and charts now say what is true.

**Answers and sources**
- A quote must hold every number of its sentence that the source holds, or none is shown. A
  sentence can have several quotes when its numbers stand in different places.
- A source without a quote opens at the cited place instead of the start of its text.
- An answer from memory is marked. Searching without a model no longer claims to go by meaning.

**Signing in and out**
- The Back button, an old sign-in step or a sign-in service that is away lead to a page with a
  way forward, instead of raw JSON.
- When somebody signs out or in, other tabs notice: they clear themselves or reload. Until
  then the server refuses what they send, so no tab acts for another person.
- After a long pause you go straight to signing in and come back to the same page.

**Pages**
- Documents and Admin have addresses of their own, `/documents` and `/admin`.
- A failure is shown in a box, in plain words, with "Try again". A list that could not be
  loaded says so. A question that is too long is counted instead of being cut.
- Admin shows whether the worker runs, how files are searched, and for each problem what it
  means and which command helps.
- Adding a file that is there already, unchanged, says so.

**Charts**
- Tiles for the server, the worker and Redis. Five alert rules in Grafana, ready for your contact point.
- The first failure of each kind is counted too. A cancelled question is no error.
- New charts for the stages of an answer, tokens and documents.

**Other**
- The Python client waits as long as the server asks after a request limit.
- Setup shows each model check as it runs, and where the charts are even if a model fails.

**Upgrade impact.** No re-upload or re-index. Charts change with the upgrade. `ragdev_answers_total`
has a new result, `cancelled`. Run `./ragdev upgrade 0.3.2`.

## 0.3.1 (23 December 2026)

Corrections after a test by newcomers. No new features to learn.

**Answers**
- A quote is a whole sentence or table row, also where a PDF wraps its lines. A
  single table cell or a sentence that a page cuts off is no longer quoted.
- A source always shows its file name. A remembered answer no longer repeats the stage
  times and tokens of the first one.
- "Also follow connected facts" is offered only when there are facts to follow.

**Setup and settings**
- If the provider's search or ranking model fails during setup, the installer offers to
  search on this computer or to go without ranking. Later, before the first file:
  `./ragdev use search-here` and `./ragdev use no-ranking`.
- `./ragdev restart` and `./ragdev upgrade` check `reader.toml` first and leave the running
  server alone if it has a mistake. `ragdev config --check` only checks.
- A misspelt setting is named with the nearest right one. A setting outside `[ragdev]`,
  which was ignored without a word, is now an error.
- Installing under a private umask no longer hides the `imports` folder from the kit.

**Your own readers and questions**
- `ragdev read FILE --reader NAME` tries a file reader on one file and shows its whole error.
- A fault in a reader is reported as `extension_error` (503) instead of
  `document_parse_error` (422), and its reason is in the server's log.
- `ragdev evaluate` says which collections it searches, names files that are not in the
  library, and warns when a library is too small for "Evidence found" to mean much.

**Upgrade impact.** No re-upload or re-index. If `reader.toml` has a setting outside
`[ragdev]`, the upgrade names it and changes nothing until you move it. Run
`./ragdev upgrade 0.3.1`.

## 0.3.0 (23 December 2026)

A kit you can tune, test and extend without editing its code.

**Tune, test and extend**
- Every setting is explained, in the reference and with `ragdev config --explain`.
- `ragdev evaluate questions.csv` tests answers on your own questions: what was found,
  what was right, how long it took and how many model calls it used. `--compare` shows
  what changed since an earlier report. It replaces the old `evaluate` and
  `eval-materialize`, which only worked with one internal test set.
- `answer_instructions` and `facts_instructions` add your own wishes for the models.
- Your own file readers and splitters, as Python packages in the `extensions` folder.

**Daily use**
- Uploads go before fact reading, and no longer wait behind a slow fact model.
- Progress while an answer is made and while a file is read: in the reader, with
  `on_progress` in the Python client, and with `POST /v1/answer/stream`.
- An answer names the exact words each sentence rests on (`quotes`), with their line in
  text and Markdown files. The reader marks them and opens the source at that place.
- Each passage says why it was chosen (`found_by`). Files with the same name show
  their collection.
- `verification` reports the time of each stage, and tokens where the model service
  counts them. Both are also metrics.
- `import-folder` waits for the running worker instead of reporting its files as failed.
- Setup asks how many requests a minute your service allows, and shares them between
  answers and facts. A model your account may not use is explained as such.

**Upgrade impact.** No re-upload or re-index. The 0.1 names (`graphmind`,
`GRAPHMIND_*`) still work, with a warning, and end with 0.4. Run
`./ragdev upgrade 0.3.0`.

## 0.2.2 (23 December 2026)

Corrections and speed. No new features.

**Documents**
- The newest upload of a file always wins: when an earlier text is sent again,
  when a worker crashed, and when an old failure is tried again later. An upload
  overtaken that way ends with `superseded_by_upload`.
- A full queue or a crash no longer leaves a document that is "processing" for
  ever, and a version readers already use is no longer reported as failed.
- A file deleted while its replacement was being prepared leaves no text behind.
- When reading facts is turned off, no waiting passage is sent to the fact model.
- A failed replacement is shown on the Documents page and in the API (`update`),
  while the previous version stays in use.

**Answers**
- A checking model that contradicts itself, and an embedding service that mixes up
  its vectors, are refused. `citations_valid` is false when a sentence has no source.
- An answer is checked or not according to one reading of the switch, and is not
  remembered when part of the search was unavailable (`verification.degraded`).

**Speed**, with the same search results
- A search opens the database a few times instead of hundreds of times.
- Adding a document no longer slows down as the library grows.
- Large CSV and Word files are read in time proportional to their size.
- Slow questions no longer use up the threads that check sign-in.

**Operation and security**
- A restore fills and compares new volumes first, then switches. If anything fails,
  the data from before is used again. The previous volumes stay until you remove them.
- An upgrade also needs a running worker and consistent stores to count as done.
- The worker no longer receives sign-in secrets; they are now in `identity.env`.
- All services run without extra privileges. A hosted Ollama address needs HTTPS.
- The Python client does not repeat a deletion or a new collection whose reply was
  withheld, waits no longer than asked, and sends files without loading them whole.

**Upgrade impact.** No re-upload or re-index. The first start updates the database,
so going back to 0.2.1 needs the backup that the upgrade makes. Run
`./ragdev upgrade 0.2.2`.

## 0.2.1 (22 December 2026)

- Setup says **not ready** and exits with 1 when a model fails its check, and
  names the model and the provider's own reason. `admin models` shows it too.
- Model keys are read from `reader.env` alone. Correcting a key there is enough
  for the server and for `admin models`, also on earlier installations.
- A failed first upload no longer ties the library to that embedding model, and
  uploading a failed file again tries again.
- The Admin page shows how each model's last use went, not only that a key exists.
- New installations require passwords of at least 12 characters. Existing ones
  keep their policy; change it in Keycloak under Authentication, Policies.
- Setup mistakes such as a wrong key are no longer reported as worth retrying, by
  the server or the Python client. Damaged files get a clear reason. A wrong
  embedding key has its own code, `embedding_authentication_error`.
- New guide: [choosing and changing models](documentation/models.md), with mixed
  providers and rebuilding. The MCP guide gives the client ID and a complete
  example. Uninstalling is documented, and guide links work from PyPI.

**Upgrade impact.** No re-upload or re-index. Run `./ragdev upgrade 0.2.1`.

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
