"""Source/build/release guards for the approved desktop and phone companion."""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = {'contract', 'renderer_build', 'backend_tests', 'browser_tests'}
SHARED_MEMORY_INPUTS = ('backend/host_environment.py', 'backend/tests/test_host_environment.py',
    'backend/inference/ollama_capabilities.py', 'backend/tests/test_ollama_model_metadata.py',
    'backend/tests/test_visual_model_selection.py', 'backend/tests/test_acts_cloud_only.py',
    'backend/mcp_host/native_bridge.py', 'backend/tests/test_native_gateway_warmup.py',
    'scripts/anythingmcp-local.py', 'backend/tests/test_anythingmcp_local.py',
    '1.AXX/scripts/prompt-contracts.js', '1.AXX/scripts/native-voice.js', '1.AXX/scripts/test-functional-routing.cjs',
    'backend/tests/test_functional_http_routing.py', 'backend/agents/video_editing.py',
    'backend/tests/test_video_editing.py', 'backend/actions/creative_studio_tool.py',
    'backend/agents/creative_studio.py', 'backend/agents/profiles.py', 'backend/agents/syndicate.py',
    'backend/inference/intelligence_profile.py',
    'backend/memory/task_memory.py', 'backend/chat_store.py', 'backend/session_memory.py',
    'backend/agents/reflex.py', 'backend/inference/vault.py', 'backend/inference/budget.py',
    'backend/actions/window_events.py', 'backend/tests/test_window_events.py',
    'backend/agents/requirement_findings.py', 'backend/tests/test_requirement_findings.py',
    'backend/inference/adapter.py', 'backend/inference/router.py', 'backend/inference/provider_settings.py',
    'backend/tests/test_credential_vault.py', 'backend/tests/test_inference_budget.py',
    'backend/agents/scene.py', 'backend/agents/intelligence.py', 'backend/agents/live_guide.py', 'backend/agents/cua_reader.py',
    'backend/tests/test_omnis_scene.py', 'backend/tests/test_omnis_intelligence.py', 'backend/tests/test_omnis_live_guide.py',
    'backend/tests/test_omnis_evolution.py', '1.AXX/magic-pen-live.html', '1.AXX/scripts/magic-pen.js',
    'backend/tests/test_omnis_cua_reader.py', 'backend/mcp_host/client_manager.py', 'backend/mcp_host/worker.py',
    '1.AXX/scripts/agents/acts-studio.js', '1.AXX/scripts/notch/notch-projections.js',
    'src-tauri/src/magic_pen.rs', 'src-tauri/src/capture.rs', 'src-tauri/src/lib.rs',
    'backend/server.py', '1.AXX/scripts/chat-workspace.js', '1.AXX/scripts/mobile-gateway.js',
    'backend/action_learning.py', 'backend/memory/skill_memory.py', 'backend/capability_workshop.py',
    'backend/commands.py', 'backend/procedure_library.py', 'backend/anticipation.py',
    '1.AXX/scripts/capability-workshop.js', '1.AXX/scripts/command-library.js', '1.AXX/scripts/anticipation.js', 'resources/procedure-library.zip',
    '1.AXX/scripts/skill-library.js', 'backend/goal_criteria.py', 'backend/memory/procedural_memory.py',
    'backend/actions/cli_blender.py', 'backend/actions/blender_scene.py', 'backend/actions/process_runner.py',
    'backend/agents/context.py', 'backend/agents/events.py', 'backend/agents/overseer.py',
    'backend/agents/continuity.py', 'backend/agents/act_inference.py', 'backend/agents/http_api.py',
    'backend/sentinel.py', '1.AXX/scripts/sentinel.js', '1.AXX/scripts/sentinel.css',
    '1.AXX/scripts/test-sentinel-ui.py', 'scripts/test-simplicity-ui.py',
    'backend/computer_vision.py', 'backend/actions/windows_automation.py', 'backend/actions/uia_worker.ps1',
    'backend/tests/test_window_title_scope.py',
    'backend/tests/test_omnis_sentinel.py', 'backend/tests/test_omnis_sentinel_http.py',
    'backend/agents/orchestrator.py', 'backend/evolution_flags.py',
    'backend/tests/test_omnis_context.py', 'backend/tests/test_omnis_context_http.py',
    'backend/tests/test_omnis_events.py', 'backend/tests/test_omnis_overseer.py',
    'backend/tests/test_omnis_continuity.py',
    'docs/omnis/contracts/runtime-context-binding.schema.json',
    'docs/omnis/fixtures/runtime-context-binding.example.json')

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def sha(text):
    return hashlib.sha256(text.replace('\r\n', '\n').encode('utf-8')).hexdigest()

def protected_text(root, name):
    path, _, section = name.partition('#')
    file = (root / path).resolve()
    if not file.is_relative_to(root.resolve()):
        raise ValueError('Baseline path escapes the project')
    text = file.read_text(encoding='utf-8')
    if section == 'inline-styles':
        return '\n'.join(re.findall(r'<style(?:\s[^>]*)?>(.*?)</style>', text, re.S | re.I))
    if section == 'home':
        match = re.search(r'<section id="pane-axx"(?:\s[^>]*)?>.*?</section>', text, re.S)
        if not match:
            raise ValueError('Approved phone home is missing')
        return match[0]
    if section:
        raise ValueError('Unknown baseline section')
    return text

def renderer_source(root):
    text = (root / '1.AXX/Axx.html').read_bytes().decode('utf-8')
    start = text.index('<script>"use strict";') + len('<script>')
    marker = text.index('    Axx.SoftwareRenderer = SoftwareRenderer;', start)
    end = text.index('})(Axx || (Axx = {}));', marker) + len('})(Axx || (Axx = {}));')
    return text[start:end]

def versions(root):
    gradle=(root / 'mobile/android/app/build.gradle').read_text(encoding='utf-8')
    match=re.search(r'\bversionCode\s+(\d+)\b',gradle)
    if not match or int(match[1])<1:
        raise ValueError('Android versionCode must be a positive integer')
    return {'desktop': read(root / 'package.json')['version'], 'android': read(root / 'mobile/package.json')['version'], 'android_code':int(match[1])}

def check_contract(root=ROOT, built=False):
    contract = read(root / 'mobile/companion-contract.json')
    if contract['id'] != 'axx-companion-v1' or contract['api_prefix'] != '/v1' or contract['revision'] != 1:
        raise ValueError('Contract change needs a reviewed migration, not an in-place v1 replacement')
    baseline = read(root / 'mobile/design-baseline.json')
    for name, expected in baseline['protected'].items():
        if sha(protected_text(root, name)) != expected:
            raise ValueError(f'Approved design changed: {name}. Restore it or obtain an explicit design review; do not refresh hashes to pass.')
    version = versions(root)['android']
    lock = read(root / 'mobile/package-lock.json')
    gradle = (root / 'mobile/android/app/build.gradle').read_text(encoding='utf-8')
    if lock['version'] != version or lock['packages']['']['version'] != version or f'versionName "{version}-companion"' not in gradle:
        raise ValueError('Android manifests disagree; desktop and Android versions remain independent')
    approved=baseline['approved_runtime']
    newer=tuple(map(int,version.split('.')))>tuple(map(int,approved['android'].split('.')))
    code=versions(root)['android_code']
    if code<approved['android_code'] or newer and code<=approved['android_code']:
        raise ValueError('Android versionCode cannot downgrade or reuse the approved build code for a newer version')
    strings = set()
    for path in (root / 'backend/mobile').glob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        strings.update(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str))
    if missing := set(contract['required_routes']) - strings:
        raise ValueError('v1 routes removed or renamed: ' + ', '.join(sorted(missing)))
    if built:
        www = root / 'mobile/www'
        extracted = (www / 'js/desktop-avatar.js').read_bytes().decode('utf-8')
        if extracted != renderer_source(root):
            raise ValueError('Phone renderer is stale; rebuild from the current desktop source')
        build = read(www / 'companion-build.json')
        if build['versions'] != versions(root) or build['contract_sha256'] != sha((root / 'mobile/companion-contract.json').read_text(encoding='utf-8')):
            raise ValueError('Phone build provenance is stale')
        if build['renderer_sha256'] != hashlib.sha256(extracted.encode()).hexdigest():
            raise ValueError('Phone renderer differs from its build provenance')
        if (www / 'AXX-LICENSE').read_bytes() != (root / 'LICENSE').read_bytes():
            raise ValueError('Phone project license differs from its source')
    return versions(root)

def input_hashes(root):
    paths = {root / p for p in ('package.json', '1.AXX/Axx.html', '1.AXX/scripts/transfer.js', '1.AXX/scripts/test-transfer-ui.py', 'scripts/companion_contract.py', 'scripts/validate_companion.py', 'scripts/test_companion_contract.py', 'scripts/release.py', 'requirements-mobile.txt', 'requirements-companion-tests.txt')}
    paths.update(root / name for name in SHARED_MEMORY_INPUTS)
    paths.add(root / '1.AXX/scripts/feature-catalog.css')
    paths.add(root / 'LICENSE')
    for base in ('mobile', 'backend/mobile'):
        for path in (root / base).rglob('*'):
            relative = path.relative_to(root)
            if {'node_modules', 'www', 'build', '.gradle', '__pycache__', '.idea'}.intersection(relative.parts):
                continue
            if relative.as_posix().startswith(('mobile/android/app/src/main/assets/', 'mobile/android/capacitor-cordova-android-plugins/')) or relative.as_posix()=='mobile/android/app/src/main/res/xml/config.xml':
                continue
            if path.is_file() and path.suffix in {'.js', '.mjs', '.css', '.html', '.json', '.java', '.xml', '.gradle', '.properties', '.py'}:
                paths.add(path)
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() if p.suffix == '.zip'
            else sha(p.read_text(encoding='utf-8-sig')) for p in sorted(paths)}

def validate_receipt(root, path):
    check_contract(root)
    if not path.is_file():
        raise ValueError('Missing companion receipt; run python scripts/validate_companion.py against the final source')
    receipt = read(path)
    if receipt.get('result') != 'PASS' or receipt.get('versions') != versions(root):
        raise ValueError('Companion receipt does not match both current application versions')
    steps = receipt.get('steps', [])
    if len(steps) != len(CHECKS) or {step.get('id') for step in steps} != CHECKS or any(type(step.get('exit_code')) is not int or step['exit_code'] != 0 for step in steps):
        raise ValueError('Companion compatibility checks are incomplete or failed')
    if receipt.get('inputs') != input_hashes(root):
        raise ValueError('Companion evidence is stale; rerun scripts/validate_companion.py after the final changes')
    return receipt

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--built', action='store_true')
    args = parser.parse_args()
    try:
        print('PASS:', check_contract(ROOT, args.built))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, f'Companion check stopped: {exc}\n')
