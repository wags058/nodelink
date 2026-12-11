"""GitHub release discovery and bounded, verified firmware downloads."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from nodelink.firmware.package import MAX_SIZE, load_package, version_tuple

DEFAULT_REPOSITORY = "wags058/lumaseq"
API = "https://api.github.com"
ASSET_NAME = re.compile(r"lumaseq-(\d+\.\d+\.\d+\+\d+)\.nlfw")

class ReleaseError(ValueError):
    pass

def validate_repository(value):
    value = str(value).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        raise ReleaseError("Use a GitHub repository in owner/name format.")
    if any(part.endswith(".git") or part in (".", "..") for part in value.split("/")):
        raise ReleaseError("Use owner/name without .git.")
    return value

def github_token():
    """Reuse existing credentials; never prompt or write a token to settings/logs."""
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    env = os.environ.copy()
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        if shutil.which("gh"):
            result = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                                    capture_output=True, text=True, timeout=10, env=env,
                                    creationflags=flags)
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        if shutil.which("git"):
            result = subprocess.run(["git", "credential", "fill"],
                                    input="protocol=https\nhost=github.com\n\n",
                                    capture_output=True, text=True, timeout=15, env=env,
                                    creationflags=flags)
            fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
            if result.returncode == 0:
                return fields.get("password", "")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""

class GithubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlparse(newurl)
        if url.scheme != "https" or url.username or url.password or not (
            url.hostname in ("github.com", "api.github.com", "objects.githubusercontent.com",
                             "release-assets.githubusercontent.com")
            or (url.hostname or "").endswith(".githubusercontent.com")
        ):
            raise ReleaseError("GitHub returned an unsupported download location.")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if url.hostname != urllib.parse.urlparse(req.full_url).hostname:
            redirected.remove_header("Authorization")
        return redirected

def request(url, token="", *, binary=False):
    if not url.startswith(API + "/repos/"):
        raise ReleaseError("Unsupported GitHub API address.")
    headers = {"User-Agent": "NodeLink-firmware-updater",
               "Accept": "application/octet-stream" if binary else "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = "Bearer " + token
    return urllib.request.build_opener(GithubRedirect()).open(
        urllib.request.Request(url, headers=headers), timeout=30)

def _json(url, token):
    with request(url, token) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ReleaseError("GitHub's release response is too large.")
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise ReleaseError("GitHub returned an invalid release response.") from exc
    return value

def api_error(error):
    if isinstance(error, urllib.error.HTTPError):
        if error.code in (401, 404):
            return ReleaseError("Sign in to GitHub with access to this repository, then check again.")
        if error.code in (403, 429):
            return ReleaseError("GitHub denied this request or reached its rate limit. Try again later.")
    return ReleaseError("Couldn't reach GitHub. Check your connection and try again.")

def check_release(repository, installed=None, *, token=None):
    repository = validate_repository(repository)
    token = github_token() if token is None else token
    base = API + "/repos/" + repository
    try:
        try:
            release = _json(base + "/releases/latest", token)
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            # Private repositories and repositories with no releases both return 404.
            _json(base, token)
            return {"repository": repository, "available": False, "version": "",
                    "message": "No firmware releases published yet."}
    except (urllib.error.URLError, OSError, subprocess.SubprocessError) as exc:
        raise api_error(exc) from None
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        raise ReleaseError("No stable firmware release is available.")
    candidates = []
    for asset in release.get("assets", []):
        if not isinstance(asset, dict):
            continue
        match = ASSET_NAME.fullmatch(str(asset.get("name", "")))
        if match and asset.get("state") == "uploaded":
            version = match.group(1)
            version_tuple(version)
            if type(asset.get("id")) is not int or asset["id"] <= 0:
                continue
            if type(asset.get("size")) is not int or not 0 < asset["size"] <= MAX_SIZE:
                continue
            candidates.append((version_tuple(version), version, asset))
    if not candidates:
        return {"repository": repository, "available": False, "version": "",
                "message": "No compatible firmware package is published in the latest release."}
    _, version, asset = max(candidates, key=lambda item: item[0])
    newer = installed is None or version_tuple(version) > version_tuple(installed)
    return {"repository": repository, "version": version, "available": newer,
            "message": "Update available." if newer else "You're up to date.",
            "asset": {"id": asset["id"], "name": asset["name"], "size": asset["size"],
                      "digest": asset.get("digest")},
            "tag": str(release.get("tag_name", ""))}

def download_release(release, directory, *, token=None, progress=lambda percent: None):
    repository = validate_repository(release["repository"])
    asset = release.get("asset", {})
    if (type(asset.get("id")) is not int or asset["id"] <= 0
            or type(asset.get("size")) is not int or not 0 < asset["size"] <= MAX_SIZE):
        raise ReleaseError("This release has no valid firmware download.")
    name = asset.get("name", "")
    match = ASSET_NAME.fullmatch(name)
    if not match or match.group(1) != release.get("version"):
        raise ReleaseError("Release package version is invalid.")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{repository.replace('/', '-')}-{asset['id']}.nlfw"
    def validate(path):
        if path.stat().st_size != asset["size"]:
            raise ReleaseError("Firmware download is incomplete.")
        digest = asset.get("digest")
        if digest is not None:
            if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                raise ReleaseError("GitHub returned an invalid firmware checksum.")
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest[7:]:
                raise ReleaseError("Firmware download checksum failed. Check for updates and retry.")
        package = load_package(path)
        if package.info.version != release["version"]:
            raise ReleaseError("Downloaded firmware version doesn't match the release.")
        return str(package.path)
    if path.is_file():
        try:
            return validate(path)
        except (OSError, ValueError):
            path.unlink(missing_ok=True)
    temporary = path.with_suffix(".part")
    token = github_token() if token is None else token
    url = API + f"/repos/{repository}/releases/assets/{asset['id']}"
    try:
        with request(url, token, binary=True) as response, temporary.open("wb") as stream:
            total = 0
            while chunk := response.read(64 * 1024):
                total += len(chunk)
                if total > asset["size"] or total > MAX_SIZE:
                    raise ReleaseError("Firmware download exceeds its expected size.")
                stream.write(chunk)
                progress(min(100, total * 100 // asset["size"]))
        validate(temporary)
        temporary.replace(path)
        return str(path.resolve())
    except (urllib.error.URLError, OSError) as exc:
        raise api_error(exc) from None
    finally:
        temporary.unlink(missing_ok=True)

def main():
    import sys
    action, spec_path = sys.argv[1:3]
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    def emit(**event):
        print(json.dumps(event), flush=True)
    try:
        if action == "check":
            emit(result=check_release(spec["repository"], spec.get("installed")))
        elif action == "download":
            emit(path=download_release(spec["release"], spec["directory"],
                                       progress=lambda value: emit(progress=value)))
        else:
            raise ReleaseError("Unsupported firmware operation.")
    except Exception as exc:
        # Do not echo subprocess output, credential contents, or authenticated URLs.
        message = str(exc) if isinstance(exc, ReleaseError) else "Couldn't complete the GitHub firmware request."
        emit(error=message)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
