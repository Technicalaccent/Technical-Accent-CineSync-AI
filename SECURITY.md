# Security policy

Use a private, writable folder. Trust the source, Python interpreter, FFmpeg binaries and packages before running them. The Windows setup lock checks core wheel hashes. It does not validate an existing environment or third-party model releases. Cache folders may contain executable libraries.

Treat projects, media, fonts, LUTs, models and archives as untrusted until reviewed. Media decoders and inference engines are not sandboxes. Never publish project files, logs, environment dumps or private sample footage. Keep originals separate and choose new output paths.

The optional face environment has open [BasicSR](https://github.com/advisories/GHSA-86w8-vhw6-q9qq) and [Pillow](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) concerns. These are not core dependencies. No face runtime is bundled. Keep face restoration disabled until the environment is independently reviewed.

Report issues privately through repository security reporting if enabled. Otherwise ask the maintainers for a private channel without publishing exploit details or secrets. Provide a minimal synthetic reproduction, version and expected behavior. Never include credentials or identifying hardware data.
