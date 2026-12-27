![Technical Accent - CineSync AI v2.0 · Offline AI Cinematic Video Editor](assets/branding/banner.png)

<h1 align="center">Technical Accent - CineSync AI</h1>
<p align="center"><strong>Offline AI Cinematic Video Editor for Windows</strong><br>
Start with a soundtrack. CineSync AI finds the beats and arranges your footage into a first cut.<br>
Move a cut, hold a shot or change the grade before you export.</p>

<p align="center">
<a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/latest"><img src="https://img.shields.io/github/v/release/Technicalaccent/Technical-Accent-CineSync-AI?style=flat&amp;labelColor=20243D&amp;color=7451CD" alt="Release"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-6466dd?style=flat&amp;labelColor=20243D&amp;color=7451CD" alt="MIT"></a>
<a href="#system-requirements"><img src="https://img.shields.io/badge/Windows-11_x64-6466dd?style=flat&amp;labelColor=20243D&amp;color=7451CD" alt="Windows x64"></a>
<a href="#developer-setup"><img src="https://img.shields.io/badge/Python-3.11-6466dd?style=flat&amp;labelColor=20243D&amp;color=7451CD" alt="Python"></a>
<a href="#ai-enhancement"><img src="https://img.shields.io/badge/AI-Local-6466dd?style=flat&amp;labelColor=20243D&amp;color=7451CD" alt="Local AI"></a>
<a href="#system-requirements"><img src="https://img.shields.io/badge/NVIDIA-NVENC-6466dd?style=flat&amp;labelColor=20243D&amp;color=7451CD" alt="NVIDIA"></a>
<br>
<a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/stargazers"><img src="https://img.shields.io/github/stars/Technicalaccent/Technical-Accent-CineSync-AI?style=flat&amp;labelColor=20243D&amp;color=146C88" alt="Stars"></a>
<a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/forks"><img src="https://img.shields.io/github/forks/Technicalaccent/Technical-Accent-CineSync-AI?style=flat&amp;labelColor=20243D&amp;color=146C88" alt="Forks"></a>
<a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases"><img src="https://img.shields.io/github/downloads/Technicalaccent/Technical-Accent-CineSync-AI/total?style=flat&amp;labelColor=20243D&amp;color=146C88" alt="Release downloads"></a>
<a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/issues"><img src="https://img.shields.io/github/issues/Technicalaccent/Technical-Accent-CineSync-AI?style=flat&amp;labelColor=20243D&amp;color=146C88" alt="Open issues"></a>
</p>

<p align="center">
<a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/download/v2.0.0/Technical-Accent-CineSync-AI-v2.0-Setup.exe"><img src="assets/branding/setup.svg" width="258" alt="Download the Windows installer for v2.0"></a>
<a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/download/v2.0.0/Technical-Accent-CineSync-AI-v2.0-Portable.zip"><img src="assets/branding/portable.svg" width="258" alt="Download the portable ZIP for v2.0"></a>
</p>
<p align="center">
<a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/latest">Latest release</a> · <a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/download/v2.0.0/SHA256SUMS.txt">SHA-256 checksums</a> · <a href="packaging/windows/INSTALLATION_GUIDE.md">Install guide</a> · <a href="https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/tree/v2.0.0">Source</a> · <a href="packaging/windows/MODEL_INSTALLATION.md">Optional models</a>
</p>

> **First launch** · Both editions need `Install dependencies.cmd` once. Allow internet access for that step or supply the [pinned files offline](packaging/windows/INSTALLATION_GUIDE.md). No separate Python installation is needed.

![CineSync AI workspace with a synthetic city scene, picture-in-picture video, two audio layers and a monochrome effect](docs/editor.png)

## From soundtrack to timeline

| Workspace | What you can do |
| --- | --- |
| **AI Auto Edit** | Detect beats and onsets, review estimated sections and set shot lengths. Use a fixed seed to compare changes in pacing. |
| **Smart Analysis** | Rank shots by sharpness, movement and framing. Review duplicates and adjust face-aware crops for vertical or square video. |
| **Multitrack editing** | Snap to beats, split clips and layer video, audio and effects. Lock finished shots, undo edits and save or recover projects. |
| **Cinematic finishing** | Pair a dissolve with a slow push-in, keyframe camera movement, shape speed ramps and grade with local cube LUTs. |
| **Export** | Queue MP4 renders, adjust the audio mix and choose automatic encoding or CPU fallback. |

## Inside the editor

![Multitrack timeline showing two video layers, audio waveforms, a playhead and a monochrome effect](assets/screenshots/timeline.png)

<details>
<summary><strong>Explore the editing panels</strong> · Music, shot selection, effects and export</summary>

| AI Auto Edit | Smart Analysis |
| --- | --- |
| ![Beat confidence, style and pacing controls](assets/screenshots/music.png) | ![Synthetic scene thumbnails and quality scores](assets/screenshots/smart.png) |
| **Effects library** | **Export settings** |
| ![Searchable effects with a dissolve selected](assets/screenshots/effects.png) | ![MP4 shape, resolution, frame rate and encoding options](assets/screenshots/export.png) |

</details>

## Edit to the music

![Import videos and music, analyze media locally, detect beats, select shots, edit the timeline, apply effects and optional AI, render on CPU or GPU, then export](assets/branding/workflow.svg)

Try the same chorus twice. In **AI Auto Edit**, choose **Romantic** and generate a cut. Save it, shorten the minimum shot length and regenerate with the same seed. Compare the two previews against the waveform. Lock the shots you want to keep before another pass.

[Read the editing guide](docs/EDITING.md)

## AI enhancement

Run a short **Test segment** before enhancing a full clip. This capture shows **Low light recovery** on synthetic footage. The left half is the original and the right half uses conventional filters.

![Original city chart on the left and brighter processed chart on the right](assets/screenshots/compare.png)

<details>
<summary><strong>Enhancement controls and optional neural models</strong></summary>

<img src="assets/screenshots/enhance.png" width="340" alt="AI Enhance showing Low light recovery with AI scaling and interpolation off">

- **Real-ESRGAN** scales footage with general or anime models. Generated textures can differ from the original.
- **RIFE** estimates intermediate frames. Check fast motion and scene changes for artifacts.
- **GFPGAN** can change facial details. Restoration is off by default. The legacy face runtime has unresolved dependency concerns and is not recommended.

Core editing and traditional filters require no model weights. Install compatible runtimes and weights separately after reviewing the [model terms](MODEL_LICENSES.md) and [packaged model guide](packaging/windows/MODEL_INSTALLATION.md).

</details>

## Install on Windows

1. Download [Setup.exe](https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/download/v2.0.0/Technical-Accent-CineSync-AI-v2.0-Setup.exe) or [Portable.zip](https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/download/v2.0.0/Technical-Accent-CineSync-AI-v2.0-Portable.zip) from the [official v2.0 release](https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/tag/v2.0.0). Verify the source and [SHA-256](https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/download/v2.0.0/SHA256SUMS.txt) before opening it.
2. Run Setup or extract the **entire** ZIP into a new, writable folder.
3. Run **Install dependencies.cmd** in that folder. Confirm the downloads and wait for setup to finish.
4. Launch **Technical Accent - CineSync AI.exe**.
5. Choose **Add Videos** and **Add Music**, then **Analyze music** in **AI Auto Edit**.
6. Choose a style, select **Generate**, review **Preview** and select **Export Video**.

**Unsigned executables** may trigger Windows SmartScreen. Stop if the source or checksum is unexpected. Keep Windows security protections enabled.

<details>
<summary>Verify a download in PowerShell</summary>

From the download directory, run the command for your edition and compare the full hash with the corresponding line in the [release checksums](https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/releases/download/v2.0.0/SHA256SUMS.txt).

```powershell
Get-FileHash .\Technical-Accent-CineSync-AI-v2.0-Setup.exe -Algorithm SHA256
Get-FileHash .\Technical-Accent-CineSync-AI-v2.0-Portable.zip -Algorithm SHA256
```

</details>

## System requirements

- **Windows 11 x64** with .NET Framework 4.8, current PowerShell, curl and tar.
- **Storage** for several GB of dependencies, plus your footage, previews and exports.
- **NVIDIA hardware is optional.** Compatible drivers enable NVENC encoding. CUDA inference requires a separate model runtime. Many effects use the CPU.

## Offline operation and privacy

After setup, import, analyze, edit and export local media without an account or cloud service. For a disconnected machine, follow the [offline provisioning instructions](packaging/windows/INSTALLATION_GUIDE.md). Project files reference local media and can reveal paths. Keep them private and share synthetic examples when reporting bugs.

## Technical architecture

<details>
<summary>How the editor builds and renders a project</summary>

The PySide6 desktop reads local media through FFprobe and FFmpeg. Librosa and NumPy analyze timing while OpenCV evaluates candidate shots. The editing engine stores its decisions in an editable timeline. FFmpeg renders preview proxies and final exports. Optional local inference runs through the enhancement workspace.

[Browse the source](src/) · [Windows packaging](packaging/windows/BUILD.md)

</details>

## Known limitations

Beat locations, shot scores and framing are estimates. Rendered previews take time to refresh. Long UHD jobs and full-frame interpolation can exceed available memory. Other operating systems and GPU vendors have not been qualified. [All limitations](KNOWN_LIMITATIONS.md)

## Troubleshooting

| Symptom | First step |
| --- | --- |
| App will not start | Check that the folder is writable and dependency setup completed. Keep all extracted files together. |
| Hardware export fails | Select CPU processing and retry a short segment. |
| Model unavailable | Check the runtime, filenames and registered hashes in Model Manager. |
| Preview looks out of date | Render a new preview after changing the timeline. |

## Developer setup

For the **source checkout**, install 64-bit Python 3.11 and trusted FFmpeg and FFprobe executables on PATH. Run `setup.bat` followed by `launch.bat` from the repository root. See [source setup](docs/INSTALL.md) and [source model registration](MODEL_INSTALLATION.md).

[Contribute](CONTRIBUTING.md) · [Report an issue](https://github.com/Technicalaccent/Technical-Accent-CineSync-AI/issues/new/choose) · [Security disclosures](SECURITY.md) · [Code of conduct](CODE_OF_CONDUCT.md)

## Roadmap

Priorities include broader Windows hardware coverage, longer export and cancellation tests, memory profiling and review of optional model dependencies. [Follow the roadmap](ROADMAP.md).

## License and acknowledgements

Original Technical Accent materials are covered by the [MIT license](LICENSE). Python, PySide6, FFmpeg, libsndfile, OpenCV, Librosa, Real-ESRGAN, RIFE and GFPGAN retain their respective licenses. Review the [binary notices](packaging/windows/THIRD_PARTY_NOTICES.md), [source acknowledgements](THIRD_PARTY_NOTICES.md) and [model licenses](MODEL_LICENSES.md) before redistribution.

<details>
<summary>About CineSync AI v2.0</summary>

![About dialog with Technical Accent attribution and third-party acknowledgements](docs/about.png)

</details>

---

<p align="center"><img src="assets/accent.png" alt="" width="42"><br><strong>Developed by Technical Accent</strong><br>CineSync AI · Offline AI Cinematic Video Editor</p>
