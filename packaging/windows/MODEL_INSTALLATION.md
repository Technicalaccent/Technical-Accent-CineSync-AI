# Optional models Â· Technical Accent - CineSync AI

The editor runs without models. No models, runtime packages or installer executables are included. No automatic downloads. Choose a trusted local environment. Read [model terms](MODEL_LICENSES.md) and [security guidance](SECURITY.md) before installing anything.

## PyTorch upscaling and interpolation

1. Launch the editor once. For optional package downloads only, use a separate clean Python 3.11 x64 with pip. Run the commands below from %LOCALAPPDATA%/Technical Accent/CineSync AI v2. Review the official [PyTorch installation options](https://pytorch.org/get-started/locally/) for your operating system and driver. This adapter accepts PyTorch 2.14.1. A configuration with the CUDA 13.0 runtime was tested. Do not assume every driver or accelerator is compatible.
2. For a fresh, private installation only, the following optional commands in PowerShell download **packages only**. Skip them if packages are already configured. The optional environment is outside the core lock. Independently review the packages and hashes before installation.

~~~powershell
$python = "python.exe"
& $python -I -m pip install --only-binary=:all: --target .cache/support81 filelock==4.7.0 fsspec==2026.9.0 sympy==1.14.0 networkx==3.6.1 jinja2==3.1.6 mpmath==1.3.0 MarkupSafe==3.0.4
& $python -I -m pip install --only-binary=:all: --target .cache/torch81 --no-deps --index-url https://download.pytorch.org/whl/cu130 torch==2.14.1+cu130
~~~

3. Obtain only releases you have permission to use. Make the folder `.cache/weights71` and place the chosen files there under these exact names. Do not run programs packaged with weights.

| Official release asset | Local name |
|---|---|
| [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0) realesr-general-x4v3.pth | general.pth |
| Same release, realesr-animevideov3.pth | anime.pth |
| [RIFE Windows archive](https://github.com/nihui/rife-ncnn-vulkan/releases/tag/20221029), only rife-v4.6/flownet.bin | rife.bin |

4. Run `local-2\python\python.exe -I -B desktop.py --register-models` from the extracted application directory. One recognized file is sufficient. Registration checks SHA-256 pins from src/learned.py. A mismatch stops the operation. Do not change the pins to accept unknown files.
5. Start the editor, check Model Manager, then run a short comparison in AI Enhance. Review the actual device and forward count in the job log. A cache hit does not prove a new forward. CPU retry still requires the trained model. Removing a registration keeps the original file.

## Optional face restoration

Disabled by default. The GFPGAN path requires Windows face detection, compatible GFPGAN architecture support, torchvision and additional dependencies. The previously tested face stack has unresolved BasicSR and Pillow advisories. No face runtime is included or recommended for installation in this release. Keep this feature off unless your environment has been independently reviewed. For an already reviewed compatible environment the registered file is GFPGANv1.4.pth from the [maintainer release](https://github.com/TencentARC/GFPGAN/releases/tag/v1.3.0), named face.pth. Review any generated detail against the original.

## Local ONNX graphs

Model Manager can register a trusted folder containing model.onnx and model.json. The JSON slot must match a listed model name. Supply version, license, SHA-256 and, for a midpoint model, both input names. The registration trial checks the tensor contract. It cannot establish provenance or quality. Use self-contained graphs only. Never copy an unfamiliar cache into the application.

