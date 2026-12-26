"""Runtime binary checks. Hardware encoding and CPU processing are separate."""
import shutil
import subprocess
import re
from functools import lru_cache


@lru_cache(maxsize=2)
def capabilities(executable):
    result=subprocess.run([executable,"-hide_banner","-filters"],capture_output=True,text=True,
                          errors="replace",timeout=10,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if result.returncode:
        raise RuntimeError("Cannot inspect FFmpeg filters. Check the installed build.")
    return set(re.findall(r"^\s*[.A-Z]{2,4}\s+(\w+)\s",result.stdout,re.M))


def require_tools():
    for tool in ("ffmpeg","ffprobe"):
        if not shutil.which(tool):
            raise RuntimeError(f"{tool} is missing from PATH. Install the local FFmpeg tools.")
    missing={"xfade","fps","scale","trim","format","setpts"}-capabilities(shutil.which("ffmpeg"))
    if missing:
        raise RuntimeError("Missing FFmpeg filters: "+", ".join(sorted(missing)))
