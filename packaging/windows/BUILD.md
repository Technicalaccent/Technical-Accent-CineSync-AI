# Technical Accent - CineSync AI v2.0 · Windows x64

Use a clean checkout at the exact reviewed revision. The root src/music_features.py must include the STATE_DIR change. The files in packaging/windows are the build inputs. Do not include generated remove.nsh or binary files in version control.

1. Install Visual Studio 2022 with the x64 C++ toolchain, CMake, NSIS 3.11, Windows .NET Framework 4.8 and Python 3.11 for the build. Set NSIS_HOME to the NSIS directory containing COPYING. Use an empty short build directory outside the checkout. Never build on top of an installation.
2. Obtain https://codeload.github.com/libsndfile/libsndfile/zip/31d95ae2222bef10f5215354060926f8be3e42e3 as snd.zip. Verify SHA-256 2428df57dbcdaaacd7cec40db9ab1a46e5f6a28cdda6cad7a434adaef0f78a79. Use the exact source shipped inside the ZIP edition if upstream changes the archive. Do not ship any substitute source.
3. Run the following from that empty build directory after placing snd.zip there. Set $repo to the checkout. Stop at any error. Review scripts, verify upstream tool authenticity and keep diagnostics outside the release. Use a clean source tree without Python caches. The Windows wrapper declarations and BSD notice are copied unchanged from SoundFile 0.14.0 win_amd64, whose original wheel hash is recorded in the source requirements lock.

~~~powershell
$ErrorActionPreference = 'Stop'
if ((Get-FileHash snd.zip).Hash -ne '2428df57dbcdaaacd7cec40db9ab1a46e5f6a28cdda6cad7a434adaef0f78a79') { throw 'Source mismatch' }
& "$repo\packaging\windows\build-sound.cmd" "$pwd\snd.zip"
if ($LASTEXITCODE) { throw 'Audio build failed' }
New-Item -ItemType Directory work,work/package,work/candidates
Copy-Item "$repo/packaging/windows" work/update -Recurse
Set-Location work
python -I update/stage.py "$repo" "$env:NSIS_HOME"
if ($LASTEXITCODE) { throw 'Staging failed' }
& "$env:SystemRoot\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /target:winexe /optimize+ /win32icon:package\assets\accent.ico "/out:package\Technical Accent - CineSync AI.exe" update\Launcher.cs
if ($LASTEXITCODE) { throw 'Launcher build failed' }
python -I update/finish.py
if ($LASTEXITCODE) { throw 'Portable build failed' }
& "$env:NSIS_HOME\makensis.exe" update/setup.nsi
if ($LASTEXITCODE) { throw 'Setup build failed' }
~~~

4. Compare installed files to the portable archive, verify source identity, run dependency installation in a disposable copy, and perform the security scan on the actual release packages. Generate new checksums after rebuilding. ZIP entry timestamps are normalized. Native builds need not be byte reproducible. Only publish unprovisioned packages. Never include local-2, private environments or model data.
