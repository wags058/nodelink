import hashlib
import io
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from nodelink.firmware import releases
from tests.unit.test_firmware import package_file


def metadata(blob=b"firmware", version="1.0.1+0"):
    return {
        "draft": False,
        "prerelease": False,
        "tag_name": "v" + version,
        "assets": [
            {
                "id": 123,
                "name": "lumaseq-" + version + ".nlfw",
                "state": "uploaded",
                "size": len(blob),
                "digest": "sha256:" + hashlib.sha256(blob).hexdigest(),
            }
        ],
    }


@pytest.mark.parametrize(
    "installed, available",
    [("1.0.0+0", True), ("1.0.1+0", False), ("2.0.0+0", False), (None, True)],
)
def test_update_discovery_compares_firmware_versions(monkeypatch, installed, available):
    monkeypatch.setattr(releases, "_json", lambda *args: metadata())
    result = releases.check_release("wags058/lumaseq", installed, token="")
    assert result["available"] is available
    assert result["version"] == "1.0.1+0"


def test_empty_private_repository_is_distinct_from_missing_access(monkeypatch):
    def no_release(url, token):
        if url.endswith("/latest"):
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return {"private": True}

    monkeypatch.setattr(releases, "_json", no_release)
    result = releases.check_release("wags058/lumaseq", "1.0.0+0", token="test")
    assert result["message"] == "No firmware releases published yet."

    def denied(url, token):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    monkeypatch.setattr(releases, "_json", denied)
    with pytest.raises(releases.ReleaseError, match="Sign in"):
        releases.check_release("wags058/lumaseq", token="")


def test_release_without_compatible_package_never_offers_an_update(monkeypatch):
    monkeypatch.setattr(
        releases, "_json", lambda *args: {"assets": [], "draft": False, "prerelease": False}
    )
    result = releases.check_release("wags058/lumaseq", "1.0.0+0", token="")
    assert not result["available"]
    assert "compatible" in result["message"]


def test_download_is_verified_and_cached_by_asset_identity(monkeypatch, tmp_path):
    path = package_file(tmp_path)
    blob = path.read_bytes()
    monkeypatch.setattr(releases, "_json", lambda *args: metadata(blob))
    release = releases.check_release("wags058/lumaseq", "1.0.0+0", token="")
    calls = []

    def response(url, token, binary=False):
        calls.append((url, token, binary))
        return io.BytesIO(blob)

    monkeypatch.setattr(releases, "request", response)
    downloaded = releases.download_release(release, tmp_path / "cache", token="not-logged")
    assert releases.load_package(downloaded).info.version == "1.0.1+0"
    assert releases.download_release(release, tmp_path / "cache", token="") == downloaded
    assert len(calls) == 1
    assert calls[0][0] == "https://api.github.com/repos/wags058/lumaseq/releases/assets/123"


@pytest.mark.parametrize("problem", ["truncated", "checksum", "oversized", "wrong_version"])
def test_failed_downloads_never_become_installable(monkeypatch, tmp_path, problem):
    blob = package_file(tmp_path).read_bytes()
    monkeypatch.setattr(releases, "_json", lambda *args: metadata(blob))
    release = releases.check_release("wags058/lumaseq", "1.0.0+0", token="")
    if problem == "checksum":
        release["asset"]["digest"] = "sha256:" + "0" * 64
    if problem == "wrong_version":
        release["version"] = "2.0.0+0"
        release["asset"]["name"] = "lumaseq-2.0.0+0.nlfw"
    content = (
        blob[:-10]
        if problem == "truncated"
        else blob + b"overflow"
        if problem == "oversized"
        else blob
    )
    monkeypatch.setattr(releases, "request", lambda *args, **kwargs: io.BytesIO(content))
    cache = tmp_path / "cache"
    with pytest.raises(ValueError):
        releases.download_release(release, cache, token="")
    assert not list(cache.glob("*.nlfw"))
    assert not list(cache.glob("*.part"))


def test_redirect_does_not_forward_authentication_to_asset_host():
    handler = releases.GithubRedirect()
    original = urllib.request.Request(
        "https://api.github.com/repos/a/b/releases/assets/1",
        headers={"Authorization": "Bearer secret"},
    )
    redirected = handler.redirect_request(
        original, None, 302, "", {}, "https://release-assets.githubusercontent.com/asset"
    )
    assert not redirected.has_header("Authorization")
    with pytest.raises(ValueError):
        handler.redirect_request(original, None, 302, "", {}, "https://untrusted.example/asset")


@pytest.mark.parametrize("repository", ["../repo", "https://github.com/a/b", "a/b.git", "a/b/c"])
def test_repository_settings_reject_invalid_sources(repository):
    with pytest.raises(ValueError):
        releases.validate_repository(repository)


def test_version_catalog_paginates_filters_deduplicates_and_sorts(monkeypatch):
    def release(version, identity, **fields):
        value = metadata(version=version)
        value["assets"][0]["id"] = identity
        value.update(fields)
        return value

    first = [
        release("1.0.1+0", 1),
        release("1.0.10+0", 10),
        release("1.0.2+0", 2),
        release("1.0.2+0", 20),
        release("2.0.0+0", 3, draft=True),
        release("3.0.0+0", 4, prerelease=True),
    ]
    first.extend([{"assets": []}] * (100 - len(first)))
    calls = []

    def response(url, token):
        calls.append(url)
        return first if url.endswith("&page=1") else [release("1.0.0+0", 5)]

    monkeypatch.setattr(releases, "_json", response)
    result = releases.list_releases("wags058/lumaseq", "1.0.2+0", token="")
    assert len(calls) == 2
    assert [item["version"] for item in result["releases"]] == [
        "1.0.10+0",
        "1.0.2+0",
        "1.0.1+0",
        "1.0.0+0",
    ]
    assert result["releases"][1]["asset"]["id"] == 2
    assert not result["releases"][1]["available"]
    assert result["releases"][2]["available"]


def test_version_catalog_handles_empty_and_private_access_errors(monkeypatch):
    monkeypatch.setattr(releases, "_json", lambda *args: [])
    assert releases.list_releases("wags058/lumaseq", token="")["releases"] == []

    def denied(url, token):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    monkeypatch.setattr(releases, "_json", denied)
    with pytest.raises(ValueError, match="Sign in"):
        releases.list_releases("wags058/lumaseq", token="")


def test_simultaneous_downloads_of_the_same_asset_use_independent_files(monkeypatch, tmp_path):
    blob = package_file(tmp_path).read_bytes()
    monkeypatch.setattr(releases, "_json", lambda *args: metadata(blob))
    release = releases.check_release("wags058/lumaseq", "1.0.0+0", token="")
    both_open = Barrier(2)
    both_validated = Barrier(2)
    replace = Path.replace
    published = []

    def publish(path, target):
        published.append(path)
        both_validated.wait(timeout=5)
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", publish)

    class Response(io.BytesIO):
        def __init__(self):
            super().__init__(blob)
            self.first_read = True

        def read(self, size=-1):
            if self.first_read:
                self.first_read = False
                both_open.wait(timeout=5)
            return super().read(size)

    monkeypatch.setattr(releases, "request", lambda *args, **kwargs: Response())
    cache = tmp_path / "cache"
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [
            workers.submit(releases.download_release, release, cache, token="") for _ in range(2)
        ]
        paths = [future.result(timeout=10) for future in futures]

    assert len(published) == len(set(published)) == 2
    assert paths[0] == paths[1]
    assert releases.load_package(paths[0]).info.version == "1.0.1+0"
    assert len(list(cache.glob("*.nlfw"))) == 1
    assert not list(cache.glob("*.part"))


@pytest.mark.parametrize("valid_cache", [False, True])
def test_busy_cache_entry_is_reused_only_after_validation(monkeypatch, tmp_path, valid_cache):
    blob = package_file(tmp_path).read_bytes()
    monkeypatch.setattr(releases, "_json", lambda *args: metadata(blob))
    release = releases.check_release("wags058/lumaseq", "1.0.0+0", token="")
    monkeypatch.setattr(releases, "request", lambda *args, **kwargs: io.BytesIO(blob))

    def competing_publish(path, target):
        target.write_bytes(blob if valid_cache else b"invalid")
        raise PermissionError("Another request is publishing the same asset")

    monkeypatch.setattr(Path, "replace", competing_publish)
    cache = tmp_path / "cache"
    if valid_cache:
        result = releases.download_release(release, cache, token="")
        assert releases.load_package(result).info.version == "1.0.1+0"
    else:
        with pytest.raises(releases.ReleaseError, match="incomplete"):
            releases.download_release(release, cache, token="")
    assert not list(cache.glob("*.part"))
