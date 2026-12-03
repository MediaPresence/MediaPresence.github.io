"""アプリ本体の自動更新（GitHub Releases / 標準ライブラリのみ）。

設計方針:
- **既定では一切外部通信しない**（``update_repo`` が空なら何もしない）。
- 更新情報は `https://api.github.com/repos/{owner}/{repo}/releases/latest`。
- ZIP と `.sha256` をダウンロードし、SHA-256 を検証してから EXE を取り出す。
- 実行中の EXE は Windows で上書きできないため、**別プロセスの PowerShell ヘルパー**が
  アプリ終了後に置換して再起動する。
- 新しい依存は追加しない（`urllib.request` / `zipfile` / `hashlib` / `hmac`）。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger(__name__)

API_TEMPLATE = "https://api.github.com/repos/{repo}/releases/latest"
USER_AGENT = "MediaPresence-Updater"
MAX_METADATA_BYTES = 1_048_576          # 1 MB
MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024  # 200 MB
MAX_UNCOMPRESSED_BYTES = 300 * 1024 * 1024
EXE_NAME = "MediaPresence.exe"

Opener = Callable[..., Any]


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag: str
    zip_url: str
    sha256_url: str = ""
    notes: str = ""


def normalize_repo(value: str) -> str:
    """``owner/repo`` または GitHub URL を ``owner/repo`` に正規化。不正なら空。"""
    text = (value or "").strip().strip("/")
    if not text:
        return ""
    # URL 形式
    m = re.search(r"github\.com/([^/]+)/([^/#?]+)", text, re.IGNORECASE)
    if m:
        text = f"{m.group(1)}/{m.group(2)}"
    text = re.sub(r"\.git$", "", text, flags=re.IGNORECASE)
    parts = [p for p in text.split("/") if p]
    if len(parts) != 2:
        return ""
    owner, repo = parts
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]+", repo):
        return ""
    return f"{owner}/{repo}"


def parse_version(text: str) -> str:
    """``v1.2.0`` / ``1.2`` などを ``1.2.0`` に。比較用の素の文字列。"""
    s = (text or "").strip()
    if s.startswith(("v", "V")):
        s = s[1:]
    m = re.match(r"^(\d+(?:\.\d+){0,3})", s)
    if not m:
        return ""
    nums = [int(x) for x in m.group(1).split(".")]
    while len(nums) < 3:
        nums.append(0)
    return ".".join(str(n) for n in nums[:3])


def is_newer(latest: str, current: str) -> bool:
    """``latest`` が ``current`` より新しければ True（タグの接頭辞を許容）。"""
    a = parse_version(latest)
    b = parse_version(current)
    if not a or not b:
        return False
    try:
        av = tuple(int(x) for x in a.split("."))
        bv = tuple(int(x) for x in b.split("."))
    except ValueError:
        return False
    return av > bv


def fetch_latest(
    repo: str,
    *,
    opener: Opener | None = None,
    timeout: float = 10.0,
    user_agent: str = USER_AGENT,
) -> UpdateInfo | None:
    """最新リリースの情報だけを取得。失敗・不正なレスポンスは None。"""
    repo = normalize_repo(repo)
    if not repo:
        return None
    op = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(
            API_TEMPLATE.format(repo=repo),
            headers={"User-Agent": user_agent, "Accept": "application/vnd.github+json"},
            method="GET",
        )
        with op(req, timeout=timeout) as resp:  # type: ignore[operator]
            raw = resp.read(MAX_METADATA_BYTES)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
            return None
        tag = str(data.get("tag_name") or "")
        version = parse_version(tag)
        if not version:
            return None
        assets = [a for a in (data.get("assets") or []) if isinstance(a, dict)]
        zip_asset = next(
            (a for a in assets if str(a.get("name", "")).lower().endswith("-win64.zip")), None
        )
        if zip_asset is None or not zip_asset.get("browser_download_url"):
            return None
        sha_asset = next(
            (a for a in assets if str(a.get("name", "")).lower().endswith("-win64.zip.sha256")), None
        )
        notes = str(data.get("body") or "")[:500]
        return UpdateInfo(
            version=version,
            tag=tag,
            zip_url=str(zip_asset["browser_download_url"]),
            sha256_url=str(sha_asset.get("browser_download_url") or "") if sha_asset else "",
            notes=notes,
        )
    except Exception as exc:  # noqa: BLE001
        log.debug("update check failed: %s", exc)
        return None


def download_file(
    url: str,
    dest_dir: str,
    *,
    opener: Opener | None = None,
    timeout: float = 30.0,
    prefix: str = "mp_update_",
) -> str | None:
    """HTTPS でファイルをダウンロードし一時ファイルへ。失敗時は None。"""
    if not url.startswith("https://"):
        return None
    op = opener or urllib.request.urlopen
    fd = -1
    tmp = ""
    try:
        os.makedirs(dest_dir, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=prefix, dir=dest_dir)
        total = 0
        with os.fdopen(fd, "wb") as out:
            fd = -1
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with op(req, timeout=timeout) as resp:  # type: ignore[operator]
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_DOWNLOAD_BYTES:
                        raise ValueError("update file too large")
                    out.write(chunk)
        return tmp
    except Exception as exc:  # noqa: BLE001
        log.debug("update download failed: %s", exc)
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return None


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def expected_sha256(hash_file: str) -> str:
    """``<hash>  <filename>`` 形式（Get-FileHash の出力も可）からハッシュだけ取る。"""
    try:
        with open(hash_file, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                parts = line.strip().split()
                if parts and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                    return parts[0].lower()
    except OSError:
        pass
    return ""


def verify_sha256(path: str, expected: str) -> bool:
    expected = (expected or "").strip().lower()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
        return False
    actual = sha256_file(path)
    return bool(actual) and hmac.compare_digest(actual, expected)


def safe_exe_from_zip(zip_path: str, dest_dir: str) -> str | None:
    """ZIP から ``MediaPresence.exe`` だけを安全に取り出す（Zip Slip 対策）。"""
    try:
        os.makedirs(dest_dir, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            candidate = ""
            for name in names:
                norm = name.replace("\\", "/")
                if norm.rsplit("/", 1)[-1].lower() == EXE_NAME.lower():
                    candidate = name
                    break
            if not candidate:
                return None
            for name in names:
                norm = name.replace("\\", "/")
                parts = norm.split("/")
                if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm) or ".." in parts:
                    return None
                if zf.getinfo(name).file_size > MAX_UNCOMPRESSED_BYTES:
                    return None
            out_path = os.path.join(dest_dir, "MediaPresence-new.exe")
            with zf.open(candidate) as src, open(out_path, "wb") as out:
                shutil.copyfileobj(src, out, 1024 * 1024)
            return out_path
    except Exception as exc:  # noqa: BLE001
        log.debug("update extract failed: %s", exc)
        return None


def _ps_quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def build_applier_script(
    target_exe: str,
    new_exe: str,
    pid: int,
    *,
    relaunch_args: tuple[str, ...] = (),
    cleanup_paths: tuple[str, ...] = (),
) -> str:
    """親プロセス終了後に EXE を置換して再起動する PowerShell スクリプトを生成。"""
    args = ", ".join(_ps_quote(a) for a in relaunch_args)
    cleanup = ", ".join(_ps_quote(p) for p in cleanup_paths)
    lines = [
        "$ErrorActionPreference = 'Continue'",
        f"$targetPid = {int(pid)}",
        f"$source = {_ps_quote(new_exe)}",
        f"$target = {_ps_quote(target_exe)}",
        f"$relaunch = @({args})",
        f"$cleanup = @({cleanup})",
        "try { Wait-Process -Id $targetPid -Timeout 120 -ErrorAction SilentlyContinue } catch { }",
        "$done = $false",
        "for ($i = 0; $i -lt 60; $i++) {",
        "  try { Copy-Item -LiteralPath $source -Destination $target -Force -ErrorAction Stop; $done = $true; break } catch { Start-Sleep -Milliseconds 250 }",
        "}",
        "if (-not $done) { exit 1 }",
        "Remove-Item -LiteralPath $source -Force -ErrorAction SilentlyContinue",
        "Start-Sleep -Milliseconds 500",
        "foreach ($p in $cleanup) { Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue }",
        "if ($relaunch.Count -gt 0) { Start-Process -FilePath $target -ArgumentList $relaunch } else { Start-Process -FilePath $target }",
        "Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue",
    ]
    return "\n".join(lines) + "\n"


def spawn_applier(
    target_exe: str,
    new_exe: str,
    pid: int,
    *,
    relaunch_args: tuple[str, ...] = (),
    cleanup_paths: tuple[str, ...] = (),
) -> bool:
    """親プロセス終了後に EXE を置換して再起動するヘルパーを起動。"""
    if os.name != "nt":
        return False
    try:
        fd, script = tempfile.mkstemp(prefix="mp_apply_", suffix=".ps1")
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:  # PowerShell 5.1 の日本語パス対策
            f.write(build_applier_script(
                target_exe, new_exe, pid, relaunch_args=relaunch_args, cleanup_paths=cleanup_paths
            ))
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script],
            creationflags=flags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug("update applier failed: %s", exc)
        return False
