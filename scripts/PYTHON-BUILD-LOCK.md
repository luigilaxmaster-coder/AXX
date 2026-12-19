# Windows Python wheel lock

F-08 remains **partial** until the full Windows dependency graph is resolved,
installed with hashes in a fresh venv, and the resulting backend bundle is built
and verified. The small SENTINEL test lock in `build/` is not a desktop build lock.
The helper verifies metadata/inventory and wheel hashes recorded by pip; it does
not authenticate a human reviewer or establish that installed files are untampered.

Run from the repository root with the intended Windows Python 3.12 interpreter.
These are future build instructions; they do not authorize a build or installation
while the Microsoft/native acceptance gates remain blocked.

```powershell
$inputs = @('requirements-build.txt', 'requirements-converter.txt', 'requirements-mobile.txt', 'requirements-cad.txt', 'requirements-speech.txt', 'requirements-computer-use.txt', 'requirements-telegram.txt', 'requirements-coding-agents.txt', 'requirements-axx-connect.txt')
$pipInputs = @(); $lockInputs = @()
foreach ($inputFile in $inputs) {
    $pipInputs += @('-r', $inputFile)
    $lockInputs += @('--input', $inputFile)
}
if ((Test-Path build/python-lock-resolver) -or (Test-Path build/python-locked-build)) { throw 'Use fresh venv directories; do not reuse an existing environment' }
python -m venv build/python-lock-resolver
if ($LASTEXITCODE) { throw 'Resolver venv creation failed' }
$resolverPython = Join-Path (Get-Location) 'build/python-lock-resolver/Scripts/python.exe'
& $resolverPython -m pip install --dry-run --ignore-installed --only-binary=:all: --report build/python-resolve-report.json @pipInputs
if ($LASTEXITCODE) { throw 'Wheel-only resolution failed; investigate instead of allowing source builds' }
# Review the complete report and package provenance before recording the lock.
& $resolverPython scripts/python_build_lock.py create --report build/python-resolve-report.json --lock requirements-windows-cp312.lock.txt @lockInputs
if ($LASTEXITCODE) { throw 'Lock generation failed' }
python -m venv build/python-locked-build
if ($LASTEXITCODE) { throw 'Build venv creation failed' }
$buildPython = Join-Path (Get-Location) 'build/python-locked-build/Scripts/python.exe'
& $buildPython -m pip install --require-hashes --no-deps --only-binary=:all: -r requirements-windows-cp312.lock.txt --report build/python-install-report.json
if ($LASTEXITCODE) { throw 'Hash-verified installation failed' }
& $buildPython -m pip check
if ($LASTEXITCODE) { throw 'Dependency consistency check failed' }
& $buildPython scripts/python_build_lock.py verify --lock requirements-windows-cp312.lock.txt --report build/python-install-report.json @lockInputs
if ($LASTEXITCODE) { throw 'Build environment verification failed' }
```

Review and commit both generated lock files (the `.txt` and `.txt.json`) with
their requirement inputs. Keep the installation report as private build evidence.
Once building is authorized and the source tree is clean, the existing build
command additionally takes:

```powershell
powershell -File scripts/build-windows.ps1 -PythonExecutable $buildPython -PythonDependencyLock requirements-windows-cp312.lock.txt -PythonInstallReport build/python-install-report.json
```

Do not use this last command during the current no-build phase. The build gate
records the lock, manifest and installation report as three checkout-relative
paths with SHA256 in the explicit `python_environment` field of build/backend
receipts. The fixed source inventory hashes `requirements-build.txt` and the
helper; it does not absorb arbitrary evidence paths. Publication validates private
evidence in the original build checkout, so another public checkout does not need
the installation report. Full bundle checks, native acceptance, signing,
Defender/Microsoft resolution and publication gates remain separate. A new lock
is necessary when requirement inputs or the Python/platform target change.
