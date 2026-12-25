"""Private Docker lifecycle commands. Run through the installation's ragdev wrapper."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

STORES = ("app_data", "chroma_data", "neo4j_data", "postgres_data", "keycloak_data", "caddy_data")
FILES = ("compose.env", "reader.toml", "reader.env", "host-admin.env", "postgres-password",
         "keycloak-bootstrap-password", "neo4j.env", "realm-import.json")
# Installations from before Redis, or before the sign-in secrets had a file of their own, lack some.
OPTIONAL = ("grafana-password", "preparation.json", "redis.conf", "identity.env")
SIGN_IN = re.compile(r"RAGDEV_IDENTITY_[A-Z_]*(?:SECRET|KEY)\s*=")


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def settings(folder, *, source=None):
    # compose.env is generated as JSON strings. Never source settings as shell code.
    values = {}
    for line in (source or folder / "compose.env").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        key, raw = line.split("=", 1)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            raise ValueError("Invalid Compose setting")
        value = json.loads(raw) if raw.startswith('"') else raw
        if not isinstance(value, str) or any(c in value for c in "\r\n\0$"):
            raise ValueError("Invalid Compose value")
        values[key] = value
    if not re.fullmatch(r"(?:rdk|ragdev|graphmind)(?:-[a-z0-9][a-z0-9-]{0,39})?", values["COMPOSE_PROJECT_NAME"]):
        raise ValueError("Invalid project")
    if Path(values["RAGDEV_CONFIG_DIR"]).resolve() != folder.resolve():
        raise ValueError("Settings belong to another installation")
    return values


def image(env):
    return env.get("RAGDEV_APP_IMAGE") or env["COMPOSE_PROJECT_NAME"] + "-app:" + env.get("RAGDEV_IMAGE_TAG", "local")


def write(path, content, *, executable=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(content)
    if path.exists() and hasattr(os, "chown"):
        os.chown(temp.name, -1, path.stat().st_gid)
    os.chmod(temp.name, 0o750 if executable else 0o640)
    os.replace(temp.name, path)


def write_public(path, content):
    """For what every service may read, such as a logo."""
    write(path, content)
    os.chmod(path, 0o644)


def write_settings(folder, env):
    write(folder / "compose.env", "".join(f"{k}={json.dumps(v)}\n" for k, v in env.items()).encode())


def install(launcher, release, app, keycloak):
    """Activate the installer payload extracted from the exact application image."""
    folder = launcher.parent
    env = settings(folder)
    previous = launcher.read_text()
    legacy = env.get("RAGDEV_REALM") == "graphmind"  # It began as 0.1, and its data keep the old names.
    env.update(RAGDEV_APP_IMAGE=app, RAGDEV_KEYCLOAK_IMAGE_REF=keycloak,
               RAGDEV_REALM="graphmind" if legacy else "ragdev")
    kit = folder / "kit"
    shutil.copytree(release, kit)
    docker = kit / "deploy/docker"
    if legacy:
        # The old Postgres database, issuer, bootstrap login and absolute data paths
        # are contracts of the installed stack. Keep all private files byte-for-byte.
        for name in ("compose.yaml", "Caddyfile"):
            target = docker / name
            text = target.read_text()
            for old, new in (("ragdev_keycloak", "graphmind_keycloak"), ("ragdev-bootstrap", "graphmind-bootstrap"),
                             ("ragdev-realm.json", "graphmind-realm.json"), ("/realms/ragdev", "/realms/graphmind"),
                             ("/var/lib/ragdev", "/var/lib/graphmind")):
                text = text.replace(old, new)
            target.write_text(text)
    # A private umask can leave extracted files readable only by the installer.
    # Other service users read these public files through individual bind mounts.
    for path in (kit / "deploy/keycloak/ragdev-user-profile.json", docker / "identity-policy.json",
                 docker / "Caddyfile", docker / "monitoring/prometheus.yml", docker / "monitoring/alerts.yml", docker / "monitoring/datasource.yml",
                 docker / "monitoring/dashboards.yml", docker / "monitoring/ragdev.json"):
        path.chmod(0o644)
    # Recreate only paths to the operator tools. Retain optional model download commands.
    from tools.docker_configuration import launcher as command, open_folder
    write(folder / "ragdev", command(folder, docker, *kept_choices(previous)), executable=True)
    # Own file readers and splitters, and files to import. Upgrades leave what is in them alone.
    open_folder(folder / "extensions")
    open_folder(folder / "brand")
    if not (folder / "brand/brand.css").exists():
        write_public(folder / "brand/brand.css", b"")
    for name in ("imports", "models"):
        if (folder / name).is_dir():
            open_folder(folder / name)
    separate_sign_in(folder)
    write_settings(folder, env)


def kept_choices(launcher_text):
    """The optional Compose files and the model download that a launcher has."""
    download = ""
    if 'if [ "$1" = download-models ]; then' in launcher_text:
        start = launcher_text.index('if [ "$1" = download-models ]; then')
        download = launcher_text[start:launcher_text.index("\nexec docker compose", start) + 1]
    return ["compose.yaml", *(name for name in ("compose.monitoring.yaml", "compose.gpu.yaml", "compose.gpu-wsl.yaml")
                              if name in launcher_text)], download


def has_graphics_card():
    try:
        return Path("/usr/lib/wsl/lib/libcuda.so.1").exists() or b"nvidia" in run(
            "docker", "info", "--format", "{{json .Runtimes}}", stdout=subprocess.PIPE).stdout
    except (OSError, subprocess.CalledProcessError):
        return False


def set_values(text, values):
    """Change settings in reader.toml and leave everything else as its owner wrote it."""
    for name, value in values.items():
        line = f"{name} = {json.dumps(value)}"
        text, found = re.subn(rf"(?m)^{name}\s*=.*$", lambda _: line, text, count=1)
        if not found:
            text = text.replace("[ragdev]\n", f"[ragdev]\n{line}\n", 1)
    return text


def use(launcher, choices):
    """Do without a hosted model: search with one on this computer, or leave ranking out."""
    from tools.docker_configuration import SEARCH_HERE, download, graphics, launcher as command, open_folder
    folder, env = launcher.parent, settings(launcher.parent)
    changes = {"reranker_provider": "none"} if "no-ranking" in choices else {}
    saved = {name: (folder / name).read_bytes() for name in ("reader.toml", "compose.env", "ragdev")}
    if "search-here" in choices:
        status = json.loads(run(launcher, "admin", "status", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE).stdout)
        if any(not item["deleted"] for item in status["documents"]):
            raise RuntimeError("Files were added already, and they can only be found with the search model that read them. "
                               "See documentation/models.md for a change of model")
        changes.update(SEARCH_HERE)
    try:
        text = set_values(saved["reader.toml"].decode(), changes)
        write(folder / "reader.toml", text.encode())
        if "search-here" in choices:
            files, fetch = kept_choices(saved["ragdev"].decode())
            if not fetch:  # Otherwise Ollama is here already, for the answers.
                models = Path(env["RAGDEV_MODELS_DIR"])
                open_folder(models / "ollama")
                if has_graphics_card():
                    files.append(graphics())
                fetch = download(models, {SEARCH_HERE["embedding_model"]})
                write(folder / "ragdev", command(folder, compose_file(launcher).parent, files, fetch), executable=True)
                write_settings(folder, {**env, "COMPOSE_PROFILES": env.get("COMPOSE_PROFILES", "") + ",ollama"})
            run(launcher, "download-models")
            run(launcher, "up", "-d", "--no-build")
        run(launcher, "restart", "reader", "worker")
    except BaseException:
        for name, content in saved.items():
            write(folder / name, content, executable=name == "ragdev")
        print("Nothing was changed.", file=sys.stderr, flush=True)
        raise


def light(colour):
    """How bright a colour is to the eye, from 0 to 1, as accessibility rules measure it."""
    parts = [int(colour[at:at + 2], 16) / 255 for at in (1, 3, 5)]
    return sum(weight * (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4)
               for weight, part in zip((0.2126, 0.7152, 0.0722), parts))


def mixed(colour, other, share):
    return "#" + "".join(f"{round(int(colour[at:at + 2], 16) * (1 - share) + int(other[at:at + 2], 16) * share):02x}"
                         for at in (1, 3, 5))


def brand(launcher, args):
    """Give the kit's pages and the sign-in pages the installation's own name, colour, logo and contact."""
    parser = argparse.ArgumentParser(prog="ragdev brand", description=brand.__doc__)
    parser.add_argument("--name", help="shown on every page instead of RAG Developer Kit")
    parser.add_argument("--color", help="for buttons and links, such as #1a4d8f")
    parser.add_argument("--logo", type=Path, help="an SVG or PNG file of at most 512 KB, shown up to 40 pixels high")
    parser.add_argument("--contact", help="who helps with a forgotten password, shown on the sign-in pages, such as help@example.org")
    parser.add_argument("--reset", action="store_true", help="go back to the kit's own look")
    wanted = parser.parse_args(args)
    if wanted.reset == any((wanted.name, wanted.color, wanted.logo, wanted.contact)):
        parser.error("give --name, --color, --logo or --contact, or only --reset")
    folder = launcher.parent / "brand"
    known = folder / "brand.json"
    chosen = json.loads(known.read_text(encoding="utf-8")) if known.exists() and not wanted.reset else {}
    if wanted.name:
        if len(wanted.name) > 60 or not wanted.name.isprintable() or not wanted.name.strip():
            raise RuntimeError("Use a name of at most 60 characters")
        chosen["name"] = wanted.name.strip()
    if wanted.contact:
        if len(wanted.contact) > 120 or not wanted.contact.isprintable() or not wanted.contact.strip():
            raise RuntimeError("Use a contact of at most 120 characters")
        chosen["contact"] = wanted.contact.strip()
    if wanted.color:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", wanted.color):
            raise RuntimeError("Write the colour as # and six digits, such as #1a4d8f")
        if 1.05 / (light(wanted.color) + 0.05) < 4.5:
            raise RuntimeError("White text on this colour would be hard to read. Choose a darker one")
        chosen["color"] = wanted.color.lower()
    logo = None
    if wanted.logo:
        kind = wanted.logo.suffix.lower()
        logo = wanted.logo.read_bytes() if wanted.logo.is_file() and wanted.logo.stat().st_size <= 512 * 1024 else b""
        if not (kind == ".png" and logo.startswith(b"\x89PNG") or kind == ".svg" and b"<svg" in logo[:4096]):
            raise RuntimeError("The logo must be an SVG or PNG file of at most 512 KB")
        chosen["logo"] = "logo" + kind
    if wanted.reset or logo:
        for name in ("logo.svg", "logo.png"):
            (folder / name).unlink(missing_ok=True)
    if logo:
        write_public(folder / chosen["logo"], logo)
    rules = []
    if colour := chosen.get("color"):
        rules += [f"--brand:{colour}", f"--brand-dark:{mixed(colour, '#000000', 0.25)}", f"--brand-soft:{mixed(colour, '#ffffff', 0.9)}"]
    style = f":root{{{';'.join(rules)}}}\n" if rules else ""
    if chosen.get("logo"):  # On the sign-in pages. The kit's own pages have a place for it.
        style += f'#kc-header-wrapper::before{{height:40px;background-image:url("{chosen["logo"]}")}}\n'
    write_public(folder / "brand.css", style.encode())
    write_public(known, json.dumps(chosen, ensure_ascii=False).encode())
    run(launcher, "up", "-d", "--no-build")  # Tells the sign-in service the name and the contact.
    run(launcher, "restart", "keycloak", "reader")  # Both read the folder when they start.


def check_settings(launcher, app):
    """Refuse an upgrade before it stops anything, if the new release would not start with these settings."""
    found = subprocess.run([launcher, "admin", "config", "--check"], stdin=subprocess.DEVNULL, capture_output=True,
                           env={**os.environ, "RAGDEV_APP_IMAGE": app}).stderr.decode(errors="replace")
    for line in found.splitlines():
        if line.startswith('{"error"'):
            raise RuntimeError("The new release cannot use reader.toml as it is. " + json.loads(line)["message"])


def page_opens(launcher):
    try:
        with urllib.request.urlopen(settings(launcher.parent)["RAGDEV_READER_URL"] + "/", timeout=5) as reply:
            return reply.status == 200
    except OSError:
        return False


def worker_runs(launcher):
    found = run(launcher, "ps", "--status", "running", "--services", stdout=subprocess.PIPE)
    return b"worker" in found.stdout.split()


def problems(launcher):
    """The stores that do not hold what the library's records say. A model service may be away for a while."""
    try:
        found = subprocess.run([launcher, "admin", "doctor"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=1800).stdout.decode()
        return {item["name"] for item in json.loads(found[found.index("["):])
                if not item["available"] and item["name"] != "embedding" and not item["name"].endswith("reranker")}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return {"doctor"}


def start(launcher, *, known=None):
    """Start the services. With ``known``, also refuse any problem in the stores that is not among these."""
    run(launcher, "up", "-d", "--no-build")
    for _ in range(120):
        if page_opens(launcher) and worker_runs(launcher):
            break
        time.sleep(5)
    else:
        raise RuntimeError("The reader or the worker did not start")
    if known is not None:
        if new := problems(launcher) - set(known):
            raise RuntimeError("These did not pass their check: " + ", ".join(sorted(new)))
        if not worker_runs(launcher):
            raise RuntimeError("The worker does not keep running")


def volume_name(env, name):
    return env["COMPOSE_PROJECT_NAME"] + env.get("RAGDEV_DATA", "") + "_" + name


def volume(env, name, stream, *, restore=False):
    command = ["docker", "run", "--rm", "--name", f"{env['COMPOSE_PROJECT_NAME']}-copy-{name}", "--network", "none",
               "--user", "0:0", "--entrypoint", "/bin/sh", "-v", f"{volume_name(env, name)}:/data"]
    if restore:
        run(*command, "-i", image(env), "-ec", "find /data -mindepth 1 -delete; tar -C /data -xpf -", stdin=stream)
        stream.seek(0)
        run(*command, "-i", image(env), "-ec", "tar -C /data -df -", stdin=stream)  # Everything arrived as saved.
    else:
        run(*command, image(env), "-ec", "tar -C /data -cf - .", stdout=stream)


def compose_file(launcher):
    """The first Compose file this launcher uses."""
    parts = shlex.split(next(line for line in launcher.read_text().splitlines()
                             if line.startswith("exec docker compose")))
    return Path(parts[parts.index("-f") + 1])


def separate_sign_in(folder):
    """The worker needs no sign-in secrets, so they get a file that only the reader sees."""
    lines = (folder / "reader.env").read_text(encoding="utf-8").splitlines(keepends=True)
    secrets = [line for line in lines if SIGN_IN.match(line)]
    if not secrets and (folder / "identity.env").exists():
        return
    # A file left by an upgrade that was rolled back is replaced: reader.env was in use since.
    write(folder / "identity.env", "".join(secrets).encode())
    if hasattr(os, "chown"):
        os.chown(folder / "identity.env", -1, (folder / "reader.env").stat().st_gid)
    write(folder / "reader.env", "".join(line for line in lines if not SIGN_IN.match(line)).encode())


def check_store(path):
    """Only accept the regular files and directories used by the bundled services."""
    with tarfile.open(path, "r:") as store:
        seen = False
        for item in store:
            if (item.name.startswith("/") or ".." in Path(item.name).parts
                    or not (item.isfile() or item.isdir())):
                raise ValueError("Unsafe volume entry")
            seen = True
        if not seen:
            raise ValueError("Empty volume archive")


def backup(launcher, *, restart=True):
    folder = launcher.parent
    env = settings(folder)
    project = env["COMPOSE_PROJECT_NAME"]
    backups = folder / "backups"
    backups.mkdir(mode=0o700, exist_ok=True)
    for name in STORES:
        run("docker", "volume", "inspect", volume_name(env, name), stdout=subprocess.DEVNULL)
    run("docker", "image", "inspect", image(env), stdout=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory(dir=backups) as directory:
        work = Path(directory)
        result = backups / (time.strftime("ragdev-%Y%m%dT%H%M%SZ-", time.gmtime()) + work.name + ".tar.gz")
        try:
            run(launcher, "stop")
            for name in STORES:
                with (work / (name + ".tar")).open("xb") as target:
                    volume(env, name, target)
                check_store(work / (name + ".tar"))
            with tarfile.open(work / "settings.tar", "w") as archive:
                for name in FILES + OPTIONAL:
                    path = folder / name
                    if name in OPTIONAL and not path.exists():
                        continue
                    if not path.is_file() or path.is_symlink():
                        raise ValueError("Invalid settings file")
                    archive.add(path, name)
            (work / "backup.txt").write_text(f"project={project}\nimage={image(env)}\n")
            with tarfile.open(work / "archive.tmp", "x:gz", compresslevel=1) as archive:
                for member in work.iterdir():
                    if member.name != "archive.tmp":
                        archive.add(member, member.name)
            os.chmod(work / "archive.tmp", 0o600)
            (work / "archive.tmp").rename(result)
        except BaseException:
            start(launcher)
            raise
        if restart:
            start(launcher)
    return result


def restore(launcher, archive):
    """Validate the entire backup before touching running services. Only use trusted backups."""
    folder = launcher.parent
    env = settings(folder)
    with tempfile.TemporaryDirectory(dir=folder) as directory:
        work = Path(directory)
        with tarfile.open(archive, "r:gz") as source:
            allowed = {"backup.txt", "settings.tar", *(name + ".tar" for name in STORES)}
            for member in source:
                if member.isdir() and member.name == ".":
                    continue
                name = member.name.removeprefix("./")
                if not member.isfile() or name not in allowed:
                    raise ValueError("Unexpected backup entry")
                allowed.remove(name)
                with (work / name).open("xb") as dest:
                    shutil.copyfileobj(source.extractfile(member), dest)
            if allowed:
                raise ValueError("Incomplete backup")
        if "project=" + env["COMPOSE_PROJECT_NAME"] not in (work / "backup.txt").read_text().splitlines():
            raise ValueError("Backup belongs to another installation")
        with tarfile.open(work / "settings.tar") as source:
            for member in source:
                name = member.name.removeprefix("./")
                if name not in FILES + OPTIONAL:
                    continue  # Older backups also carried a launcher. Never install executable files.
                if not member.isfile():
                    raise ValueError("Invalid backup setting")
                with (work / name).open("xb") as dest:
                    shutil.copyfileobj(source.extractfile(member), dest)
        if not all((work / name).is_file() for name in FILES):
            raise ValueError("Incomplete settings")
        saved = settings(folder, source=work / "compose.env")
        if (saved["COMPOSE_PROJECT_NAME"] != env["COMPOSE_PROJECT_NAME"]
                or image(saved) != image(env)
                or saved.get("RAGDEV_KEYCLOAK_IMAGE_REF") != env.get("RAGDEV_KEYCLOAK_IMAGE_REF")
                or saved.get("RAGDEV_REALM") != env.get("RAGDEV_REALM")):
            raise ValueError("Restore with the original project, realm and release images")
        for name in STORES:
            check_store(work / (name + ".tar"))
        files = [name for name in FILES + OPTIONAL if (work / name).exists() and name != "compose.env"]
        if "RAGDEV_DATA" not in compose_file(launcher).read_text(encoding="utf-8"):
            # A release from before separate sets of volumes, during a rollback.
            run(launcher, "down")
            for name in STORES:
                with (work / (name + ".tar")).open("rb") as stream:
                    volume(env, name, stream, restore=True)
            for name in files:
                write(folder / name, (work / name).read_bytes())
            write_settings(folder, saved)
            start(launcher)
            return
        # Fill and compare a complete new set while the present one stays as it is, then switch by one setting.
        fresh = {**saved, "RAGDEV_DATA": time.strftime("-%Y%m%dt%H%M%Sz", time.gmtime())}
        made = []
        try:
            for name in STORES:
                made.append(volume_name(fresh, name))
                run("docker", "volume", "create", "--label", "com.docker.compose.project=" + env["COMPOSE_PROJECT_NAME"],
                    "--label", "com.docker.compose.volume=" + name, made[-1], stdout=subprocess.DEVNULL)
                with (work / (name + ".tar")).open("rb") as stream:
                    volume(fresh, name, stream, restore=True)
        except BaseException as failure:
            subprocess.run(["docker", "volume", "rm", "-f", *made], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            raise RuntimeError("The backup could not be unpacked. Nothing was changed") from failure
        before = {name: (folder / name).read_bytes() for name in [*files, "compose.env"] if (folder / name).exists()}
        run(launcher, "down")
        try:
            for name in files:
                write(folder / name, (work / name).read_bytes())
            write_settings(folder, fresh)
            start(launcher, known=())
        except BaseException as failure:
            subprocess.run([launcher, "down"], stderr=subprocess.DEVNULL)
            for name, content in before.items():
                write(folder / name, content)
            start(launcher)
            raise RuntimeError("Restore failed. The data from before is in use again") from failure
        print("Restored. The data from before is kept. When you no longer need it, remove it with:\n"
              "docker volume rm " + " ".join(volume_name(env, name) for name in STORES), flush=True)


def upgrade(launcher, release, app, keycloak):
    folder = launcher.parent
    new = folder / "ragdev"
    old = launcher.read_bytes()
    old_settings = (folder / "compose.env").read_bytes()
    kit = folder / "kit"
    if kit.exists() and not (kit / "deploy/docker/operations.py").is_file():
        raise ValueError("The kit directory is occupied")
    check_settings(launcher, app)
    known = problems(launcher)  # What was wrong before is not the new release's fault.
    saved = backup(launcher, restart=False)
    print("Backup", saved, flush=True)
    with tempfile.TemporaryDirectory(dir=folder) as directory:
        before = Path(directory) / "before"
        try:
            run(launcher, "down")
            if kit.exists():
                kit.rename(before)
        except BaseException:
            start(launcher)
            raise
        activated = False
        try:
            install(launcher, release, app, keycloak)
            activated = True
            start(new, known=known)
        except BaseException as failure:
            if activated:
                subprocess.run([new, "down"], stderr=subprocess.DEVNULL)
            if kit.exists():
                kit.rename(Path(directory) / "failed")
            if before.exists():
                before.rename(kit)
            write(launcher, old, executable=True)
            write(folder / "compose.env", old_settings)
            restore(launcher, saved)
            raise RuntimeError("Upgrade failed and rolled back to the previous release") from failure


def main():
    os.umask(0o077)
    launcher = Path(sys.argv[1]).resolve()
    action, *args = sys.argv[2:]
    if action == "backup" and not args:
        print(backup(launcher))
    elif action == "restore" and len(args) in (1, 2):
        if args[1:] != ["--yes"] and input("Replace all data and accounts? Type yes to continue: ") != "yes":
            raise ValueError("Nothing changed")
        restore(launcher, Path(args[0]))
    elif action == "upgrade" and len(args) <= 1:
        env = settings(launcher.parent)
        if "RAGDEV_APP_IMAGE" in env:
            os.environ.setdefault("RAGDEV_REPOSITORY", image(env).rsplit(":", 1)[0])
        # It has said what went wrong by itself.
        sys.exit(subprocess.run(["bash", ROOT / "setup.sh", "--upgrade", launcher.parent, *(args or ["latest"])]).returncode)
    elif action == "use" and args and set(args) <= {"search-here", "no-ranking"}:
        use(launcher, args)
        print(f"The settings are changed. To test the models: {launcher} admin models")
    elif action == "brand":
        brand(launcher, args)
        print("Done. Signing in works again in about half a minute. A browser may show an earlier logo or colour for up to an hour.")
    elif action in ("install", "install-upgrade") and len(args) == 2:
        (install if action == "install" else upgrade)(launcher, ROOT, *args)
    else:
        raise RuntimeError("Use ragdev backup, restore FILE [--yes], upgrade [VERSION], use search-here|no-ranking or brand")


if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(ROOT))
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc) if isinstance(exc, RuntimeError) else "Operation failed. Check the installation and backup.")
