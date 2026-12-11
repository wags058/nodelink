import hashlib
import io
import urllib.error
import urllib.request
import pytest
from nodelink.firmware import releases
from tests.unit.test_firmware import package_file

def metadata(blob=b"firmware", version="1.0.1+0"):
    return {"draft": False, "prerelease": False, "tag_name": "v" + version,
            "assets": [{"id": 123, "name": "lumaseq-" + version + ".nlfw", "state": "uploaded",
                        "size": len(blob), "digest": "sha256:" + hashlib.sha256(blob).hexdigest()}]}

@pytest.mark.parametrize("installed, available", [("1.0.0+0", True), ("1.0.1+0", False), ("2.0.0+0", False), (None, True)])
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
    monkeypatch.setattr(releases, "_json", lambda *args: {"assets": [], "draft": False, "prerelease": False})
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
    content = blob[:-10] if problem == "truncated" else blob + b"overflow" if problem == "oversized" else blob
    monkeypatch.setattr(releases, "request", lambda *args, **kwargs: io.BytesIO(content))
    cache = tmp_path / "cache"
    with pytest.raises(ValueError):
        releases.download_release(release, cache, token="")
    assert not list(cache.glob("*.nlfw"))
    assert not list(cache.glob("*.part"))

def test_redirect_does_not_forward_authentication_to_asset_host():
    handler = releases.GithubRedirect()
    original = urllib.request.Request("https://api.github.com/repos/a/b/releases/assets/1",
                                     headers={"Authorization": "Bearer secret"})
    redirected = handler.redirect_request(original, None, 302, "", {},
                                         "https://release-assets.githubusercontent.com/asset")
    assert not redirected.has_header("Authorization")
    with pytest.raises(ValueError):
        handler.redirect_request(original, None, 302, "", {}, "https://untrusted.example/asset")

@pytest.mark.parametrize("repository", ["../repo", "https://github.com/a/b", "a/b.git", "a/b/c"])
def test_repository_settings_reject_invalid_sources(repository):
    with pytest.raises(ValueError):
        releases.validate_repository(repository)
