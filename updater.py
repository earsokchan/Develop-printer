#!/usr/bin/env python3
"""Version check and one-click self-update from GitHub Releases."""

import json
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
import urllib.request

from printer_driver import load_config

CURRENT_VERSION = "1.0.3"
DEFAULT_REPO = "earsokchan/Develop-printer"
API_URL = "https://api.github.com/repos/{repo}/releases/latest"


def _version_tuple(v: str):
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(n) for n in nums[:3]) or (0, 0, 0)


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


def _get_json(url: str, timeout=10) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "POS80C-Updater", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_update(repo: str = None) -> dict:
    repo = (repo or get_update_repo()).strip().strip("/")
    try:
        data = _get_json(API_URL.format(repo=repo))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            msg = (
                f"No published GitHub Release found in {repo}. "
                "Publish a Release (e.g. v1.0.3) with POS 80C.dmg attached, then check again."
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
    download_url = ""
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        if name.endswith(".dmg"):
            download_url = str(asset.get("browser_download_url") or "")
            break

    available = _version_tuple(latest) > _version_tuple(CURRENT_VERSION)
    return {
        "ok": True,
        "update_available": available,
        "current_version": CURRENT_VERSION,
        "latest_version": latest,
        "release_name": str(data.get("name") or latest),
        "notes": notes,
        "download_url": download_url,
        "page_url": page_url,
        "repo": repo,
    }


def _download(url: str, dest: str):
    req = urllib.request.Request(url, headers={"User-Agent": "POS80C-Updater"})
    with urllib.request.urlopen(req, timeout=180) as resp, open(dest, "wb") as f:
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


def apply_update(download_url: str) -> dict:
    if not download_url or not download_url.startswith("http"):
        raise RuntimeError("No DMG download URL available for this release.")

    tmpdir = tempfile.mkdtemp(prefix="pos80c_update_")
    dmg_path = os.path.join(tmpdir, "POS 80C.dmg")
    try:
        _download(download_url, dmg_path)
        mount = _mount_dmg(dmg_path)
        try:
            src_app = os.path.join(mount, "POS 80C.app")
            if not os.path.isdir(src_app):
                raise RuntimeError("POS 80C.app not found inside the downloaded DMG.")
            new_app = "/Applications/POS 80C.new.app"
            if os.path.exists(new_app):
                shutil.rmtree(new_app)
            shutil.copytree(src_app, new_app, symlinks=True)
        finally:
            subprocess.run(["hdiutil", "detach", mount], capture_output=True, timeout=30)

        helper = os.path.join(tmpdir, "finish_update.sh")
        with open(helper, "w", encoding="utf-8") as f:
            f.write(f"""#!/bin/sh
sleep 2
APP="/Applications/POS 80C.app"
NEW="{new_app}"
rm -rf "$APP"
mv "$NEW" "$APP"
xattr -cr "$APP" 2>/dev/null || true
codesign --force --deep --sign - "$APP" 2>/dev/null || true
open -n "$APP"
""")
        os.chmod(helper, 0o755)
        subprocess.Popen(["/bin/sh", helper], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "message": "Update downloaded. Installing and restarting POS 80C..."}
    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
