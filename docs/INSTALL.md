# Install Technical Accent - CineSync AI

Use a trusted Windows 11 x64 installation, 64-bit Python 3.11 and a writable project directory. Install FFmpeg and FFprobe separately. Test them in the same Command Prompt that will launch the editor. Use trusted binaries and avoid putting untrusted tools or scripts on PATH.

Run `setup.bat`, then `launch.bat`. Setup uses the Windows wheel lock, including transitive dependencies. The shorter requirements.txt is a dependency overview. An already installed environment may satisfy pip without rehashing every file. Use a new directory for a clean verification.

## Offline setup

On a connected Windows x64 machine with Python 3.11, from the source folder run

~~~bat
python -m pip download --only-binary=:all: --require-hashes -r requirements-win311.lock -d wheels
~~~

Move the verified source and wheelhouse separately to the target computer. Put the wheels in a folder named wheels beside setup.bat. Install trusted FFmpeg tools separately. In Command Prompt run

~~~bat
set PIP_NO_INDEX=1
set PIP_FIND_LINKS=wheels
setup.bat
launch.bat --smoke-test
launch.bat
~~~

These variables apply to this shell. Never include the wheelhouse or a virtual environment in a public checkout. For a local offline functional check, import synthetic media, preview an edit, save and reopen it, and export to a new MP4. Use a disconnected test host if physical isolation is required. No changes to firewall or network adapters are necessary for ordinary use.

## Performance

CPU rendering is supported. Hardware detection uses available system APIs, NVIDIA tools when present and small FFmpeg probes. Available memory affects automatic tiling. Software fallback may be slower. Container format, effects, codec, source dimensions and free temporary storage all affect throughput. Select CPU mode or reduce preview size if resources are constrained.
