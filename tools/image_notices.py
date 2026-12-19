"""Index retained notices in the installed Linux image, with no network access."""
from __future__ import annotations

import hashlib
from importlib import metadata
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys

from packaging.utils import canonicalize_name

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.release_bundle import digest, supplemental_files


def is_notice(relative: str) -> bool:
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts:
        return False
    filename = path.name.upper()
    return (".dist-info/licenses/" in relative or filename.startswith(
        ("LICENSE", "LICENCE", "COPYING", "NOTICE", "COPYRIGHT")
    ) or "NOTICES" in filename or filename.endswith((".LICENSE", ".LICENCE")))


def retained(path: Path) -> dict:
    return {"path": path.as_posix(), "sha256": digest(path)}


def debian(packages: str, docs: Path) -> list[dict]:
    result = []
    for line in packages.splitlines():
        package, version = line.split("\t")
        copyright_file = docs / package.partition(":")[0] / "copyright"
        result.append({"name": package, "version": version, **retained(copyright_file)})
    return result


def check_wheel(wheel: dict, lock: str, version: str, payload: str) -> None:
    requirement = f"{wheel['name']}=={version}"
    block = re.search(rf"^{re.escape(requirement)}[ \t].*(?:\n[ \t]+.*)*", lock, re.MULTILINE)
    if (wheel["version"] != version or wheel["payload_sha256"] != payload or not block
            or "--hash=sha256:" + wheel["sha256"] not in block.group()):
        raise ValueError(f"Review the supplemental notice for {requirement}")


def payload_hash(dist, name):
    # Bind the selected lock hash to the installed package, including native libraries.
    pairs = sorted((p.as_posix(), digest(Path(dist.locate_file(p)))) for p in dist.files or ()
                   if p.parts[0] == name and ".." not in p.parts and p.suffix != ".pyc")
    return hashlib.sha256(json.dumps(pairs).encode()).hexdigest()


def supplements(folder, output, lock, installed):
    wheels = json.loads((folder / "wheels.json").read_text())
    for wheel in wheels:
        name = wheel["name"]
        dist = installed[name]
        check_wheel(wheel, lock, dist.version, payload_hash(dist, name))
    result = {}
    for item, raw in supplemental_files(folder / "supplemental.json", wheels):
        target = output / item["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        result.setdefault(item["distribution"], []).append({**item, **retained(target)})
    return result


def inventory(dist, extra=()):
    files = [retained(Path(dist.locate_file(p))) for p in dist.files or () if is_notice(p.as_posix())]
    files.extend(extra)
    if not files:
        raise ValueError(f"Missing licence or notice for {dist.name} {dist.version}")
    return {"name": dist.name, "version": dist.version, "license_expression": dist.metadata.get("License-Expression"),
            "files": sorted(files, key=lambda item: item["path"])}


def main():
    root = Path(__file__).resolve().parents[1]
    output = Path(sys.prefix) / "share/ragdev/third-party"
    output.mkdir()
    installed = {canonicalize_name(d.name): d for d in metadata.distributions()}
    lock = Path("/build/requirements.txt").read_text()
    extra = supplements(root / "deploy/docker/notices", output, lock, installed)
    packages = subprocess.check_output(["dpkg-query", "-W"], text=True)
    base = Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
    index = {
        "application": [inventory(installed[k], extra.get(k, ())) for k in sorted(installed)],
        "base_python": [inventory(d) for d in metadata.distributions(path=[str(base / "site-packages")])],
        "debian": debian(packages, Path("/usr/share/doc")),
        "common_licenses": [retained(f) for f in sorted(Path("/usr/share/common-licenses").iterdir())
                            if f.is_file()],
    }
    shutil.copyfile(root / "documentation/notices.md", output / "README.md")
    (output / "index.json").write_text(json.dumps(index, indent=2, sort_keys=True) + "\n")
    print("Retained notices", {k: len(v) for k, v in index.items()})


if __name__ == "__main__":
    main()
