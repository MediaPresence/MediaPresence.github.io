"""自動更新ロジックのテスト（ネットワーク不使用・偽 opener）。"""
import hashlib
import json
import zipfile

from media_presence import updater


class FakeResponse:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = len(self._data) - self._pos
        chunk = self._data[self._pos:self._pos + n]
        self._pos += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _payload(tag="v1.2.0", *, draft=False, prerelease=False, with_sha=True):
    assets = [{"name": "MediaPresence-v1.2.0-win64.zip",
               "browser_download_url": "https://example.invalid/MediaPresence-v1.2.0-win64.zip"}]
    if with_sha:
        assets.append({"name": "MediaPresence-v1.2.0-win64.zip.sha256",
                       "browser_download_url": "https://example.invalid/MediaPresence-v1.2.0-win64.zip.sha256"})
    return {"tag_name": tag, "draft": draft, "prerelease": prerelease,
            "assets": assets, "body": "release notes"}


def test_normalize_repo():
    assert updater.normalize_repo("owner/MediaPresence") == "owner/MediaPresence"
    assert updater.normalize_repo("https://github.com/owner/MediaPresence/") == "owner/MediaPresence"
    assert updater.normalize_repo("git@github.com:owner/MediaPresence.git") == ""
    assert updater.normalize_repo("") == ""
    assert updater.normalize_repo("a/b/c") == ""


def test_version_compare():
    assert updater.parse_version("v1.2.0") == "1.2.0"
    assert updater.parse_version("1.3") == "1.3.0"
    assert updater.is_newer("v1.2.0", "1.1.9") is True
    assert updater.is_newer("v1.1.0", "1.2.0") is False
    assert updater.is_newer("bad", "1.2.0") is False


def test_fetch_latest():
    info = updater.fetch_latest("owner/MediaPresence", opener=fake_opener(_payload()))
    assert info is not None
    assert info.version == "1.2.0"
    assert info.zip_url.endswith("-win64.zip")
    assert info.sha256_url.endswith(".sha256")
    assert updater.fetch_latest("owner/MediaPresence", opener=fake_opener(_payload(draft=True))) is None
    assert updater.fetch_latest("owner/MediaPresence", opener=fake_opener(_payload(prerelease=True))) is None


def fake_opener(payload: dict):
    data = json.dumps(payload).encode("utf-8")
    return lambda req, timeout=None: FakeResponse(data)


def test_verify_sha256(tmp_path):
    target = tmp_path / "app.zip"
    target.write_bytes(b"hello update")
    digest = hashlib.sha256(b"hello update").hexdigest()
    assert updater.verify_sha256(str(target), digest) is True
    assert updater.verify_sha256(str(target), "0" * 64) is False
    assert updater.verify_sha256(str(target), "invalid") is False
    hash_file = tmp_path / "app.zip.sha256"
    hash_file.write_text(f"{digest}  app.zip\n", encoding="utf-8")
    assert updater.expected_sha256(str(hash_file)) == digest


def test_safe_exe_from_zip(tmp_path):
    zip_path = tmp_path / "update.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("package/MediaPresence.exe", b"MZ-new-exe")
        zf.writestr("package/README.md", b"docs")
    out = updater.safe_exe_from_zip(str(zip_path), str(tmp_path / "cache"))
    assert out is not None
    with open(out, "rb") as f:
        assert f.read() == b"MZ-new-exe"


def test_applier_script_contains_restart(tmp_path):
    script = updater.build_applier_script(
        r"C:\Apps\MediaPresence.exe", r"C:\Data\new.exe", 1234,
        relaunch_args=("--minimized",), cleanup_paths=(r"C:\Data\update.zip",)
    )
    assert "Wait-Process" in script
    assert "Copy-Item" in script
    assert "'--minimized'" in script
    assert "Start-Process" in script
    assert r"C:\Data\update.zip" in script
    # 日本語/クォートを含むパスもエスケープされる
    quoted = updater._ps_quote("C:\\O'Brien\\アプリ.exe")
    assert quoted.startswith("'") and "''" in quoted


def test_safe_exe_rejects_zip_slip(tmp_path):
    zip_path = tmp_path / "evil.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("MediaPresence.exe", b"MZ")
        zf.writestr("../../evil.txt", b"bad")
    assert updater.safe_exe_from_zip(str(zip_path), str(tmp_path / "cache")) is None
