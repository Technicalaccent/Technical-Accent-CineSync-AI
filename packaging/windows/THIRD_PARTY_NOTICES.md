# Technical Accent - CineSync AI v2.0

Technical Accent original materials are MIT licensed. Keep LICENSE with copies. The MIT grant does not replace third-party terms.

## Shipped software

This application uses libsndfile, copyright Erik de Castro Lopo and other contributors named in the source, under the GNU Lesser General Public License version 2.1. See licenses/LGPL-2.1.txt. The unmodified source tree with all upstream notices is included in licenses/libsndfile-source.zip. Upstream commit [31d95ae2222bef10f5215354060926f8be3e42e3](https://github.com/libsndfile/libsndfile/tree/31d95ae2222bef10f5215354060926f8be3e42e3). Source ZIP SHA-256 2428df57dbcdaaacd7cec40db9ab1a46e5f6a28cdda6cad7a434adaef0f78a79. Release x64 MSVC build, external Xiph and MPEG disabled. The upstream version string remains 1.2.2. This is a separate dynamic library.

Use licenses/build-sound.cmd with the absolute archive path from an empty directory, CMake on PATH and Visual Studio 2022 C++ x64 tools. Close the editor. Back up _soundfile_data/libsndfile_x64.dll and replace it with the compatible obj/Release/sndfile.dll under the same name. You may modify this library and reverse engineer for debugging those modifications. No library signature lock is applied. Restart and test WAV import and export. For example run local-2\python\python.exe -I -B -c "import desktop,soundfile;print(soundfile.available_formats())". Retain all notices and applicable source with any redistribution.

The Windows setup uses NSIS 3.11 with zlib compression, copyright 1999–2025 Contributors. See licenses/NSIS.txt for full terms. The launcher uses the Windows system .NET Framework. No Microsoft runtime DLLs are distributed in these packages.

## Separately acquired dependencies

The first-use helper obtains third-party files directly from upstream only after confirmation, or reads an explicitly supplied local folder. Do not redistribute a provisioned installation. This package does not ship the following binaries or their source. Review their terms before acquisition.

- [Astral CPython 3.11.18](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215), PSF plus component licenses. Windows x64 build.
- [Gyan Essentials 9.1](https://www.gyan.dev/ffmpeg/builds/) FFmpeg and FFprobe, GPL v3. For FFmpeg build provenance see the locally acquired bin/README.txt. Do not assume this is complete corresponding source.
- [Qt for Python](https://doc.qt.io/qtforpython-6/) 6.12.1. Review LGPL/GPL and component-specific terms. Replace compatible dynamic modules with the application closed in local-2/python/Lib/site-packages/PySide6 and shiboken6. No prohibition on debugging user modifications. Other wheel components include OpenCV FFmpeg, LLVM, BLAS and Microsoft runtime files. User installation does not grant downstream redistribution rights.
- See downloads.json for exact origins and pins. AI models and inference runtimes are separate. See MODEL_LICENSES.md.

|Component|Version|Declared terms (metadata)|Origin|
|---|---|---|---|
| audioread | 3.1.0 | MIT | https://pypi.org/project/audioread/3.1.0/ |
| certifi | 2026.11.20 | MPL-2.0 | https://pypi.org/project/certifi/2026.11.20/ |
| cffi | 2.1.1 | MIT-0 | https://pypi.org/project/cffi/2.1.1/ |
| charset-normalizer | 3.5.3 | MIT | https://pypi.org/project/charset-normalizer/3.5.3/ |
| click | 8.5.1 | BSD-3-Clause | https://pypi.org/project/click/8.5.1/ |
| cloudpickle | 3.1.3 | BSD-3-Clause | https://pypi.org/project/cloudpickle/3.1.3/ |
| colorama | 0.4.6 | BSD License | https://pypi.org/project/colorama/0.4.6/ |
| decorator | 5.3.2 | BSD-2-Clause | https://pypi.org/project/decorator/5.3.2/ |
| idna | 3.22 | BSD-3-Clause | https://pypi.org/project/idna/3.22/ |
| joblib | 1.6.0 | BSD-3-Clause | https://pypi.org/project/joblib/1.6.0/ |
| lazy-loader | 0.6 | BSD-3-Clause | https://pypi.org/project/lazy-loader/0.6/ |
| librosa | 0.11.0 | ISC | https://pypi.org/project/librosa/0.11.0/ |
| llvmlite | 0.50.0 | BSD-2-Clause and third-party LLVM notices | https://pypi.org/project/llvmlite/0.50.0/ |
| msgpack | 1.2.4 | Apache-2.0 | https://pypi.org/project/msgpack/1.2.4/ |
| narwhals | 2.31.0 | MIT | https://pypi.org/project/narwhals/2.31.0/ |
| numba | 0.68.1 | BSD | https://pypi.org/project/numba/0.68.1/ |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://pypi.org/project/numpy/2.4.6/ |
| opencv-python | 5.1.0.95 | Apache 2.0 | https://pypi.org/project/opencv-python/5.1.0.95/ |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://pypi.org/project/packaging/26.4/ |
| platformdirs | 4.16.0 | MIT | https://pypi.org/project/platformdirs/4.16.0/ |
| pooch | 1.9.0 | BSD-3-Clause | https://pypi.org/project/pooch/1.9.0/ |
| pycparser | 3.12 | BSD-3-Clause | https://pypi.org/project/pycparser/3.12/ |
| PySide6_Addons | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pypi.org/project/PySide6_Addons/6.12.1/ |
| PySide6_Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pypi.org/project/PySide6_Essentials/6.12.1/ |
| requests | 2.34.2 | Apache-2.0 | https://pypi.org/project/requests/2.34.2/ |
| scenedetect | 0.7.4 | BSD-3-Clause | https://pypi.org/project/scenedetect/0.7.4/ |
| scikit-learn | 1.9.1 | BSD-3-Clause | https://pypi.org/project/scikit-learn/1.9.1/ |
| scipy | 1.17.1 | BSD-3-Clause plus bundled library terms | https://pypi.org/project/scipy/1.17.1/ |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pypi.org/project/shiboken6/6.12.1/ |
| soundfile | 0.14.0 | BSD 3-Clause License | https://pypi.org/project/soundfile/0.14.0/ |
| soxr | 1.2.0 | LGPL-2.1-or-later | https://pypi.org/project/soxr/1.2.0/ |
| threadpoolctl | 3.8.0 | BSD-3-Clause | https://pypi.org/project/threadpoolctl/3.8.0/ |
| tqdm | 4.70.2 | MPL-2.0 AND MIT | https://pypi.org/project/tqdm/4.70.2/ |
| typing_extensions | 4.16.0 | PSF-2.0 | https://pypi.org/project/typing_extensions/4.16.0/ |
| urllib3 | 2.8.1 | MIT | https://pypi.org/project/urllib3/2.8.1/ |

The shipped Windows CFFI declarations in _soundfile.py are unchanged from the SoundFile 0.14.0 Windows x64 wheel (BSD 3-Clause, see licenses/SoundFile.txt). The separate platform-neutral wrapper supplies soundfile.py only for the interface. Its non-Windows declarations are skipped. No upstream SoundFile wheel DLL is installed.
