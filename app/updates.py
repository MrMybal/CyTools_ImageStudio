"""Verify and stage GitHub release assets. Only app/ is swapped at startup."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from cytools_core import load_manifest
from cytools_core.storage import RuntimeLock
import requests

from settings import DATA, ROOT, RUNTIME

UPDATES = RUNTIME / "updates"
APP = ROOT / "app"
ASSET = "CyTools_ImageStudio-app.zip"
SIZE_LIMIT = 128 * 1024**2
REQUIRED = {"desktop.py", "studio_ui.py", "studio_runtime.py", "CyTool.json", "updates.py", "tool.py"}
VERSION_PATTERN = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")


def version(text):
    match = VERSION_PATTERN.fullmatch(text)
    if not match:
        raise ValueError("Updates require a numeric release version.")
    return tuple(map(int, match.groups()))


def check(repo):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or any(
            part in (".", "..") for part in repo.split("/")):
        raise ValueError("Enter the GitHub repository as owner/name.")
    with requests.get(f"https://api.github.com/repos/{repo}/releases/latest", timeout=(5, 15)) as response:
        response.raise_for_status()
        release = response.json()
    tag = release["tag_name"]
    if version(tag) <= version(load_manifest(APP / "CyTool.json")["version"]):
        return None
    item = next((item for item in release.get("assets", []) if item["name"] == ASSET), None)
    if item is None:
        raise ValueError(f"The release has no {ASSET} asset.")
    digest = item.get("digest", "")
    url = item["browser_download_url"]
    if not (url.lower().startswith(f"https://github.com/{repo.lower()}/releases/download/")
            and url.endswith("/" + ASSET) and re.fullmatch(r"sha256:[a-f0-9]{64}", digest or "")
            and 0 < item["size"] <= SIZE_LIMIT):
        raise ValueError("The GitHub release asset must have a valid provenance, size and SHA256.")
    return {"tag": tag, "url": url, "digest": digest[7:], "size": item["size"]}


def extract(archive, target, tag):
    with ZipFile(archive) as zip_file:
        entries = zip_file.infolist()
        if sum(entry.file_size for entry in entries) > SIZE_LIMIT or len(entries) > 10_000:
            raise ValueError("Update archive exceeds extraction limits.")
        names = set()
        for entry in entries:
            raw = entry.filename.rstrip("/")
            parts = PurePosixPath(raw).parts
            if (not parts or parts[0] != "app" or "\\" in raw or ":" in raw or
                    any(part in {"", ".", ".."} or part.endswith((" ", ".")) for part in raw.split("/")) or
                    stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("Update contains a path outside app/ or an unsupported link.")
            casefold = raw.lower()
            if casefold in names:
                raise ValueError("Update contains duplicate paths.")
            names.add(casefold)
            if entry.is_dir():
                continue
            destination = target.joinpath(*parts[1:])
            destination.parent.mkdir(parents=True, exist_ok=True)
            with zip_file.open(entry) as source, destination.open("xb") as output:
                shutil.copyfileobj(source, output)
    manifest = load_manifest(target / "CyTool.json")
    if manifest["id"] != "cy.tools.imagestudio" or version(manifest["version"]) != version(tag):
        raise ValueError("Update has a different tool identity or version.")
    if not all((target / name).is_file() for name in REQUIRED):
        raise ValueError("Update is missing application entry points.")
    for path in target.rglob("*.py"):
        compile(path.read_bytes(), str(path), "exec")


def stage(release):
    raise RuntimeError('Use this copy’s CyInstaller update command.')


def schedule(target):
    raise RuntimeError('Use this copy’s CyInstaller update command.')


def activate(target):
    raise RuntimeError('Use this copy’s CyInstaller update command.')


def apply_on_startup():
    return None


_pool = None
_future = None
_result = None
_staged = ""
_job = ""


def draw(studio):
    from cyinstaller_bridge import draw
    draw()
