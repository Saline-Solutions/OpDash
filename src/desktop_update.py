"""Discover and install desktop releases from a trusted GitHub or SSH publisher."""
import fcntl
import hashlib
import io
import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from desktop_brand import brand
from desktop_remote import ssh


def version_key(version):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)\.(\d+))?", version)
    if not match:
        raise ValueError("Expected a release version such as 1.2.3 or 1.2.3-rc.1.")
    major, minor, patch, stage, serial = match.groups()
    return (int(major), int(minor), int(patch), ("alpha", "beta", "rc", None).index(stage), int(serial or 0))


def installed():
    path = Path(__file__).with_name("VERSION")
    return path.read_text().strip() if path.exists() else "0.0.0"


ALREADY_CURRENT = "The installed version is already current."
METADATA_LIMIT = 1024 * 1024
PACKAGE_LIMIT = 32 * 1024 * 1024
UNPACK_LIMIT = 64 * 1024 * 1024
GITHUB_ASSET_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}


def validate_manifest(release):
    if not isinstance(release, dict) or release.get("product") != brand()[1]:
        raise ValueError("Release index belongs to a different product.")
    version = release.get("version")
    if not isinstance(version, str):
        raise ValueError("Release index has no valid version.")
    version_key(version)
    digest = release.get("sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Invalid release checksum.")
    return release


def latest(profile, directory):
    slug = brand()[1]
    path = PurePosixPath(directory or "releases/" + slug) / (slug + "-latest.json")
    return validate_manifest(json.loads(ssh(profile, ["cat", "--", str(path)])))


def github_repository(repository):
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}", repository):
        raise ValueError("Enter a GitHub release repository as owner/repository.")
    if repository.split("/")[1] in {".", ".."}:
        raise ValueError("Enter a GitHub release repository as owner/repository.")
    return repository


def github_asset_url(repository, version, filename):
    return f"https://github.com/{repository}/releases/download/v{version}/{filename}"


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if (urlsplit(req.full_url).hostname not in GITHUB_ASSET_HOSTS or parsed.scheme != "https"
                or parsed.netloc not in GITHUB_ASSET_HOSTS):
            raise ValueError("GitHub redirected the release to an unexpected address.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def github_read(url, limit):
    headers = {"User-Agent": brand()[0] + "-Updater"}
    if urlsplit(url).hostname == "api.github.com":
        headers.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with build_opener(ReleaseRedirect()).open(Request(url, headers=headers), timeout=20) as response:
            data = response.read(limit + 1)
    except HTTPError as error:
        if error.code == 404:
            raise ValueError("The GitHub repository has no matching published release or asset.") from error
        if error.code in (403, 429):
            raise ValueError("GitHub denied or rate limited the request. Try again later.") from error
        raise ValueError(f"GitHub returned HTTP {error.code}.") from error
    except (URLError, OSError) as error:
        raise ValueError("Could not download the GitHub release. Check the connection and try again.") from error
    if len(data) > limit:
        raise ValueError("GitHub release data exceeds the download limit.")
    return data


def latest_github(repository):
    repository = github_repository(repository)
    endpoint = f"https://api.github.com/repos/{repository}/releases/latest"
    metadata = json.loads(github_read(endpoint, METADATA_LIMIT))
    if not isinstance(metadata, dict) or metadata.get("draft") is not False or metadata.get("prerelease") is not False:
        raise ValueError("GitHub did not return a published stable release.")
    tag = metadata.get("tag_name")
    if not isinstance(tag, str) or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("The GitHub release tag must be a stable version such as v1.0.0.")
    version = tag[1:]
    slug = brand()[1]
    asset_name = f"{slug}-{version}.tar.gz"
    manifest_name = f"{slug}-latest.json"
    assets = metadata.get("assets")
    if not isinstance(assets, list):
        raise ValueError("GitHub release assets are missing.")
    matching = {}
    for name, limit in ((asset_name, PACKAGE_LIMIT), (manifest_name, METADATA_LIMIT)):
        found = [asset for asset in assets if isinstance(asset, dict) and asset.get("name") == name]
        if len(found) != 1 or found[0].get("state") != "uploaded":
            raise ValueError(f"The GitHub release must contain one uploaded {name}.")
        size = found[0].get("size")
        if type(size) is not int or not 0 < size <= limit:
            raise ValueError(f"The size of {name} is invalid for an update.")
        matching[name] = found[0]
    raw = github_read(github_asset_url(repository, version, manifest_name), METADATA_LIMIT)
    if len(raw) != matching[manifest_name]["size"]:
        raise ValueError("The GitHub manifest size does not match the published asset.")
    release = validate_manifest(json.loads(raw))
    if release["version"] != version:
        raise ValueError("The GitHub tag and release manifest versions do not match.")
    api_digest = matching[asset_name].get("digest")
    if api_digest is not None and api_digest != "sha256:" + release["sha256"]:
        raise ValueError("The GitHub asset checksum does not match the release manifest.")
    return dict(product=slug, version=version, sha256=release["sha256"], size=matching[asset_name]["size"])


def install(profile, directory, release):
    def fetch(filename):
        path = PurePosixPath(directory or "releases/" + brand()[1]) / filename
        return ssh(profile, ["cat", "--", str(path)], binary=True)
    return install_release(release, fetch)


def install_github(repository, release):
    repository = github_repository(repository)
    def fetch(filename):
        url = github_asset_url(repository, release["version"], filename)
        data = github_read(url, PACKAGE_LIMIT)
        if len(data) != release["size"]:
            raise ValueError("The GitHub download size does not match the published asset.")
        return data
    return install_release(release, fetch)


def install_release(release, fetch):
    validate_manifest(release)
    slug = brand()[1]
    version = release["version"]
    prefix = slug + "-" + version
    parent = Path(__file__).resolve().parent.parent
    with (parent / ".opdash-update.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Another update is running.") from exc
        if version_key(version) <= version_key(installed()):
            return ALREADY_CURRENT
        data = fetch(prefix + ".tar.gz")
        if len(data) > PACKAGE_LIMIT:
            raise ValueError("Release archive exceeds the download limit.")
        if hashlib.sha256(data).hexdigest() != release["sha256"]:
            raise ValueError("Download checksum mismatch. Installation was skipped.")
        with tempfile.TemporaryDirectory(prefix=slug + "-") as tmp:
            folder = Path(tmp) / prefix
            folder.mkdir()
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
                total = 0
                for count, member in enumerate(archive, 1):
                    total += member.size
                    if count > 256 or total > UNPACK_LIMIT:
                        raise ValueError("Release archive exceeds the extraction limit.")
                    parts = member.name.split("/")
                    if (not member.isfile() or len(parts) != 2 or parts[0] != prefix
                            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", parts[1])):
                        raise ValueError("Unexpected release archive member.")
                    with (folder / parts[1]).open("xb") as out:
                        out.write(archive.extractfile(member).read())
            if (folder / "VERSION").read_text().strip() != version:
                raise ValueError("Version mismatch in the downloaded release.")
            metadata = json.loads((folder / "desktop-brand.json").read_text())
            if metadata.get("slug") != slug:
                raise ValueError("Product mismatch in the downloaded release.")
            result = subprocess.run(["sh", "install.sh"], cwd=folder, capture_output=True, text=True)
            if result.returncode:
                raise ValueError(result.stderr.strip() or "The release installer failed.")
        return f"Installed {brand()[0]} {version}. Restart to use the new version."
