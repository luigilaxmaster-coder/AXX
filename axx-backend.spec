# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules, collect_dynamic_libs, collect_data_files, copy_metadata
from importlib.metadata import distribution
from pathlib import Path

# Models remain local; the public installer contains no model weights.
telegram_licenses = []
cad_licenses = []
for package in ('cadquery', 'cadquery-ocp', 'vtk'):
    dist = distribution(package)
    files = [item for item in dist.files or () if Path(str(item)).name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE'))]
    if not files:
        raise RuntimeError(f'Missing CAD dependency license for {package}')
    cad_licenses += [(str(dist.locate_file(item)), f'licenses/cad/{package}') for item in files]
for package in ('telethon', 'py-tgcalls', 'ntgcalls', 'pyaes'):
    dist = distribution(package)
    files = [item for item in dist.files or () if '/licenses/' in str(item).replace('\\', '/')]
    if not any(Path(str(item)).name.upper().startswith('LICENSE') for item in files):
        raise RuntimeError(f'Missing installed license for {package}')
    if package == 'ntgcalls' and not any(Path(str(item)).name == 'THIRD_PARTY_NOTICES.md' for item in files):
        raise RuntimeError('Missing NTgCalls third-party notices')
    telegram_licenses += [(str(dist.locate_file(item)), f'licenses/telegram/{package}') for item in files]

agent_dist = distribution('claude-agent-sdk')
agent_licenses = [(str(agent_dist.locate_file(item)), 'licenses/coding-agents/claude-agent-sdk')
                  for item in agent_dist.files or () if Path(str(item)).name.upper() == 'LICENSE']
if not agent_licenses:
    raise RuntimeError('Missing official Claude Agent SDK license')

a = Analysis(
    ['backend/server.py'],
    pathex=[SPECPATH, str(Path(SPECPATH) / 'vendor' / 'cli_anything_blender')],
    binaries=collect_dynamic_libs('ctranslate2') + collect_dynamic_libs('av') + collect_dynamic_libs('tokenizers')
        + collect_dynamic_libs('ifcopenshell', search_patterns=['ifcopenshell_parse_schema_*.dll'])
        + collect_dynamic_libs('pytgcalls'),
    datas=[('resources/providers.default.json', 'resources'),
           ('resources/application-profiles.json', 'resources'),
           ('resources/model-candidates.json', 'resources'),
           ('resources/ocr-model-manifest.json', 'resources'),
           ('scripts/setup-freellmapi.ps1', 'scripts'),
           ('scripts/configure-native-gateway.py', 'scripts'),
           ('scripts/anythingmcp-local.py', 'scripts'),
           ('backend/speech/moss_worker.py', 'speech'),
           ('backend/speech/prosody.py', 'speech'),
           ('resources/piper_worker.py', 'speech'),
           ('backend/speech/speech_text.py', 'speech'),
           ('backend/speech/dictation-models.json', 'backend/speech'),
           ('backend/telegram/webapp.html', 'backend/telegram'),
           ('backend/telegram/webapp.js', 'backend/telegram'),
           ('backend/telegram/webapp.css', 'backend/telegram'),
           ('mobile/www/js/desktop-avatar.js', 'mobile/www/js'),
           ('mobile/js/avatar-renderer.js', 'mobile/js'),
           ('backend/actions/uia_worker.ps1', 'backend/actions'),
           ('backend/actions/uia_resident_worker.ps1', 'backend/actions'),
           ('backend/actions/uia_observer.ps1', 'backend/actions'),
           ('workers/cad-worker/worker.py', 'workers/cad-worker'),
           ('resources/command-library.json', 'resources'),
           ('resources/procedure-library.zip', 'resources'),
           ('master_icon.png', '.'),
           # Acts record the real interface; the desktop copy is sealed inside Axx.exe.
           ('1.AXX/Axx.html', '1.AXX'), ('1.AXX/scripts', '1.AXX/scripts'),
           ('1.AXX/styles', '1.AXX/styles'), ('1.AXX/assets', '1.AXX/assets'),
           ('vendor/cli_anything_blender/LICENSE', 'licenses/cli-anything'),
           ('vendor/cli_anything_blender/UPSTREAM.json', 'licenses/cli-anything')]
           + collect_data_files('faster_whisper', excludes=['assets/*.onnx']) + collect_data_files('mcp') + collect_data_files('jsonschema_specifications')
           + collect_data_files('rapidocr_onnxruntime', excludes=['models/*'])
           + collect_data_files('telethon') + collect_data_files('pytgcalls')
           + sum((copy_metadata(package) for package in ('telethon', 'py-tgcalls', 'ntgcalls', 'pyaes')), [])
           + telegram_licenses + cad_licenses + agent_licenses + copy_metadata('cadquery') + copy_metadata('claude-agent-sdk'),
    hiddenimports=collect_submodules('backend', filter=lambda name: '.tests' not in name and '.test_' not in name)
        + collect_submodules('mcp', filter=lambda name: not name.startswith('mcp.cli')) + collect_submodules('uvicorn')
        + collect_submodules('telethon') + collect_submodules('pytgcalls') + collect_submodules('claude_agent_sdk') + [
        'cadquery', 'OCP',
        'cli_anything.blender.core.scene', 'cli_anything.blender.core.objects',
        'cli_anything.blender.core.lighting', 'cli_anything.blender.core.render',
        'cli_anything.blender.utils.bpy_gen', 'faster_whisper', 'ctranslate2',
        'av', 'numpy', 'tokenizers', 'huggingface_hub', 'pypdf', 'qrcode', 'qrcode.image.svg', 'websocket',
        'win32com.client', 'win32api', 'win32security', 'pythoncom', 'pywintypes', 'playwright.async_api', 'playwright.sync_api', 'psutil', 'jsonschema', 'httpx', 'anyio',
        'ifcopenshell', 'ifcopenshell.util.unit', 'rapidocr_onnxruntime', 'onnxruntime', 'ntgcalls', 'tkinter'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['torch', 'torchaudio', 'transformers', 'tensorflow', 'fairseq', 'pandas', 'matplotlib', 'pytest', 'IPython', 'jax', 'jaxlib', 'safetensors', 'diffractsim'],
    noarchive=False,
    optimize=0,
)
if any(Path(name).suffix.lower() in {'.onnx', '.bin', '.pt', '.pth', '.safetensors', '.npz'} for name, _, _ in a.datas + a.binaries):
    raise RuntimeError('Model weight files must not be bundled in the public installer')
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    contents_directory='_internal',
    name='axx-backend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='axx-backend',
)
