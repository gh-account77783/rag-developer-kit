"""Host-local CLI for document import, reindexing, deletion, and queries."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import signal
import ssl
import sys
import threading
from dataclasses import asdict, replace
from pathlib import Path
from urllib.parse import urlparse

from .config import Settings
from .rag.components.contracts import Job, Outcome, QueryContext
from .compat import engine_name
from .errors import CollectionNotFoundError, ConfigurationError, EvaluationError, JobNotFoundError, PathValidationError, RagDevError
from .providers import ExtractiveProvider
from .host_admin import complete_submission, folder_sources, import_sources, index_status, selected_engines, wizard
from .overview import check_models, remember_people
from .parsing import IsolatedExtractor
from .service import RagDevApplication


def _import_options(parser):
    parser.add_argument("--enqueue-only", action="store_true")
    parser.add_argument("--engines", help="Comma-separated configured engine identifiers")
    parser.add_argument("--csv-delimiter", choices=("auto", "comma", "semicolon", "tab", "pipe"))


def _poll_seconds(value):
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Polling must be between 1 and 60 seconds") from exc
    if not math.isfinite(seconds) or not 1 <= seconds <= 60:
        raise argparse.ArgumentTypeError("Polling must be between 1 and 60 seconds")
    return seconds


def _run_worker(executor, poll_seconds):
    stop = threading.Event()
    previous = {}
    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.signal(signum, lambda *_: stop.set())
        executor.run_forever(stop, poll_seconds=poll_seconds)
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def _remember_people(settings: Settings, client) -> None:
    """Bring the Admin page up to date. What was asked for is already done, so a failure here is only reported."""
    async def everyone():
        return await client.list_accounts(), await client.list_apps()
    try:
        remember_people(settings, *asyncio.run(everyone()))
    except (RagDevError, OSError) as exc:
        print(f"The Admin page still shows the earlier list ({type(exc).__name__}).", file=sys.stderr)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ragdev", description="RAG Developer Kit host administration")
    parser.add_argument("--config", type=Path, help="TOML configuration file")
    parser.add_argument("--dotenv", type=Path, help="Environment file")
    parser.add_argument("--data-dir", type=Path, help="Private runtime data directory")
    parser.add_argument(
        "--allow-root",
        action="append",
        type=Path,
        help="Allowed import root; may be repeated",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init", help="Create private paths and initialize metadata")
    config_parser = subcommands.add_parser("config", help="Print redacted effective configuration, or explain a setting")
    config_parser.add_argument("--explain", nargs="?", const="", metavar="SETTING",
                               help="Say what a setting does; without a name, list all of them")
    config_parser.add_argument("--check", action="store_true",
                               help="Only say whether the settings, and the file readers they name, can be used")
    subcommands.add_parser("doctor", help="Check real storage dependencies")

    import_parser = subcommands.add_parser(
        "import", help="Import one PDF, DOCX, TXT, Markdown, or CSV document"
    )
    import_parser.add_argument("path", type=Path)
    _import_options(import_parser)

    folder_parser = subcommands.add_parser("import-folder", help="Import a bounded folder of supported documents")
    folder_parser.add_argument("path", type=Path)
    folder_parser.add_argument("--recursive", action="store_true")
    folder_parser.add_argument("--max-files", type=int, default=100)
    _import_options(folder_parser)
    read_parser = subcommands.add_parser(
        "read", help="Show the text read from one file, to try a file reader or splitter. Adds nothing")
    read_parser.add_argument("path", type=Path)
    read_parser.add_argument("--reader", help="Use this installed reader, even if the settings do not name it yet")
    read_parser.add_argument("--splitter", help="Use this installed splitter, even if the settings do not name it yet")
    subcommands.add_parser("wizard", help="Open the host-only configuration/import/status/job menu")

    reindex_parser = subcommands.add_parser(
        "reindex", help="Create and publish a version for the current parser/index configuration"
    )
    reindex_parser.add_argument("path", type=Path)
    _import_options(reindex_parser)

    delete_parser = subcommands.add_parser(
        "delete", help="Hide a document immediately and queue physical cleanup"
    )
    delete_parser.add_argument("document_id")
    delete_parser.add_argument("--enqueue-only", action="store_true")

    retry_parser = subcommands.add_parser("retry", help="Retry a failed durable job")
    retry_parser.add_argument("job_id")

    subcommands.add_parser("worker-once", help="Run at most one queued ingestion job")
    worker = subcommands.add_parser("worker", help="Run the existing durable queue until stopped")
    worker.add_argument("--poll-seconds", type=_poll_seconds, default=5.0)
    subcommands.add_parser("models", help="Ask each model in use one small question, to check that it works")
    facts_parser = subcommands.add_parser(
        "facts", help="Read facts in files uploaded before this was switched on, or that failed")
    facts_parser.add_argument("--again", action="store_true",
                              help="Read every passage again, for example after changing the model or facts_instructions")
    facts_parser.add_argument("reading", nargs="?", choices=("on", "off"),
                              help="Start or stop reading new uploads into the graph")
    checks_parser = subcommands.add_parser("checks", help="Show or change whether answers are checked")
    checks_parser.add_argument("checking", nargs="?", choices=("on", "off"),
                               help="Start or stop checking each answer sentence against its passages")
    subcommands.add_parser("status", help="List documents and durable jobs")
    subcommands.add_parser(
        "embedding-status", help="Compare configured and active index embedding fingerprints"
    )

    serve_parser = subcommands.add_parser(
        "serve", help="Run the authenticated browser and Streamable HTTP MCP service"
    )
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument('--ssl-certfile',type=Path,help='PEM certificate chain for a direct HTTPS listener')
    serve_parser.add_argument('--ssl-keyfile',type=Path,help='Protected PEM private key; requires --ssl-certfile')

    accounts_parser = subcommands.add_parser(
        "accounts", help="Host-only Keycloak account administration"
    )
    accounts_parser.add_argument(
        "action", choices=("list", "create", "reset-password", "make-admin", "make-reader", "disable", "enable",
                   "delete", "restore")
    )
    accounts_parser.add_argument("reference", nargs="?", help="Account UUID or exact email")
    accounts_parser.add_argument("--admin", action="store_true", help="With create: make the person an administrator")

    apps_parser = subcommands.add_parser("apps", help="Host-only administration of programs that use the API")
    apps_parser.add_argument("action", choices=("list", "create", "disable", "enable"))
    apps_parser.add_argument("name", nargs="?", help="App name, for example invoices")

    query_parser = subcommands.add_parser("query", help="Query active documents")
    query_parser.add_argument("question")
    query_parser.add_argument("--engine", type=engine_name, choices=("graph",), default="graph")
    query_parser.add_argument("--document", action="append", default=[], help="Active source document ID")
    query_parser.add_argument(
        "--extractive",
        action="store_true",
        help="Use the offline acceptance provider instead of the configured model",
    )

    evaluate_parser = subcommands.add_parser(
        "evaluate", help="Test answers against your own questions",
        description="Ask every question in a CSV file with the columns question, answer, files and place, then report "
                    "what was found, what was right and what it cost. It says how many model calls it needs first.")
    evaluate_parser.add_argument("questions", type=Path, help="The CSV file, or - to read it from the input")
    evaluate_parser.add_argument("--report", type=Path, help="Write every answer to this new JSON file, or - for the output")
    evaluate_parser.add_argument("--compare", type=Path, help="An earlier report, to show what changed")
    evaluate_parser.add_argument("--collection", help="Search one collection only, by its id")
    evaluate_parser.add_argument("--search-only", action="store_true", help="Judge the search alone, without answers")
    evaluate_parser.add_argument("--yes", action="store_true", help="Do not ask before using the models")
    return parser


def _settings(args: argparse.Namespace) -> Settings:
    explicit: dict[str, object] = {}
    if args.data_dir:
        explicit["data_dir"] = args.data_dir
    if args.allow_root:
        explicit["allowed_import_roots"] = tuple(args.allow_root)
    if getattr(args, "csv_delimiter", None):
        explicit["csv_delimiter"] = args.csv_delimiter
    return Settings.load(
        config_path=args.config,
        dotenv_path=args.dotenv,
        explicit=explicit,
    )


def _job_status(job: Job) -> dict[str, object]:
    return {
        "job_id": job.job_id,
        "operation": job.operation,
        "document_id": job.document_id,
        "version_id": job.version_id,
        "status": job.status.value,
        "attempt_count": job.attempt_count,
        "progress": job.progress,
        "error_code": job.error_code,
    }


def _explain(settings: Settings, wanted: str) -> str:
    """What a setting does, how to set it, and what it is now."""
    from .config import _ENV_KEYS
    from .settings_guide import GUIDE, explained

    texts = explained()
    if not wanted:
        return "\n\n".join(f"{title}\n{'-' * len(title)}\n" + "\n".join(f"  {name}: {text}" for name, text in items.items())
                           for title, _, items in GUIDE)
    name = _ENV_KEYS.get(wanted, wanted)
    if name not in texts:
        near = [item for item in texts if wanted.casefold() in item]
        raise ConfigurationError(f"There is no setting {wanted}." + (f" Did you mean: {', '.join(near)}?" if near else ""))
    now = settings.diagnostics().get(name, "<not shown>")
    variable = next((key for key, value in _ENV_KEYS.items() if value == name), "none")
    return f"{name}\n  {texts[name]}\n  Now: {json.dumps(now, ensure_ascii=False)}\n  Environment variable: {variable}"


def _read(settings: Settings, args: argparse.Namespace) -> str:
    """One file as the kit would read it: every section, the place a citation would name, and its passages."""
    if args.reader:
        settings = replace(settings, file_readers=(args.reader,))
    if args.splitter:
        settings = replace(settings, text_splitter=args.splitter)
    extractor = IsolatedExtractor(settings)
    extractor.show_output = True
    try:
        content = args.path.read_bytes()
    except OSError as exc:
        raise PathValidationError(f"The file could not be read: {exc}") from exc
    found = extractor.extract(content, args.path.suffix)
    lines = []
    for item in found.segments:
        cuts = "" if item.spans is None else f" {len(item.spans)} passages"
        lines += [f"[{item.locator}]{cuts}", item.text, ""]
    return "\n".join([*lines, f"{_count(len(found.segments), 'section')}, "
                               f"{sum(len(item.text) for item in found.segments)} characters, read as {found.media_type} "
                               f"by {found.extractor_fingerprint}"])


def _status(app: RagDevApplication) -> dict[str, object]:
    return {
        "schema_version": app.metadata.schema_version(),
        "installation_id": app.installation_id,
        "documents": [
            {
                "document_id": item.document_id,
                "display_name": item.display_name,
                "active_version_id": item.active_version_id,
                "deleted": item.deleted_at is not None,
                "indexes": index_status(app, item.document_id),
            }
            for item in app.metadata.list_documents()
        ],
        "jobs": [_job_status(item) for item in app.metadata.list_jobs()],
    }


def _report_submission(
    app: RagDevApplication,
    job: Job,
    *,
    enqueue_only: bool,
    warnings: tuple[str, ...] | None = None,
) -> None:
    current, failure = complete_submission(app, job, enqueue_only=enqueue_only)
    output = _status(app)
    output["submitted_job"] = _job_status(current)
    if warnings is not None:
        output["warnings"] = list(warnings)
    print(json.dumps(output, indent=2))
    if failure is not None:
        raise failure


def legacy_main() -> None:
    print("graphmind is deprecated. Use ragdev before 0.4.", file=sys.stderr)
    main()


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}{'' if number == 1 else 's'}"


def _evaluation_inputs(args: argparse.Namespace):
    from .evaluation import read_questions

    if args.report is not None and str(args.report) != "-" and args.report.exists():
        raise EvaluationError(f"{args.report} exists already; name a new file")
    try:
        questions = read_questions(sys.stdin.buffer.read() if str(args.questions) == "-" else args.questions.read_bytes())
        before = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        hint = ". Allow others to read it, for example with chmod a+r" if isinstance(exc, PermissionError) else ""
        raise EvaluationError(f"A file could not be read: {exc}{hint}") from exc
    return questions, before


def _evaluate(app: RagDevApplication, args: argparse.Namespace, questions, before) -> None:
    """Run the test. Everything said along the way goes to the error output, which leaves the output to the report."""
    from .evaluation import QuestionTest, absent, describe

    def say(text: str) -> None:
        print(text, file=sys.stderr, flush=True)

    if args.collection and app.metadata.collection(args.collection) is None:
        raise CollectionNotFoundError("There is no collection with this id")
    test = QuestionTest(app, collection=args.collection, search_only=args.search_only)
    calls, searched = test.calls(questions), test.searched()
    apps = app.metadata.app_names()
    shown = [f"{item['name']}{' of ' + apps[item['collection_id']] if item['collection_id'] in apps else ''} ({item['collection_id']}, {_count(item['files'], 'file')})" for item in searched["collections"]]
    say(f"Searching {_count(searched['files'], 'file')} in {_count(len(shown), 'collection')}: " + ", ".join(shown[:10])
        + (f" and {len(shown) - 10} more" if shown[10:] else "")
        + (". Search one alone with --collection and its id." if shown[1:] else "."))
    if missing := absent(questions, searched["names"]):
        say(f"Not in the library: {', '.join(missing[:10])}{' and more' if missing[10:] else ''}. "
            "Questions that name them count as not found.")
    say(f"{len(questions)} questions" + (f", about {calls} calls to your models. A hosted service may charge for them."
                                         if calls else ", without calls to an answering model."))
    if calls and not args.yes:
        try:
            if not sys.stdin.isatty():  # Nobody is there to ask, and waiting for them would never end.
                raise EOFError
            print("Go ahead? [y/N] ", end="", file=sys.stderr, flush=True)
            agreed = input().strip().casefold() in {"y", "yes"}
        except EOFError as exc:
            raise EvaluationError("Add --yes to go ahead") from exc
        if not agreed:
            say("Nothing was asked.")
            return
    report = test.run(questions, lambda number, row: say(
        f"{number}/{len(questions)} " + ", ".join(filter(None, (
            {True: "found", False: "not found"}.get(row.get("found")), row.get("verdict")))) + f": {row['question'][:80]}"))
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if str(args.report) == "-":
        print(text, end="")
    elif args.report is not None:
        args.report.write_text(text, encoding="utf-8")
    (say if str(args.report) == "-" else print)(describe(report, before))


def main(argv: list[str] | None = None) -> None:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        settings = _settings(args)
        if args.command == "config" and args.explain is not None:
            print(_explain(settings, args.explain))
            return
        if args.command == "config" and args.check:
            IsolatedExtractor(settings).extensions
            print("The settings are in order.")
            return
        if args.command == "read":
            print(_read(settings, args))
            return
        if args.command == "config":
            print(json.dumps(settings.diagnostics(), indent=2, ensure_ascii=False))
            return
        if args.command == "accounts":
            from .identity import KeycloakAdminClient

            settings.validate(require_identity_admin_secret=True)
            client = KeycloakAdminClient(settings)
            if args.action == "list":
                output = asyncio.run(client.list_accounts())
            else:
                if not args.reference:
                    parser.error("accounts action requires an account UUID or exact email")
                if args.action == "create":
                    output = asyncio.run(client.create_account(args.reference,
                                                               role="admin" if args.admin else "reader"))
                elif args.action == "reset-password":
                    output = asyncio.run(client.reset_password(args.reference))
                elif args.action in {"make-admin", "make-reader"}:
                    output = asyncio.run(client.set_role(args.reference, args.action.removeprefix("make-")))
                else:
                    output = asyncio.run(client.set_state(args.reference, args.action))
            print(json.dumps(output, indent=2, ensure_ascii=False))
            _remember_people(settings, client)
            return
        if args.command == "apps":
            from .identity import KeycloakAdminClient

            settings.validate(require_identity_admin_secret=True)
            client = KeycloakAdminClient(settings)
            if args.action == "list":
                output = asyncio.run(client.list_apps())
            else:
                if not args.name:
                    parser.error("apps action requires an app name")
                output = asyncio.run(client.create_app(args.name) if args.action == "create"
                                     else client.set_app_state(args.name, args.action))
            print(json.dumps(output, indent=2))
            _remember_people(settings, client)
            return
        if args.command == "serve":
            if args.port not in range(1, 65_536):
                parser.error("--port must be between 1 and 65535")
            if bool(args.ssl_certfile)!=bool(args.ssl_keyfile):
                parser.error('Direct HTTPS requires both --ssl-certfile and --ssl-keyfile')
            tls={}
            if args.ssl_certfile:
                if urlparse(settings.public_base_url).scheme!='https':
                    parser.error('A direct HTTPS listener requires an HTTPS public_base_url')
                try:
                    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    # Never prompt on a service's stdin for an encrypted key password.
                    context.load_cert_chain(args.ssl_certfile,args.ssl_keyfile,password=lambda:b'')
                except (OSError,ssl.SSLError) as exc:
                    raise ConfigurationError('The HTTPS certificate and private key could not be loaded') from exc
                tls={'ssl_certfile':str(args.ssl_certfile),'ssl_keyfile':str(args.ssl_keyfile)}
            settings.validate(require_identity_secrets=True)
            from .product_server import create_product_server

            try:
                import uvicorn
            except ImportError as exc:
                raise RagDevError("The server runtime is not installed") from exc
            with RagDevApplication(settings) as product_application:
                _, asgi = create_product_server(settings, product_application)
                stop_metrics = asgi.metrics.serve(settings.metrics_port) if settings.metrics_port else lambda: None
                try:
                    uvicorn.run(
                        asgi,
                        host=args.host,
                        port=args.port,
                        proxy_headers=True,
                        forwarded_allow_ips="127.0.0.1",
                        access_log=False,  # Protocol access logs include OAuth callback query credentials.
                        **tls,
                    )
                finally:
                    stop_metrics()
            return
        # Read first, so that a mistake in them shows before anything is opened or paid for.
        evaluation = _evaluation_inputs(args) if args.command == "evaluate" else None
        provider = ExtractiveProvider() if getattr(args, "extractive", False) else None
        with RagDevApplication(settings, provider=provider) as app:
            if args.command == "init":
                print(json.dumps(_status(app), indent=2))
            elif args.command == "doctor":
                statuses = [asdict(item) for item in app.readiness()]
                print(json.dumps(statuses, indent=2))
                if not all(item["available"] for item in statuses):
                    raise SystemExit(2)
            elif args.command in {"import", "reindex"}:
                submission = app.ingestion.prepare_import(args.path, engines=selected_engines(args.engines))
                _report_submission(app, submission.job, enqueue_only=args.enqueue_only,
                                   warnings=submission.warnings)
            elif args.command == "import-folder":
                paths = folder_sources(app, args.path, recursive=args.recursive, max_files=args.max_files)
                output = import_sources(app, paths, engines=selected_engines(args.engines),
                                        enqueue_only=args.enqueue_only, job_status=_job_status)
                print(json.dumps(output, indent=2, ensure_ascii=False))
                if output["failed_files"]:
                    raise SystemExit(2)
            elif args.command == "wizard":
                wizard(app, status=_status, job_status=_job_status)
            elif args.command == "delete":
                submission = app.ingestion.prepare_delete(args.document_id)
                _report_submission(app, submission.job, enqueue_only=args.enqueue_only)
            elif args.command == "retry":
                if app.metadata.job(args.job_id) is None:
                    raise JobNotFoundError("The requested job does not exist")
                app.metadata.retry_job(args.job_id)
                job = app.metadata.job(args.job_id)
                print(
                    json.dumps(
                        {"job_id": args.job_id, "status": job.status.value if job else None},
                        indent=2,
                    )
                )
            elif args.command == "worker-once":
                app.jobs.reconcile()
                job = app.jobs.run_once()
                print(json.dumps({"processed_job": job.job_id if job else None}, indent=2))
            elif args.command == "worker":
                with app.showing_life():
                    _run_worker(app.jobs, args.poll_seconds)
            elif args.command == "models":
                found = check_models(app)
                print(json.dumps(found, indent=2, ensure_ascii=False))
                if not all(item["works"] for item in found):
                    raise SystemExit(2)
            elif args.command == "facts" and args.reading:
                app.metadata.set_reading_facts(args.reading == "on")
                if args.reading == "on" and app.facts is not None and app.facts.model is not None:
                    app.facts.request_missing()  # Files uploaded while it was off.
                print(json.dumps({"on": app.metadata.reading_facts()}, indent=2))
            elif args.command == "facts":
                if app.facts is None or app.facts.model is None:
                    raise ConfigurationError("Reading facts is not configured")
                if not app.metadata.reading_facts():
                    raise ConfigurationError("Reading facts is turned off; turn it on with: ragdev facts on")
                app.facts.request_missing(again=args.again)
                print(json.dumps(app.facts.progress(), indent=2))
            elif args.command == "checks":
                if args.checking:
                    app.metadata.set_checking_answers(args.checking == "on")
                print(json.dumps({"on": app.answers.checks_answers()}, indent=2))
            elif args.command == "status":
                print(json.dumps(_status(app), indent=2))
            elif args.command == "embedding-status":
                if "graph" not in settings.enabled_engines:
                    raise ConfigurationError("RAG Developer Kit is not enabled for this installation")
                active = sorted({json.loads(index.recipe.configuration_json)["embedding"]
                                 for index in app.indexes.current("graph")})
                current = app.vector.embedding_fingerprint
                store = (app.hybrid.vector if app.hybrid is not None else app.vector).readiness()
                print(
                    json.dumps(
                        {
                            "configured_fingerprint": current,
                            "active_fingerprints": active,
                            "storage": store.detail,
                            "compatible": store.available and not (set(active) - {current}),
                            "rebuild": (
                                "Set a new collection_name, restart, and upload every file again. "
                                "See documentation/models.md."
                            ),
                        },
                        indent=2,
                    )
                )
            elif args.command == "query":
                options = ({"context": QueryContext(args.engine, tuple(args.document))}
                           if args.engine != "graph" or args.document else {})
                result = app.answers.query(args.question, **options)
                print(json.dumps(result.as_dict(), indent=2, ensure_ascii=False))
                if result.outcome is Outcome.ERROR:
                    raise SystemExit(3)
            elif args.command == "evaluate":
                _evaluate(app, args, *evaluation)
    except RagDevError as exc:
        print(json.dumps({"error": exc.code, "message": str(exc)}), file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
