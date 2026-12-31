#!/usr/bin/env python3
"""Version check and one-click self-update from GitHub Releases."""

import json
import os
import platform
import plistlib
import re
import shlex
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

from printer_driver import load_config

CURRENT_VERSION = "1.0.9"
BUILD_COMMIT = "source"
UPDATE_CHANNEL = "stable"
DEFAULT_REPO = "earsokchan/Develop-printer"
API_URL = "https://api.github.com/repos/{repo}/releases/latest"


def _version_tuple(v: str):
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(n) for n in nums[:3]) or (0, 0, 0)


def _release_build_commit(notes: str) -> str:
    match = re.search(r"(?im)^Build commit:\s*([0-9a-f]{7,40})\s*$", str(notes or ""))
    return match.group(1).lower() if match else ""


def _is_valid_repo(repo: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(repo or "").strip()))


def get_update_repo() -> str:
    cfg = load_config()
    raw = str(cfg.get("update_repo") or os.environ.get("POS80C_UPDATE_REPO") or DEFAULT_REPO).strip().strip("/")
    return raw if _is_valid_repo(raw) else DEFAULT_REPO


def set_update_repo(repo: str) -> dict:
    cleaned = str(repo or "").strip().strip("/") or DEFAULT_REPO
    if not _is_valid_repo(cleaned):
        raise ValueError(f"Invalid repository '{cleaned}'. Use 'owner/repo' format (e.g. {DEFAULT_REPO}).")
    cfg = load_config()
    cfg["update_repo"] = cleaned
    from printer_driver import save_config
    save_config(cfg)
    return {"ok": True, "repo": cfg["update_repo"]}


def _ssl_context() -> ssl.SSLContext:
    """Build an SSL context that works in frozen macOS apps (PyInstaller)."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    # Common cert locations on macOS / brew python
    for cafile in (
        "/etc/ssl/cert.pem",
        "/private/etc/ssl/cert.pem",
        "/opt/homebrew/etc/openssl@3/cert.pem",
        "/usr/local/etc/openssl@3/cert.pem",
    ):
        if os.path.exists(cafile):
            try:
                return ssl.create_default_context(cafile=cafile)
            except Exception:
                pass
    return ssl.create_default_context()


def _urlopen(req, timeout):
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())
    except Exception as e:
        # Frozen macOS builds may miss CA bundle; retry once with an unverified context
        # only for certificate-verification failures so update checks still work.
        msg = str(e)
        if "CERTIFICATE_VERIFY_FAILED" in msg or "certificate verify failed" in msg.lower():
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return urllib.request.urlopen(req, timeout=timeout, context=ctx)
        raise


def _get_json(url: str, timeout=10) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "POS80C-Updater", "Accept": "application/vnd.github+json"})
    with _urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _url_exists(url: str, timeout=6) -> bool:
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "POS80C-Updater"})
        with _urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 400
    except Exception:
        return False


def _current_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64"
    return "x86_64"


def _select_dmg_asset(assets: list) -> str:
    """Pick the DMG matching this Mac's CPU architecture (arm64 vs x86_64)."""
    arch = _current_arch()
    arm_tokens = ("arm64", "aarch64", "apple-silicon", "applesilicon")
    x64_tokens = ("x86_64", "x64", "intel", "amd64")
    universal_tokens = ("universal",)

    preferred = []
    neutral = []
    for asset in assets or []:
        raw_name = str(asset.get("name") or "")
        name = raw_name.lower()
        url = str(asset.get("browser_download_url") or "")
        if not name.endswith(".dmg") or not url:
            continue
        is_arm = any(t in name for t in arm_tokens)
        is_x64 = any(t in name for t in x64_tokens)
        is_uni = any(t in name for t in universal_tokens)

        if is_uni or (arch == "arm64" and is_arm) or (arch == "x86_64" and is_x64):
            preferred.append(url)
        elif not is_arm and not is_x64:
            neutral.append(url)
        # Skip assets explicitly built only for the opposite CPU architecture.

    if preferred:
        return preferred[0]
    if neutral:
        return neutral[0]
    return ""


def _verify_app_arch(app_path: str) -> None:
    """Ensure the downloaded app binary supports this Mac's architecture."""
    binary = os.path.join(app_path, "Contents", "MacOS", "POS 80C")
    if not os.path.exists(binary):
        raise RuntimeError("POS 80C executable not found inside the downloaded app bundle.")
    try:
        out = subprocess.check_output(["lipo", "-archs", binary], text=True, timeout=15).strip()
        archs = out.split()
    except Exception:
        return
    if not archs:
        return
    machine = _current_arch()
    if machine not in archs:
        raise RuntimeError(
            f"Downloaded update is built for {', '.join(archs)}, which is not supported on this {machine} Mac."
        )


def check_update(repo: str = None) -> dict:
    repo = (repo or get_update_repo()).strip().strip("/")
    try:
        data = _get_json(API_URL.format(repo=repo))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            msg = (
                f"No published GitHub Release found in {repo}. "
                "Publish a Release (e.g. v1.0.7) with POS 80C.dmg attached, then check again."
            )
        else:
            msg = f"Could not check updates: HTTP Error {e.code}: {e.reason}"
        return {
            "ok": True,
            "update_available": False,
            "current_version": CURRENT_VERSION,
            "error": msg,
            "repo": repo,
        }
    except Exception as e:
        return {
            "ok": True,
            "update_available": False,
            "current_version": CURRENT_VERSION,
            "error": f"Could not check updates: {e}",
            "repo": repo,
        }

    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    latest = tag.lstrip("vV") or "0.0.0"
    notes = str(data.get("body") or "").strip()
    page_url = str(data.get("html_url") or f"https://github.com/{repo}/releases/latest")
    download_url = _select_dmg_asset(data.get("assets") or [])

    # Fallback: if no compatible DMG was attached to the GitHub Release, use POS 80C.dmg committed at the release tag
    if not download_url and tag:
        fallback_url = f"https://raw.githubusercontent.com/{repo}/{urllib.parse.quote(tag, safe='')}/POS%2080C.dmg"
        if _url_exists(fallback_url):
            download_url = fallback_url

    latest_build_commit = _release_build_commit(notes)
    current_build_commit = str(BUILD_COMMIT or "source").strip().lower()
    version_available = _version_tuple(latest) > _version_tuple(CURRENT_VERSION)
    build_available = bool(
        latest_build_commit
        and latest_build_commit != current_build_commit
        and current_build_commit != "source"
    )
    # Source builds and older apps have no embedded commit. Treat a release
    # commit marker as newer so a source build can update to the latest build.
    if current_build_commit == "source" and latest_build_commit:
        build_available = True
    available = version_available or build_available
    return {
        "ok": True,
        "update_available": available,
        "current_version": CURRENT_VERSION,
        "current_build_commit": current_build_commit,
        "latest_build_commit": latest_build_commit,
        "update_channel": UPDATE_CHANNEL,
        "latest_version": latest,
        "release_name": str(data.get("name") or latest),
        "notes": notes,
        "download_url": download_url,
        "page_url": page_url,
        "repo": repo,
    }


def _download(url: str, dest: str):
    req = urllib.request.Request(url, headers={"User-Agent": "POS80C-Updater"})
    with _urlopen(req, timeout=180) as resp, open(dest, "wb") as f:
        shutil.copyfileobj(resp, f)


def _mount_dmg(path: str) -> str:
    out = subprocess.check_output(
        ["hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen", "-plist", path],
        text=True,
        timeout=60,
    )
    plist = plistlib.loads(out.encode("utf-8"))
    for entity in plist.get("system-entities", []):
        mp = entity.get("mount-point")
        if mp:
            return mp
    raise RuntimeError("Could not mount downloaded DMG.")


def _resolve_target_app() -> str:
    """Return the .app bundle to replace on update (defaults to /Applications/POS 80C.app)."""
    default_app = "/Applications/POS 80C.app"
    if not getattr(sys, "frozen", False):
        return default_app
    exe = os.path.realpath(sys.executable)
    marker = ".app/Contents/MacOS/"
    if marker in exe:
        running_app = exe.split(marker, 1)[0] + ".app"
        parent = os.path.dirname(running_app)
        if not running_app.startswith("/Volumes/") and os.access(parent, os.W_OK):
            return running_app
    return default_app


def apply_update(download_url: str) -> dict:
    if not download_url or not download_url.startswith("http"):
        raise RuntimeError("No DMG download URL available for this release.")

    tmpdir = tempfile.mkdtemp(prefix="pos80c_update_")
    dmg_path = os.path.join(tmpdir, "POS 80C.dmg")
    target_app = _resolve_target_app()
    new_app = os.path.join(os.path.dirname(target_app), ".POS 80C.new.app")
    old_pid = os.getpid()
    try:
        _download(download_url, dmg_path)
        mount = _mount_dmg(dmg_path)
        try:
            src_app = os.path.join(mount, "POS 80C.app")
            if not os.path.isdir(src_app):
                raise RuntimeError("POS 80C.app not found inside the downloaded DMG.")
            _verify_app_arch(src_app)
            if os.path.exists(new_app):
                shutil.rmtree(new_app)
            shutil.copytree(src_app, new_app, symlinks=True)
        finally:
            subprocess.run(["hdiutil", "detach", mount], capture_output=True, timeout=30)

        helper = os.path.join(tmpdir, "finish_update.sh")
        q_app = shlex.quote(target_app)
        q_new = shlex.quote(new_app)
        q_tmp = shlex.quote(tmpdir)
        with open(helper, "w", encoding="utf-8") as f:
            f.write(f"""#!/bin/sh
OLD_PID={old_pid}
APP={q_app}
NEW={q_new}
WORK_DIR={q_tmp}
LOG="/tmp/pos80c_update.log"
echo "[$(date)] Updating POS 80C (old pid=$OLD_PID) -> $APP" > "$LOG"

# Close the old running version gracefully first
osascript -e 'tell application id "com.tsdsolution.pos80c" to quit' >> "$LOG" 2>&1 || true
if [ -n "$OLD_PID" ]; then
  kill -TERM "$OLD_PID" 2>/dev/null || true
  i=0
  while kill -0 "$OLD_PID" 2>/dev/null && [ "$i" -lt 20 ]; do
    sleep 0.4
    i=$((i + 1))
  done
  if kill -0 "$OLD_PID" 2>/dev/null; then
    echo "[$(date)] Force closing old PID $OLD_PID" >> "$LOG"
    kill -9 "$OLD_PID" 2>/dev/null || true
    sleep 0.5
  fi
fi

# Ensure no old instance of this app binary remains running
pkill -f "$APP/Contents/MacOS/POS 80C" 2>/dev/null || true
sleep 0.5

# Safely swap old bundle with the new bundle (with rollback on error)
if [ -d "$NEW" ]; then
  BACKUP="${{APP}}.bak"
  rm -rf "$BACKUP"
  if [ -d "$APP" ]; then
    mv "$APP" "$BACKUP"
  fi
  if mv "$NEW" "$APP"; then
    rm -rf "$BACKUP"
  else
    [ -d "$BACKUP" ] && mv "$BACKUP" "$APP"
    echo "[$(date)] ERROR: failed to move $NEW to $APP" >> "$LOG"
    rm -rf "$WORK_DIR"
    exit 1
  fi
else
  echo "[$(date)] ERROR: staged app $NEW not found" >> "$LOG"
  rm -rf "$WORK_DIR"
  exit 1
fi

xattr -cr "$APP" 2>/dev/null || true
codesign --force --deep --sign - "$APP" >> "$LOG" 2>&1 || true

# Launch the newly installed version
sleep 0.5
open "$APP" >> "$LOG" 2>&1 || open -n "$APP" >> "$LOG" 2>&1 || true
echo "[$(date)] Launched updated $APP" >> "$LOG"
rm -rf "$WORK_DIR"
""")
        os.chmod(helper, 0o755)
        subprocess.Popen(
            ["/bin/sh", helper],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        return {"ok": True, "message": "Update downloaded. Closing old version and opening new version..."}
    except Exception:
        if os.path.exists(new_app):
            shutil.rmtree(new_app, ignore_errors=True)
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
