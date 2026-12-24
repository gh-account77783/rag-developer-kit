"""Build an allowlisted snapshot and verify its wheel in a clean temporary venv.

Run with CPython 3.13 in a test venv containing the pinned build backends.
Dependencies are installed under the checked-in constraints; PyPI access may be
required. No existing environment or checkout is installed into or cleaned.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BUILD_FILES = (
    "pyproject.toml", "MANIFEST.in", "README.md", "documentation/AUTH_AND_MCP.md", "documentation/DEPENDENCIES.md", "documentation/ARCHITECTURE.md", "documentation/RELEASE_BUNDLES.md",
    "config/ragdev.example.toml", "config/.env.example", "config/constraints/core-py313.txt", "config/constraints/linux-py313.txt",
    "config/constraints/engines-py313.txt", "config/artifacts/cpu-torch-cp313.json",
    "deploy/keycloak/README.md", "deploy/keycloak/ragdev-realm.template.json",
    "deploy/keycloak/ragdev-user-profile.json", "deploy/acceptance/README.md",
    "tools/run_real_acceptance.py", "tools/mcp_acceptance.py",
    "tools/ubuntu_service_files.py", "tools/ubuntu_backend_files.py", "tools/ubuntu_release_files.py", "deploy/native/README.md",
    "tools/ubuntu_installation.py", "tools/ubuntu_configuration.py", "tools/UBUNTU_INSTALLATION.md",
    "tools/windows_service_files.py", "tools/windows_service_host.py", "tools/windows_installation.py",
    "tools/windows_operations.py", "tools/WINDOWS_INSTALLATION.md", "tools/WINDOWS_OPERATIONS.md",
    "deploy/native/windows.example.json",
    "deploy/native/ubuntu.example.json", "deploy/native/ubuntu.backends.example.json",
    "tools/build_keycloak_revocation.py",
    "deploy/keycloak/themes/ragdev/email/theme.properties",
    "deploy/keycloak/themes/ragdev/email/messages/messages_en.properties",
    "deploy/keycloak/themes/ragdev/login/theme.properties",
    "deploy/keycloak/themes/ragdev/login/footer.ftl",
    "deploy/keycloak/themes/ragdev/login/messages/messages_en.properties",
    "deploy/keycloak/themes/ragdev/login/resources/css/ragdev.css",
    "deploy/keycloak/themes/ragdev/login/resources/brand/brand.css",
    "deploy/keycloak/revocation-src/org/ragdev/keycloak/PasswordRevocationFactory.java",
    "deploy/keycloak/revocation-src/META-INF/services/org.keycloak.events.EventListenerProviderFactory",
)

BUILD_FILES += (
    "tools/docker_configuration.py", "tools/identity_configuration.py", "tools/bundle_installer.py",
    "deploy/docker/Dockerfile", "deploy/docker/compose.yaml", "deploy/docker/Caddyfile",
    "deploy/docker/runtime.py", "deploy/docker/bootstrap_identity.py", "deploy/docker/healthcheck.py",
    "deploy/docker/keycloak-start.sh", "deploy/docker/profile.example.json", "deploy/docker/identity-policy.json",
    "deploy/docker/README.md", "deploy/docker/Dockerfile.dockerignore", "deploy/docker/requirements-hosted.txt", "deploy/docker/requirements-local.txt", "deploy/docker/.gitignore", "deploy/docker/.gitattributes",
    "setup.sh", "deploy/docker/compose.gpu.yaml", "deploy/docker/compose.gpu-wsl.yaml",
    "deploy/docker/compose.monitoring.yaml", "deploy/docker/operations.py", "deploy/docker/monitoring/prometheus.yml", "deploy/docker/monitoring/alerts.yml", "deploy/docker/monitoring/datasource.yml", "deploy/docker/monitoring/dashboards.yml", "deploy/docker/monitoring/ragdev.json",
)
OPERATOR_FILES = BUILD_FILES[3:]
BUILD_FILES += (
    "LICENSE", "LICENSING.md", "documentation/notices.md",
    "tools/image_notices.py", "tools/release_bundle.py",
    "deploy/docker/notices/flatbuffers.LICENSE", "deploy/docker/notices/tokenizers.LICENSE",
    "deploy/docker/notices/wheels.json", "deploy/docker/notices/supplemental.json",
    "tools/build_assets.py", "assets/web/ragdev.css", "assets/web/ragdev.js",
    "tools/frontend_assets.py", "assets/web/THIRD_PARTY_NOTICES.txt", "assets/web/ragdev.frontend.json",
    "frontend/package.json", "frontend/package-lock.json", "frontend/tsconfig.json", "frontend/vite.config.mjs",
    "frontend/src/admin.tsx", "frontend/src/answer.ts", "frontend/src/api.ts", "frontend/src/components.tsx", "frontend/src/documents.tsx", "frontend/src/main.tsx", "frontend/src/problems.ts", "frontend/src/session.ts", "frontend/src/types.ts",
    "frontend/src/style.css", "frontend/src/assets.d.ts", "frontend/tests/api.test.mjs", "frontend/tests/answer.test.mjs", "frontend/tests/session.test.mjs", "frontend/tests/tables.test.mjs",
    "frontend/README.md", "frontend/.gitignore",
)


def run(command, *, cwd: Path, env: dict[str, str]) -> None:
    subprocess.run([str(item) for item in command], cwd=cwd, env=env, check=True)


def inspect_archive(path: Path) -> None:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
        allowed = ("graphmind/", "rag_developer_kit/", "rag_developer_kit-0.3.3.dist-info/", "rag_developer_kit-0.3.3.data/data/share/ragdev/")
        if not all(name.startswith(allowed) for name in names):
            raise RuntimeError("Wheel contains files outside the explicit package/operator allowlist")
        for required in (
            "rag_developer_kit/parsing.py", "rag_developer_kit/product_server.py", "rag_developer_kit/identity.py",
            "rag_developer_kit/rag/graph/engine.py", "rag_developer_kit/rag/graph/reference_graph.py",
            "rag_developer_kit/rag/components/contracts.py", "rag_developer_kit/rag/components/pipeline.py",
            "rag_developer_kit/rag/components/vector_store.py", "rag_developer_kit/web/assets.py",
            "rag_developer_kit/web/static/ragdev.css", "rag_developer_kit/web/static/ragdev.js",
            "rag_developer_kit/web/static/THIRD_PARTY_NOTICES.txt", "rag_developer_kit/web/static/ragdev.frontend.json",
            "rag_developer_kit/rag/components/pdf_pages.py",
        ):
            if required not in names:
                raise RuntimeError(f"Wheel omitted required module: {required}")
        for licence in ("LICENSE", "LICENSING.md"):
            if not any(name.endswith(".dist-info/licenses/" + licence) for name in names):
                raise RuntimeError(f"Wheel omitted licence: {licence}")
        for required in OPERATOR_FILES:
            if required == "MANIFEST.in":
                continue
            suffix = "/share/ragdev/" + required
            if not any(name.endswith(suffix) for name in names):
                raise RuntimeError(f"Wheel omitted operator asset: {required}")
    else:
        with tarfile.open(path) as archive:
            names = [item.name for item in archive.getmembers() if item.isfile()]
        for licence in ("LICENSE", "LICENSING.md"):
            if not any(name.split("/", 1)[-1] == licence for name in names):
                raise RuntimeError(f"Source archive omitted licence: {licence}")
        for name in names:
            relative = "/".join(name.split("/")[1:])
            allowed = relative in BUILD_FILES or relative in {"PKG-INFO", "setup.cfg"}
            allowed |= relative.startswith(("src/rag_developer_kit/", "src/graphmind/")) or relative.startswith("src/rag_developer_kit.egg-info/")
            if not allowed:
                raise RuntimeError(f"Source archive contains non-allowlisted file: {relative}")
    forbidden = ("__pycache__", ".pyc", ".pyo", "/.env", "/docs/", "/legacy/", "/Crawler/", "/VectorStore/")
    for name in names:
        # The secret-free .env.example is a required template, not a runtime dotenv.
        if name.endswith("/.env.example"):
            continue
        if any(part in name for part in forbidden) or ".." in Path(name).parts:
            raise RuntimeError("Archive contains excluded runtime/private content")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional directory to retain verified artifacts/report")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 13):
        parser.error("Current supported package/test baseline is CPython 3.13")
    env = dict(os.environ)
    for key in list(env):
        if key.startswith(("RAGDEV_", "GRAPHMIND_", "NEO4J_", "OLLAMA_")) or key in {"PYTHONPATH", "PYTHONHOME"}:
            env.pop(key)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="ragdev-package-") as temporary:
        root = Path(temporary)
        snapshot = root / "source"
        for relative in BUILD_FILES:
            target = snapshot / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, target)
        shutil.copytree(ROOT / "src/graphmind", snapshot / "src/graphmind",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
        shutil.copytree(ROOT / "src" / "rag_developer_kit", snapshot / "src" / "rag_developer_kit",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
        dist = root / "dist"
        run([sys.executable, "-m", "build", "--no-isolation", "--config-setting=--build-option=--bdist-dir=b",
             "--outdir", dist, snapshot], cwd=root, env=env)
        artifacts = sorted(dist.iterdir())
        if len(artifacts) != 2:
            raise RuntimeError("Expected exactly one wheel and one source archive")
        for artifact in artifacts:
            inspect_archive(artifact)
        wheel = next(path for path in artifacts if path.suffix == ".whl")
        target_venv = root / "installed"
        venv.EnvBuilder(with_pip=True).create(target_venv)
        python = target_venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run([python, "-m", "pip", "install", "--constraint", snapshot / "config/constraints/core-py313.txt",
             "--constraint", snapshot / "config/constraints/linux-py313.txt",
             "--constraint", snapshot / "config/constraints/engines-py313.txt",
             f"{wheel}[test]"], cwd=root, env=env)
        run([python, "-m", "pip", "check"], cwd=root, env=env)
        run([python, "-c", "import rag_developer_kit, pathlib, sys; p=pathlib.Path(rag_developer_kit.__file__).resolve(); "
             "assert p.is_relative_to(pathlib.Path(sys.prefix).resolve()), p; print('Installed import:', p)"], cwd=root, env=env)
        run([python, "-c", "from importlib.resources import files; "
             "from rag_developer_kit.web.assets import ASSET_NAMES, read_asset; "
             "assert all(files('rag_developer_kit.web').joinpath('static', n).is_file() and read_asset(n) "
             "for n in ASSET_NAMES); print('Installed browser resources: passed')"], cwd=root, env=env)
        run([python, "-m", "rag_developer_kit.cli", "--help"], cwd=root, env=env)
        run([python, "-m", "rag_developer_kit.cli", "serve", "--help"], cwd=root, env=env)
        run([python, "-m", "rag_developer_kit.cli", "accounts", "--help"], cwd=root, env=env)
        # Tests need development fixture/legacy namespaces, not checkout src.
        # ragdev exists only under src/, so this cannot shadow the installed wheel.
        env["PYTHONPATH"] = str(ROOT)
        run([python, "-c", "import rag_developer_kit, pathlib, sys; "
             "assert pathlib.Path(rag_developer_kit.__file__).resolve().is_relative_to(pathlib.Path(sys.prefix).resolve())"],
            cwd=root, env=env)
        run([python, "-B", "-m", "unittest", "discover", "-s", ROOT / "tests",
             "-t", ROOT, "-v"], cwd=root, env=env)
        report = {
            "python": sys.version.split()[0], "platform": sys.platform,
            "installed_wheel_suite": "passed", "pip_check": "passed", "archive_allowlist": "passed",
            "external_services": "not tested",
            "sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in artifacts},
        }
        if args.output:
            args.output.mkdir(parents=True, exist_ok=True)
            for artifact in artifacts:
                shutil.copy2(artifact, args.output / artifact.name)
            (args.output / "package-verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
