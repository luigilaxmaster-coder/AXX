"""Synchronize desktop versions and publish only verified Windows installers.

Uses Python 3.11+ and the authenticated GitHub CLI. No credentials are read or
stored by this script. All subprocess arguments are passed without a shell.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from backend_bundle import verify as verify_backend_bundle
from companion_contract import validate_receipt as validate_companion_receipt
from python_build_lock import packages as locked_packages, lock_text, check_input_pins

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.workspaces.coordination import OperationLock
REPO = "luigilaxmaster-coder/AXX"
BASE = f"https://github.com/{REPO}/releases"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def version(value: str) -> str:
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", value):
        raise ValueError("Use a desktop version in X.Y.Z format")
    return value


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*args: str, root: Path = ROOT) -> str:
    result = subprocess.run(args, cwd=root, text=True, encoding="utf-8", capture_output=True)
    if result.returncode:
        raise RuntimeError(f"{args[0]} {args[1]} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def replace_once(pattern: str, replacement, text: str) -> str:
    updated, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"Expected version/documentation field missing: {pattern}")
    return updated


def render_readme(root: Path, current: str) -> str:
    published = version(read_json(root / "release.json")["version"])
    text = (root / "README.md").read_text(encoding="utf-8")
    status = (f"Source and published Windows installer are both **v{current}**."
              if current == published else
              f"Source is **v{current}**; the published Windows installer is **v{published}**. "
              "Delivery of the newer source is pending publication.")
    block = f"""## Download Axx for Windows

<!-- release:download:start -->
**[Download Windows x64 test installer · v{published}]({BASE}/download/v{published}/Axx_{published}_x64-setup.exe)** · [Release files]({BASE}/tag/v{published}) · [SHA-256]({BASE}/download/v{published}/SHA256SUMS.txt)

Run the installer and open Axx. Python and Node are not required. Choose an AI connection in Settings, or try **Automatic free · No keys** when a suitable free route is available. Personal API keys are optional. Credentials and conversation history are not included in the installer. Windows may need Internet to install WebView2. The installer is unsigned.

Backend dependencies are installed with the app and do not require extraction on every launch. Windows may still scan them during startup. The native host allows up to 90 seconds for backend readiness and reports a startup error if that limit is exceeded.

{status} Android APKs remain local test artifacts until separately published. See [mobile setup and validation](docs/mobile/README.md) and the [version and release procedure](docs/RELEASING.md).
<!-- release:download:end -->

"""
    text = replace_once(r"(?s)## Download Axx for Windows\n.*?(?=---)", lambda _: block, text)
    text = replace_once(r'Source%20Version-v[^" ]+-informational', f"Source%20Version-v{current}-informational", text)
    text = replace_once(r'alt="Source version [^"]+"', f'alt="Source version {current}"', text)
    text = replace_once(r'<a href="docs/releases/[0-9.]+\.md">(?:Notas de la versión|Release notes)</a>',
                        f'<a href="docs/releases/{current}.md">Release notes</a>', text)
    notes = sorted((p for p in (root / 'docs/releases').glob('*.md')
                    if re.fullmatch(r'\d+\.\d+\.\d+', p.stem)
                    and tuple(map(int, p.stem.split('.'))) <= tuple(map(int, current.split('.')))),
                   key=lambda p: tuple(map(int, p.stem.split('.'))), reverse=True)
    history = ['<!-- release:history:start -->', '| Version | Delivery status | Changes and validation |', '| --- | --- | --- |']
    for note in notes[:8]:
        state = 'Published · Windows x64' if note.stem == published else 'Source candidate' if note.stem == current else 'Archived notes'
        history.append(f'| **{note.stem}** | {state} | [Release details](docs/releases/{note.name}) |')
    history.append('<!-- release:history:end -->')
    text = replace_once(r'(?s)<!-- release:history:start -->.*?<!-- release:history:end -->', '\n'.join(history), text)
    text = replace_once(r"^> \*\*Axx is under active development\.\*\*.*$",
                        f"> **Axx is under active development.** {status} Validation is recorded per feature; a working UI or build does not by itself certify every hardware-dependent behavior.", text)
    return text


def sync(root: Path, target: str | None = None):
    package = read_json(root / "package.json")
    target = version(target or package["version"])
    published = version(read_json(root / "release.json")["version"])
    if tuple(map(int, target.split("."))) < tuple(map(int, published.split("."))):
        raise ValueError("Desktop version cannot precede the published version")
    for name in ("package.json", "package-lock.json", "src-tauri/tauri.conf.json"):
        path = root / name
        data = read_json(path)
        original = json.dumps(data, sort_keys=True)
        data["version"] = target
        if name == "package-lock.json":
            data["packages"][""]["version"] = target
        if json.dumps(data, sort_keys=True) != original:
            write_json(path, data)
    for name, pattern in (
        ("src-tauri/Cargo.toml", r'(\[package\]\s+name = "axx"\s+version = ")[^"]+(")'),
        ("src-tauri/Cargo.lock", r'(\[\[package\]\]\s+name = "axx"\s+version = ")[^"]+(")'),
    ):
        path = root / name
        text = path.read_text(encoding="utf-8")
        updated = replace_once(pattern, lambda m: m[1] + target + m[2], text)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
    ui = root / "1.AXX/Axx.html"
    text = ui.read_text(encoding="utf-8")
    updated = replace_once(r"^(\s*Axx\.VERSION = ')[^']+(';)$", lambda m: m[1] + target + m[2], text)
    if updated != text:
        ui.write_text(updated, encoding="utf-8")
    (root / "README.md").write_text(render_readme(root, target), encoding="utf-8")
    check(root)


def check(root: Path) -> str:
    current = version(read_json(root / "package.json")["version"])
    published = read_json(root / "release.json")
    if not re.fullmatch(r"[0-9a-f]{64}", published.get("sha256", "")):
        raise ValueError("Published release metadata must include its confirmed SHA-256")
    if tuple(map(int, version(published["version"]).split("."))) > tuple(map(int, current.split("."))):
        raise ValueError("Source version precedes published version")
    lock = read_json(root / "package-lock.json")
    cargo = tomllib.loads((root / "src-tauri/Cargo.toml").read_text(encoding="utf-8"))
    cargo_lock = tomllib.loads((root / "src-tauri/Cargo.lock").read_text(encoding="utf-8"))
    values = [lock["version"], lock["packages"][""]["version"],
              read_json(root / "src-tauri/tauri.conf.json")["version"], cargo["package"]["version"]]
    values += [p["version"] for p in cargo_lock["package"] if p["name"] == "axx"]
    if len(values) != 5 or any(v != current for v in values):
        raise ValueError("Desktop manifests disagree; run scripts/release.py sync --version X.Y.Z")
    ui_version = re.search(r"^\s*Axx\.VERSION = '([^']+)';$", (root / "1.AXX/Axx.html").read_text(encoding="utf-8"), re.MULTILINE)
    if not ui_version or ui_version[1] != current:
        raise ValueError("Axx UI version disagrees; run scripts/release.py sync --version X.Y.Z")
    if render_readme(root, current) != (root / "README.md").read_text(encoding="utf-8"):
        raise ValueError("README release information is stale; run scripts/release.py sync")
    return current


def source_inventory(root: Path) -> set[Path]:
    paths = {root / p for p in ("LICENSE", "axx-backend.spec", "scripts/backend_bundle.py", "scripts/build-windows.ps1", "scripts/setup-freellmapi.ps1", "scripts/configure-native-gateway.py", "scripts/anythingmcp-local.py", "src-tauri/tauri.conf.json",
                                "src-tauri/Cargo.toml", "src-tauri/Cargo.lock", "src-tauri/build.rs", "src-tauri/windows/backend-bundle.nsh", "src-tauri/resources/ai-memory.exe", "requirements-telegram.txt",
                                "requirements-computer-use.txt", "requirements-mobile.txt", "requirements-converter.txt", "requirements-axx-connect.txt",
                                "requirements-build.txt", "scripts/python_build_lock.py",
                                "scripts/install-verified-windows.ps1", "scripts/windows-security-preflight.ps1", "scripts/verify-installed-files.py", "scripts/release.py",
                                "requirements-speech.txt", "backend/telegram/webapp.html", "backend/telegram/webapp.css", "backend/telegram/webapp.js",
                                "mobile/www/js/desktop-avatar.js", "mobile/js/avatar-renderer.js",
                                "requirements-cad.txt", "requirements-coding-agents.txt", "scripts/prepare-monaco.cjs", "package-lock.json")}
    # Must match the 1.AXX inputs hashed by scripts/build-windows.ps1 (Monaco vendor adds .mjs/.ttf/.txt and LICENSE files).
    paths.update(p for p in (root / "1.AXX").rglob("*") if p.is_file() and
                 (p.suffix in (".html", ".js", ".mjs", ".css", ".json", ".png", ".ico", ".svg", ".woff", ".woff2", ".ttf", ".txt")
                  or p.name.upper().endswith("LICENSE")))  # PowerShell -like is case-insensitive
    paths.update(p for p in (root / "src-tauri/resources/license-notices").rglob("*") if p.is_file())
    paths.update(p for p in (root / "workers/dictation-asr/Cargo.toml", root / "workers/dictation-asr/Cargo.lock", root / "workers/dictation-asr/src/main.rs") if p.is_file())
    paths.update(p for p in (root / "docs/phase-8/licenses").rglob("*") if p.is_file())
    for folder in ("backend", "src-tauri/src", "resources", "vendor"):
        paths.update(p for p in (root / folder).rglob("*") if p.is_file() and
                     p.suffix in (".ps1", ".py", ".rs", ".json", ".bin", ".txt", ".zip") and
                     not {"tests", "__pycache__"}.intersection(p.relative_to(root).parts) and
                     not p.name.startswith("test_"))
    nimbus = root / "src-tauri/nimbus"
    paths.update(p for p in (nimbus / "Cargo.toml", nimbus / "build.rs") if p.is_file())
    paths.update(p for p in (nimbus / "src").rglob("*") if p.is_file())
    return {p.resolve() for p in paths}


PYTHON_REQUIREMENTS = ('requirements-build.txt', 'requirements-converter.txt', 'requirements-mobile.txt',
                       'requirements-cad.txt', 'requirements-speech.txt', 'requirements-computer-use.txt',
                       'requirements-telegram.txt', 'requirements-coding-agents.txt', 'requirements-axx-connect.txt')


def validate_python_environment(build: dict, built_root: Path) -> None:
    """Verify private build evidence in its original checkout, not a public clone."""
    evidence = build.get('python_environment')
    if (not isinstance(evidence, dict) or set(evidence) != {'schema', 'result', 'files'}
            or evidence.get('schema') != 1 or evidence.get('result') != 'PASS'
            or not isinstance(evidence.get('files'), dict)
            or set(evidence['files']) != {'lock', 'manifest', 'install_report'}):
        raise ValueError('Missing complete Python environment evidence')
    paths = {}
    for role, entry in evidence['files'].items():
        if not isinstance(entry, dict) or set(entry) != {'path', 'sha256'}:
            raise ValueError('Invalid Python environment evidence entry')
        name = entry['path']
        if (not isinstance(name, str) or not name or '\\' in name or ':' in name
                or Path(name).is_absolute() or '..' in Path(name).parts
                or not re.fullmatch('[0-9a-f]{64}', str(entry['sha256']))):
            raise ValueError('Invalid Python environment evidence path/hash')
        path = (built_root / name).resolve()
        if not path.is_relative_to(built_root.resolve()) or not path.is_file() or digest(path) != entry['sha256']:
            raise ValueError('Python environment evidence missing or changed outside its checkout')
        paths[role] = path
    if (paths['manifest'] != Path(str(paths['lock']) + '.json')
            or len(set(paths.values())) != 3):
        raise ValueError('Python lock manifest path mismatch')
    manifest = read_json(paths['manifest'])
    expected_inputs = {name: digest(built_root / name) for name in PYTHON_REQUIREMENTS}
    if (manifest.get('schema') != 1 or manifest.get('inputs') != expected_inputs
            or manifest.get('lock_sha256') != digest(paths['lock'])
            or locked_packages(read_json(paths['install_report'])) != manifest.get('packages')
            or paths['lock'].read_text(encoding='utf-8') != lock_text(manifest['packages'])):
        raise ValueError('Python lock/report/source input evidence mismatch')
    check_input_pins([built_root / name for name in PYTHON_REQUIREMENTS], manifest['packages'])


def validate_receipts(root: Path, build_path: Path, installed_path: Path) -> Path:
    current = check(root)
    build, installed = read_json(build_path), read_json(installed_path)
    if build.get("analysis_only") is True:
        raise ValueError("Analysis-only build receipt: the candidate was never executed or verified")
    if (build.get("source_tree_clean") is not True
            or not re.fullmatch(r"[0-9a-f]{40}", str(build.get("source_commit", "")))
            or installed.get("source_tree_clean") is not True
            or installed.get("source_commit") != build["source_commit"]):
        raise ValueError("Build and installed receipts require the same clean source commit")
    artifacts = build["artifacts"]
    installers = [a for a in artifacts if Path(a["path"]).name == f"Axx_{current}_x64-setup.exe"]
    if len(installers) != 1 or not build.get("source_hashes") or not build.get("steps"):
        raise ValueError("Missing complete build receipt for current version")
    if any(step["exit_code"] != 0 for step in build["steps"]):
        raise ValueError("Build receipt contains failed steps")
    built_root = build_path.resolve().parent
    if built_root.name in ("build", "evidence"):
        built_root = built_root.parent
    elif built_root.parent.name in ("build", "evidence"):
        built_root = built_root.parent.parent
    sources = {}
    for name, sha in build["source_hashes"].items():
        path = Path(name)
        try:
            relative = path.resolve().relative_to(built_root) if path.is_absolute() else path
        except ValueError as exc:
            raise ValueError("Build receipt names a source outside its checkout") from exc
        sources[relative] = sha
    if {(root / name).resolve() for name in sources} != source_inventory(root):
        raise ValueError("Source inventory changed since build; rebuild before publication")
    for artifact in artifacts:
        if artifact["version"] != current or digest(Path(artifact["path"])) != artifact["sha256"].lower():
            raise ValueError("Build artifact hash or version mismatch")
    text_sources = {'.py', '.js', '.html', '.css', '.rs', '.ps1', '.json', '.toml', '.txt'}
    for name, sha in sources.items():
        if digest(root / name) == sha.lower():
            continue
        built = built_root / name
        # Check the exact build bytes first; another checkout may differ only in line endings.
        if ((name.suffix.lower() not in text_sources and 'license-notices' not in name.parts and name != Path('LICENSE'))
                or not built.is_file() or digest(built) != sha.lower()
                or (root / name).read_bytes().replace(b'\r\n', b'\n') != built.read_bytes().replace(b'\r\n', b'\n')):
            raise ValueError(f"Source changed since build: {name}")
    validate_python_environment(build, built_root)
    item = installers[0]
    if (installed.get("result") != "INSTALLED_RUNTIME_STARTED" or installed.get("version") != current
            or installed.get("installer_sha256", "").lower() != item["sha256"].lower()
            or installed.get("installer_exit") != 0 or not installed.get("native_window_visible")
            or not installed.get("backend", {}).get("authenticated_by_native_host")
            or installed.get("backend", {}).get("unauthenticated_http_status") != 401):
        raise ValueError("Installer has no matching successful installed runtime receipt")
    validate_native_delivery(build, installed, installed_path)
    validate_backend_delivery(root, built_root, build, installed, installed_path)
    return Path(item["path"])


def validate_native_delivery(build: dict, installed: dict, installed_path: Path) -> None:
    native = [item for item in build["artifacts"] if Path(item["path"]).name == "Axx.exe"]
    proof_path = installed_path.with_name("installed-files.json")
    if len(native) != 1 or not proof_path.is_file():
        raise ValueError("Native delivery requires one Axx.exe and installed-files.json proof")
    proof = read_json(proof_path)
    executable = installed.get("executable")
    expected_hash = str(installed.get("executable_sha256", "")).lower()
    if (not re.fullmatch(r"[0-9a-f]{64}", expected_hash)
            or proof.get("result") != "PASS"
            or proof.get("version") != installed.get("version")
            or not executable or not proof.get("installed_directory")
            or Path(executable).name != "Axx.exe"
            or Path(proof["installed_directory"]).resolve() != Path(executable).resolve().parent
            or str(proof.get("installed_exe_sha256", "")).lower() != expected_hash
            or str(proof.get("release_exe_sha256", "")).lower() != native[0]["sha256"].lower()
            or digest(Path(executable)) != expected_hash):
        raise ValueError("Installed native executable does not match its verified runtime proof")
    release_bytes = Path(native[0]["path"]).read_bytes()
    actual = Path(executable).read_bytes()
    old, new = b"BUNDLE_TYPE_VAR_UNK", b"BUNDLE_TYPE_VAR_NSS"
    if actual != release_bytes and (release_bytes.count(old) != 1
                                   or actual != release_bytes.replace(old, new, 1)):
        raise ValueError("Installed native executable differs outside the exact NSIS marker")


def validate_backend_delivery(root: Path, built_root: Path, build: dict,
                              installed: dict, installed_path: Path) -> None:
    """Require complete onedir evidence; never treat an EXE hash as DLL proof."""
    if "backend_bundle" not in build:
        if (any(Path(item["path"]).parent.name == "axx-backend" for item in build["artifacts"])
                or (built_root / "dist/axx-backend/_internal").exists()
                or (root / "src-tauri/resources/_internal").exists()):
            raise ValueError("ONEDIR backend requires a complete bundle build receipt")
        return
    bundle = build["backend_bundle"]
    backend_receipt = built_root / "build/backend-build-receipt.json"
    if not backend_receipt.is_file() or read_json(backend_receipt).get("bundle") != bundle:
        raise ValueError("Backend build receipt does not match the complete bundle manifest")
    if read_json(backend_receipt).get('python_environment') != build.get('python_environment'):
        raise ValueError('Backend Python environment evidence differs from build receipt')
    # Verify both the packaged build output and the resources actually fed to
    # Tauri. When publishing from another checkout, check its staging too.
    for directory in {built_root / "dist/axx-backend", built_root / "src-tauri/resources",
                      root / "dist/axx-backend", root / "src-tauri/resources"}:
        verify_backend_bundle(directory, bundle)
    backend_artifacts = [item for item in build["artifacts"]
                         if Path(item["path"]).name == "axx-backend.exe"]
    entry = next(item for item in bundle["files"] if item["path"] == "axx-backend.exe")
    if (len(backend_artifacts) != 1
            or Path(backend_artifacts[0]["path"]).resolve() != (built_root / "dist/axx-backend/axx-backend.exe").resolve()
            or backend_artifacts[0]["sha256"].lower() != entry["sha256"]
            or backend_artifacts[0].get("bytes") != entry["bytes"]):
        raise ValueError("Backend artifact does not match its complete bundle manifest")
    proof_path = installed_path.with_name("installed-files.json")
    if not proof_path.is_file():
        raise ValueError("ONEDIR backend requires installed-files.json verification evidence")
    proof = read_json(proof_path)
    identity = {"layout": "onedir", "manifest_sha256": bundle["manifest_sha256"],
                "files_verified": len(bundle["files"])}
    executable = installed.get("executable")
    if (proof.get("result") != "PASS" or proof.get("version") != installed["version"]
            or proof.get("backend_bundle") != identity or not executable
            or proof.get("backend_sha256") != entry["sha256"]
            or not proof.get("installed_directory")
            or Path(proof["installed_directory"]).resolve() != Path(executable).resolve().parent):
        raise ValueError("Installed backend bundle verification does not match the build")
    verify_backend_bundle(Path(proof["installed_directory"]) / "resources", bundle)


def remote_release(tag: str):
    # The REST lookup by tag omits unpublished drafts. gh release view also
    # searches the authenticated draft list, then its database ID is unambiguous.
    result = subprocess.run(["gh", "release", "view", tag, "--repo", REPO, "--json", "databaseId"],
                            text=True, encoding="utf-8", capture_output=True)
    if result.returncode:
        if result.stderr.strip().lower() == "release not found":
            return None
        raise RuntimeError(result.stderr.strip())
    release_id = int(json.loads(result.stdout)["databaseId"])
    return json.loads(run("gh", "api", f"repos/{REPO}/releases/{release_id}"))


def verify_asset(asset, path: Path):
    if (asset.get("state") != "uploaded" or asset.get("size") != path.stat().st_size
            or asset.get("digest") != "sha256:" + digest(path)):
        raise ValueError(f"GitHub asset differs from verified local file: {path.name}")


def validate_publication_source(root: Path, build: dict) -> None:
    if run("git", "status", "--porcelain", root=root):
        raise ValueError("Commit source and release tooling before publishing; working tree must be clean")
    if run("git", "rev-parse", "HEAD", root=root) != build["source_commit"]:
        raise ValueError("Publish the exact source commit used for the verified build")


def publish(args):
    current = check(ROOT)
    installer = validate_receipts(ROOT, args.build_result.resolve(), args.install_result.resolve())
    validate_companion_receipt(ROOT, args.companion_result.resolve())
    if not args.notes.is_file() or not args.notes.read_text(encoding="utf-8").strip():
        raise ValueError("A nonempty release notes file is required")
    build = read_json(args.build_result.resolve())
    validate_publication_source(ROOT, build)
    if args.dry_run:
        print(f"PASS: v{current} build, installed runtime and desktop/mobile compatibility receipts match. No publication performed.")
        return
    if run("git", "branch", "--show-current") != "main":
        raise ValueError("Publish from main")
    if run("git", "remote", "get-url", "origin") not in (f"https://github.com/{REPO}.git", f"git@github.com:{REPO}.git"):
        raise ValueError("Unexpected origin repository")
    run("git", "fetch", "origin", "main")
    commit = run("git", "rev-parse", "HEAD")
    if commit != run("git", "rev-parse", "origin/main"):
        raise ValueError("Push the verified source to origin/main before publishing")
    with OperationLock(ROOT, "publish", revision=commit):
        tag = "v" + current
        staging = ROOT / "build" / f"publish-{tag}"
        staging.mkdir(parents=True, exist_ok=True)
        sums = staging / "SHA256SUMS.txt"
        sums.write_text(f"{digest(installer)}  {installer.name}\n", encoding="utf-8")
        release = remote_release(tag)
        if release is None:
            run("gh", "release", "create", tag, "--repo", REPO, "--target", commit,
                "--draft", "--prerelease", "--title", f"Axx {current} - Windows x64 test release",
                "--notes-file", str(args.notes.resolve()))
            release = remote_release(tag)
        if release is None:
            raise RuntimeError("GitHub has not returned the new draft; retry after confirming it exists")
        if release["draft"] and release["target_commitish"] != commit:
            raise ValueError("Existing draft points to different source; inspect it before continuing")
        if not release["draft"]:
            resolved = json.loads(run("gh", "api", f"repos/{REPO}/commits/{tag}"))["sha"]
            if resolved != commit:
                raise ValueError("Existing release points to a different commit; use a new version")
        for path in (installer, sums):
            asset = next((a for a in release["assets"] if a["name"] == path.name), None)
            if asset:
                verify_asset(asset, path)
            elif release["draft"]:
                print(f"Uploading {path.name}", flush=True)
                run("gh", "release", "upload", tag, str(path), "--repo", REPO)
            else:
                raise ValueError("Published release is missing an expected asset")
        release = remote_release(tag)
        for path in (installer, sums):
            verify_asset(next(a for a in release["assets"] if a["name"] == path.name), path)
        if release["draft"]:
            run("gh", "release", "edit", tag, "--repo", REPO, "--draft=false", "--prerelease")
        release = remote_release(tag)
        if release["draft"]:
            raise RuntimeError("GitHub still reports a draft; README was not changed")
        write_json(ROOT / "release.json", {"version": current, "sha256": digest(installer),
                                           "prerelease": True, "source_commit": commit})
        (ROOT / "README.md").write_text(render_readme(ROOT, current), encoding="utf-8")
        check(ROOT)
        run("git", "add", "--", "README.md", "release.json")
        run("git", "commit", "-m", f"docs: point Windows download to verified {tag} release")
        run("git", "push", "origin", "main")
        print(f"Published and README pushed: {release['html_url']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    change = commands.add_parser("sync")
    change.add_argument("--version")
    upload = commands.add_parser("publish")
    upload.add_argument("--build-result", type=Path, required=True)
    upload.add_argument("--install-result", type=Path, required=True)
    upload.add_argument("--companion-result", type=Path, required=True)
    upload.add_argument("--notes", type=Path, required=True)
    upload.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "sync":
            sync(ROOT, args.version)
            print("Desktop versions and README synchronized")
        elif args.command == "check":
            print(f"PASS: desktop versions and README agree (v{check(ROOT)})")
        else:
            publish(args)
    except (ValueError, RuntimeError, OSError, KeyError, StopIteration) as error:
        print(f"Release stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
