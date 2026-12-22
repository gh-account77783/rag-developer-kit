"""Thin container process launcher; application behavior stays in RAG Developer Kit CLI."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

SECRETS = Path('/run/secrets')
MODEL_KEY = re.compile(r'((?:RAGDEV|GRAPHMIND)_[A-Z0-9_]*API_KEY)\s*=(.*)')


def model_keys(secrets=SECRETS):
    """Host commands use the server's own model keys, and only those of its secrets.

    Earlier installations hold a second copy for host commands, which this overrides:
    correcting a key in reader.env must be enough.
    """
    def read(name):
        found = {}
        for line in (secrets / name).read_text(encoding='utf-8').splitlines():
            if match := MODEL_KEY.fullmatch(line.strip()):
                value = match[2].strip()
                found[match[1]] = json.loads(value) if value.startswith('"') else value.strip("'")
        return found

    return {**dict.fromkeys(read('host_admin_env'), ''), **read('reader_env')}


def sign_in_secrets(secrets=SECRETS):
    """Only the reader is given these. Installations not yet upgraded keep them in reader.env."""
    path = secrets / 'identity_env'
    if not path.is_file():
        return {}
    found = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = (part.strip() for part in line.split('=', 1))
            found[key] = json.loads(value) if value.startswith('"') else value.strip("'")
    return found


def command(arguments):
    if not arguments:
        raise ValueError('Choose reader, worker, chroma, identity-setup or admin')
    role, *extra = arguments
    python = '/opt/ragdev/bin/python'
    if role == 'chroma' and not extra:
        return ['/opt/ragdev/bin/chroma', 'run', '--path', '/var/lib/chroma',
                '--host', '127.0.0.1', '--port', '18001']
    if role == 'identity-setup' and not extra:
        return [python, '-I', '-B', '/opt/ragdev-container/bootstrap_identity.py']
    if role not in {'reader', 'worker', 'admin'} or (extra and role != 'admin'):
        raise ValueError('Invalid container role or arguments')
    dotenv = '/run/secrets/host_admin_env' if role == 'admin' else '/run/secrets/reader_env'
    base = [python, '-I', '-B', '-m', 'rag_developer_kit.cli', '--config', '/etc/ragdev/reader.toml',
            '--dotenv', dotenv]
    if role == 'reader':
        return [*base, 'serve', '--host', '127.0.0.1', '--port', '18000']
    if role == 'worker':
        return [*base, 'worker', '--poll-seconds', '1']
    return [*base, *(extra or ['wizard'])]


def main():
    try:
        arguments = command(sys.argv[1:])
        if sys.argv[1] == 'admin':
            os.environ.update(model_keys())
        if sys.argv[1] == 'reader':
            os.environ.update(sign_in_secrets())
        Path(os.environ.get('HOME', '/var/lib/ragdev/home')).mkdir(parents=True, exist_ok=True, mode=0o700)
        os.execv(arguments[0], arguments)
    except (OSError, ValueError) as exc:
        raise SystemExit('Container launch failed: ' + type(exc).__name__) from None


if __name__ == '__main__':
    main()
