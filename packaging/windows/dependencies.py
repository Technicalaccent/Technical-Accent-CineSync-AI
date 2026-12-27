"""Opt-in local dependency installation. Never invoked by the editor."""
import hashlib,json,os,shutil,sys,urllib.request,zipfile
from pathlib import Path
root=Path(__file__).resolve().parent
stage=Path(sys.executable).resolve().parents[1]
if stage.parent!=root or not stage.name.startswith("install-"):
    raise RuntimeError("Run Install dependencies.cmd from the application folder")
lib=stage/"python/Lib/site-packages"
def put(z,n,d):
    if not d.resolve().is_relative_to(stage):raise ValueError(n)
    d.parent.mkdir(parents=True,exist_ok=True)
    if d.exists() and d.read_bytes()==z.read(n):return
    mode="wb" if n=="PySide6/__init__.py" else "xb"
    with z.open(n) as src,d.open(mode) as dst:shutil.copyfileobj(src,dst)
for filename,(url,pin) in json.loads((root/"downloads.json").read_text()).items():
    print("Verifying",filename,flush=True)
    f=stage/filename
    if len(sys.argv)==2:
        shutil.copyfile(Path(sys.argv[1])/filename,f)
    else:
        with urllib.request.urlopen(url,timeout=120) as response,f.open("xb") as dst:
            shutil.copyfileobj(response,dst)
    with f.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest()!=pin:raise ValueError("Unverified download "+filename)
    with zipfile.ZipFile(f) as z:
        for n in z.namelist():
            if n.endswith("/"):continue
            p=Path(n)
            if p.is_absolute() or ".." in p.parts or ":" in n:raise ValueError(n)
            if filename=="ffmpeg.zip":
                if p.name in ("ffmpeg.exe","ffprobe.exe","LICENSE","README.txt"):put(z,n,stage/"bin"/p.name)
                continue
            if ".data/" in n:
                if p.parts[1] not in ("purelib","platlib"):continue
                p=Path(*p.parts[2:])
            if n=="_soundfile.py" or "tests" in p.parts or "__pycache__" in p.parts:continue
            if n.startswith("PySide6/") and not (len(p.parts)==2 and (p.suffix==".py" or p.stem in ("QtNetwork","QtCore","QtGui","QtWidgets","QtMultimedia","QtMultimediaWidgets") or p.suffix==".dll" and (not p.name.startswith("Qt6") or p.stem[3:] in ("Core","Gui","Widgets","Network","Multimedia","MultimediaWidgets","OpenGL","OpenGLWidgets","Svg","Concurrent","Xml","Core5Compat"))) or n.startswith(("PySide6/plugins/platforms/","PySide6/plugins/multimedia/","PySide6/plugins/imageformats/","PySide6/plugins/styles/","PySide6/plugins/iconengines/","PySide6/support/","PySide6/plugins/generic/"))):continue
            put(z,n,lib/p)
    f.unlink()
if not (stage/"bin/ffprobe.exe").is_file():raise RuntimeError("FFmpeg extraction failed")
(stage/"python/python311._pth").write_text(".\nLib\nDLLs\nLib/site-packages\n..\\..\n",encoding="ascii")
print("Downloads verified")



