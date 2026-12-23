"""Looking for a newer published release: one anonymous request to the public repo's releases API."""
import http.client
import json
import re
import sys
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from core.bootstrap import layout

PUBLIC_REPO = "AnthonyT33/DnD-Transcriber"
LATEST_URL = f"https://api.github.com/repos/{PUBLIC_REPO}/releases/latest"
USER_AGENT = "Tabletale"
TIMEOUT_S = 15
CHECKSUM_SUFFIX = ".sha256"
ASSET_URL_PREFIX = "https://github.com/"
JSON_LIMIT = 4 * 1024 * 1024
CHUNK_SIZE = 64 * 1024
ACCEPT_JSON = "application/vnd.github+json"
ACCEPT_ASSET = "application/octet-stream"

VERSION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


class UpdateError(Exception):
    """A download or update step failed; `kind` is offline, server, mismatch, disk, space or launch."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


@dataclass(frozen=True)
class Release:
    version: str
    notes: str
    installer_url: str
    checksum_url: str
    size: int


def parse_version(text):
    """(major, minor, patch) for a plain X.Y.Z string, else None."""
    if not isinstance(text, str):
        return None
    match = VERSION_RE.fullmatch(text)
    return tuple(int(part) for part in match.groups()) if match else None


def installer_name(version):
    return "Tabletale-Setup-" + version + ".exe"


def _find_asset(assets, name):
    for asset in assets:
        if isinstance(asset, dict) and asset.get("name") == name:
            url = asset.get("browser_download_url")
            if isinstance(url, str) and url.startswith(ASSET_URL_PREFIX):
                return asset
    return None


def parse_release(data):
    """The release a 'latest release' answer describes, or None unless it is one publishable, matching release."""
    if not isinstance(data, dict) or data.get("draft") is not False or data.get("prerelease") is not False:
        return None
    tag = data.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v") or parse_version(tag[1:]) is None:
        return None
    version = tag[1:]
    assets = data.get("assets")
    if not isinstance(assets, list):
        return None
    installer = _find_asset(assets, installer_name(version))
    checksum = _find_asset(assets, installer_name(version) + CHECKSUM_SUFFIX)
    if installer is None or checksum is None:
        return None
    size = installer.get("size")
    if type(size) is not int or size <= 0:
        return None
    body = data.get("body")
    return Release(version=version, notes=body if isinstance(body, str) else "",
                   installer_url=installer["browser_download_url"],
                   checksum_url=checksum["browser_download_url"], size=size)


def should_offer(latest, current, skipped):
    """True when `latest` is newer than `current` and newer than any release the user skipped."""
    newest, running = parse_version(latest), parse_version(current)
    if newest is None or running is None or newest <= running:
        return False
    skip = parse_version(skipped) if skipped is not None else None
    return skip is None or newest > skip


def current_version(app_dir):
    """The version in the shipped pyproject.toml when it is a plain X.Y.Z, else None; never raises."""
    try:
        with open(Path(app_dir) / "pyproject.toml", "rb") as f:
            version = tomllib.load(f)["project"]["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return version if parse_version(version) is not None else None


def is_installed(app_dir, platform):
    """True for the installed Windows layout; a dev checkout has no bundled pythonw.exe."""
    return platform == "win32" and layout(app_dir).base_pythonw.is_file()


def _read_limited(response, limit):
    data = response.read(limit + 1)
    if len(data) > limit:
        raise UpdateError("mismatch")
    return data


class UrllibClient:
    """The update HTTP client: anonymous GETs over the default (verifying) TLS context."""

    def _open(self, url, accept, extra=None):
        headers = {"User-Agent": USER_AGENT, "Accept": accept, **(extra or {})}
        request = urllib.request.Request(url, headers=headers)
        try:
            return urllib.request.urlopen(request, timeout=TIMEOUT_S)
        except urllib.error.HTTPError as error:
            raise UpdateError("server") from error
        except (OSError, http.client.HTTPException) as error:
            raise UpdateError("offline") from error

    def get_json(self, url):
        with self._open(url, ACCEPT_JSON) as response:
            try:
                return json.loads(response.read(JSON_LIMIT))
            except ValueError as error:
                raise UpdateError("server") from error
            except (OSError, http.client.HTTPException) as error:
                raise UpdateError("offline") from error

    def get_bytes(self, url, limit):
        with self._open(url, ACCEPT_ASSET) as response:
            try:
                return _read_limited(response, limit)
            except (OSError, http.client.HTTPException) as error:
                raise UpdateError("offline") from error

    def stream(self, url):
        """(chunks, total): `total` is the announced length or None; the connection closes when the chunks end."""
        response = self._open(url, ACCEPT_ASSET)
        announced = response.headers.get("Content-Length")
        total = int(announced) if announced is not None and announced.isdigit() else None
        return self._chunks(response), total

    def stream_from(self, url, start):
        """(chunks, start_used): ask for the bytes from `start`; `start_used` is 0 when the whole file came."""
        response = self._open(url, ACCEPT_ASSET, {"Range": f"bytes={start}-"} if start else None)
        if response.status != 206:
            return self._chunks(response), 0
        answered = re.match(r"bytes ([0-9]+)-", response.headers.get("Content-Range") or "")
        if answered is None or int(answered[1]) != start:
            response.close()
            raise UpdateError("server")
        return self._chunks(response), start

    @staticmethod
    def _chunks(response):
        try:
            while True:
                try:
                    chunk = response.read(CHUNK_SIZE)
                except (OSError, http.client.HTTPException) as error:
                    raise UpdateError("offline") from error
                if not chunk:
                    return
                yield chunk
        finally:
            response.close()


def newer_release(client, current):
    """The published release newer than `current`, or None; raises UpdateError when no usable release was read."""
    release = parse_release(client.get_json(LATEST_URL))
    if release is None:
        raise UpdateError("server")
    return release if should_offer(release.version, current, None) else None


def check_for_update(client, app_dir, skipped, platform=sys.platform):
    """The newer release to offer, or None; never raises, and makes no request outside an installed app."""
    try:
        if not is_installed(app_dir, platform):
            return None
        current = current_version(app_dir)
        if current is None:
            return None
        release = parse_release(client.get_json(LATEST_URL))
        if release is None or not should_offer(release.version, current, skipped):
            return None
        return release
    except Exception:  # a failed check must never reach the user or stop the app
        return None
