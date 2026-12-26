# Contributing

Use a local working copy and follow [Windows setup](docs/INSTALL.md). Keep changes focused, preserve project compatibility and make changes to offline behavior explicit. Use generated charts and timing pulses. Do not attach private projects, machine reports, logs or licensed media.

Run the relevant standalone tests in PowerShell from the project root.

~~~powershell
$env:PYTHONPATH = ".;tests"
$env:NUMBA_CACHE_DIR = Join-Path $PWD ".cache/numba"
$python = ".venv/Scripts/python.exe"
& $python tests/test_brand.py
& $python tests/test_editor.py
& $python tests/test_layers.py
& $python tests/test_music_engine.py
& $python tests/test_finishing_transitions.py
& $python tests/test_release_security.py
~~~

The scripts exercise Qt offscreen, create local synthetic fixtures and may write to temporary folders or .cache. Review output privately. Explain what changed, which tests ran and any limitations. Only contribute work you are authorized to license under MIT. Preserve third-party notices. See [conduct](CODE_OF_CONDUCT.md) and [security](SECURITY.md).
