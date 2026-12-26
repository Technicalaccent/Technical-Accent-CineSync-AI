<p align="center"><img src="assets/accent.png" alt="" width="88"></p>

# Technical Accent - CineSync AI

**Offline AI Cinematic Video Editor**  
Developed by Technical Accent · v2.0 · `Technical-Accent-CineSync-AI`

Turn a soundtrack and a collection of local clips into an editable cut. Review the detected beats, adjust the pacing, refine individual shots and export from one Windows desktop application. The core editor works without a model download or an online account.

![Synthetic multitrack project in the editor](docs/editor.png)

[Install](docs/INSTALL.md) · [Make a first edit](docs/EDITING.md) · [Optional models](MODEL_INSTALLATION.md) · [Limitations](KNOWN_LIMITATIONS.md) · [Security](SECURITY.md)

## Start on Windows

Use Windows 11 x64, Python 3.11 x64, and FFmpeg with FFprobe on PATH. Choose a build with H.264 software encoding, AAC, scaling and transition filters. Keep free space for originals, previews and temporary renders. NVIDIA hardware is optional for editing.

1. Extract the source to a private, writable folder. Keep the directory structure intact.
2. Run **setup.bat**. This creates a project-local Python environment and installs hash-pinned core packages. Initial setup needs internet access or a prepared wheelhouse.
3. Run **launch.bat**. For a startup check from Command Prompt, use `launch.bat --smoke-test`. The test closes the window automatically.

## Make a music-driven edit

1. Use **Add Videos** for local footage and **Add Music** for the timing track. Let analysis finish.
2. Review scene quality in **Smart Analysis**. Set framing and selection preferences, or choose shots manually.
3. In **AI Auto Edit**, select a style such as Romantic, Cinematic, DJ Mashup or Action. Choose shot-length limits and a seed for reproducible decisions. Generate a timeline.
4. Play the rendered preview. Trim or split shots, lock selections, move layers and adjust audio. Save a project before regenerating.
5. Choose **Export Video** and a new destination. Check the finished file before removing any inputs.

## What you can adjust

| Workspace | Tools |
|---|---|
| Timeline | Video, audio and effects layers, snapping, waveform, undo, project recovery and rendered previews |
| Music | Beat and onset timing, energy and estimated sections, pacing, transitions, mixing and fades |
| Finishing | Dissolves, wipes, camera moves, velocity curves, grading, local cube LUTs and procedural overlays |
| Smart Analysis | Scene boundaries, blur and exposure indicators, duplicate checks and face-aware reframing |
| AI Enhance | Traditional restoration, comparison clips and optional local trained upscaling, interpolation and face restoration |
| Export | Resolution, frame rate, aspect ratio, codec, audio, queued jobs, cancellation and software fallback |

### Hardware and offline use

Automatic mode probes local FFmpeg and encoder capabilities. Compatible NVIDIA systems can use NVENC and selected hardware decode or scale paths. Many filters run on CPU. PyTorch CUDA inference is separate from encoding. Choose CPU when hardware initialization fails. Other GPU vendors and operating systems have not been qualified.

After setup, use local files and installed packages. No subscription or mandatory cloud service is required. Traditional filters work without weights. To run trained enhancement, review the [model terms](MODEL_LICENSES.md), then follow the [opt-in guide](MODEL_INSTALLATION.md). Model Manager does not download weights. Unavailable models remain unavailable until configured.

### Troubleshooting

- **Setup cannot find a tool** — Open a new terminal and check `python --version`, `ffmpeg -version` and `ffprobe -version`.
- **Preview is slow** — Lower proxy resolution and wait for rendering. Preview generation is asynchronous.
- **Encoder unavailable** — Try CPU and H.264. Hardware encoder support varies with the driver and FFmpeg build.
- **Project opens with missing clips** — Relink the original files. Projects store references.
- **AI model unavailable** — Check registration, matching package versions and hashes. Do not bypass integrity checks.

<details><summary>Application identity and acknowledgements</summary>

![About Technical Accent - CineSync AI](docs/about.png)

</details>

## Development and license

The entry point is `main.py`. Desktop panels live in `src/ui`. Rendering, music analysis, timeline operations and enhancement are separate Python modules in `src`. [Contribution instructions](CONTRIBUTING.md) include synthetic tests. See the [roadmap](ROADMAP.md) and [changelog](CHANGELOG.md).

Original code, artwork, synthetic fixtures and documentation are available under the [MIT License](LICENSE). Third-party components and model weights retain their own terms. See [acknowledgements](THIRD_PARTY_NOTICES.md).
