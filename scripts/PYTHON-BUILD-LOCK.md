# Windows Python archive lock

F-08 remains **partial** until the full Windows dependency graph is resolved,
installed with hashes in a fresh venv, and the resulting backend bundle is built
and verified. The small SENTINEL test lock in `build/` is not a desktop build lock.
The helper verifies metadata/inventory and archive hashes recorded by pip; it does
not authenticate a human reviewer or establish that installed files are untampered.

Run from the repository root with the intended Windows Python 3.12 interpreter.
These are build preparation instructions; they do not establish a completed
build or authorize installation/publication past Microsoft/native acceptance gates.

The sole source-archive exception is `pyaes==1.6.1`, required by Telethon. The
reviewed PyPI archive has SHA256
`02c1b1405c38d3c370b085fb952dd8bea3fadcee6411ad99f312cc129c536d8f`
and the exact URL recorded in `python_build_lock.py`. Review found only a
`distutils.core.setup` packaging declaration and an MIT `LICENSE.txt`. The helper
rejects any other source package, version, URL or hash. This is a packaging
exception; cryptographic algorithms are unchanged. `setuptools==81.0.0` is a build
input because that reviewed legacy setup needs distutils. Build isolation is
disabled so pip cannot acquire unpinned build tools.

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
# Resolver-only preparation, separately recorded; full resolution below includes
# this pin again under --ignore-installed so the final lock is complete.
& $resolverPython -m pip install --only-binary=:all: --no-deps setuptools==81.0.0 --report build/python-resolver-bootstrap-report.json
if ($LASTEXITCODE) { throw 'Pinned resolver build-tool preparation failed' }
& $resolverPython -m pip install --dry-run --ignore-installed --only-binary=:all: --no-binary=pyaes --no-build-isolation --no-cache-dir --report build/python-resolve-report.json @pipInputs
if ($LASTEXITCODE) { throw 'Resolution failed; do not broaden the reviewed source-archive exception' }
# Review the complete report and package provenance before recording the lock.
& $resolverPython scripts/python_build_lock.py create --report build/python-resolve-report.json --lock requirements-windows-cp312.lock.txt @lockInputs
if ($LASTEXITCODE) { throw 'Lock generation failed' }
python -m venv build/python-locked-build
if ($LASTEXITCODE) { throw 'Build venv creation failed' }
$buildPython = Join-Path (Get-Location) 'build/python-locked-build/Scripts/python.exe'
$bootstrapLines = @(Get-Content requirements-windows-cp312.lock.txt | Where-Object { $_ -match '^setuptools==81\.0\.0 --hash=sha256:[0-9a-f]{64}$' })
if ($bootstrapLines.Count -ne 1) { throw 'The complete lock must contain exact setuptools81 with one reviewed hash' }
$bootstrapLines | Set-Content build/python-setuptools-bootstrap.lock.txt -Encoding Ascii
& $buildPython -m pip install --require-hashes --no-deps --only-binary=:all: -r build/python-setuptools-bootstrap.lock.txt --report build/python-bootstrap-install-report.json
if ($LASTEXITCODE) { throw 'Hash-verified build-tool bootstrap failed' }
# Reinstall the complete graph, including the bootstrapped setuptools, so this
# final report contains every locked distribution. The only sdist is pyaes.
& $buildPython -m pip install --ignore-installed --require-hashes --no-deps --only-binary=:all: --no-binary=pyaes --no-build-isolation --no-cache-dir -r requirements-windows-cp312.lock.txt --report build/python-install-report.json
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

Use that command only when the coordinated build is authorized. The build gate
records the lock, manifest and installation report as three checkout-relative
paths with SHA256 in the explicit `python_environment` field of build/backend
receipts. The fixed source inventory hashes `requirements-build.txt` and the
helper; it does not absorb arbitrary evidence paths. Publication validates private
evidence in the original build checkout, so another public checkout does not need
the installation report. Full bundle checks, native acceptance, signing,
Defender/Microsoft resolution and publication gates remain separate. A new lock
is necessary when requirement inputs or the Python/platform target change.
