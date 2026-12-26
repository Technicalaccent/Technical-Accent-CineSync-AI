"""Sequential enhancement jobs and a short visual comparison."""
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from .enhance import Settings,enhance
from .renderer import _run_ffmpeg
from .performance import cancelled
from .output import local


@dataclass
class Job:
    source:str
    output:str
    settings:Settings
    start:float=0.
    length:float|None=None
    state:str="Waiting"


class Batch:
    def __init__(self,registry,cache):
        self.registry,self.cache=registry,cache
        self.jobs=[]
        self.pause=Event()

    def add(self,job):
        others={local(j.output) for j in self.jobs}
        dest=local(job.output)
        if dest.exists() or dest in others or dest==local(job.source):
            raise ValueError("Choose a unique new output name.")
        self.jobs.append(job)

    def run(self,progress_cb,log_cb,cancel_event):
        pending=[j for j in self.jobs if j.state!="Complete"]
        output=[]
        for i,job in enumerate(pending):
            cancelled(cancel_event)
            job.state="Running"
            def detail(message,fraction):
                progress_cb(f"Job {i+1}/{len(pending)} · {message}",(i+fraction)/len(pending))
            try:
                result=enhance(job.source,job.output,job.settings,self.registry,self.cache,
                               detail,log_cb,cancel_event,job.start,job.length)
                job.state="Complete"
                output.append(result)
            except Exception as exc:
                job.state="Cancelled" if cancel_event.is_set() else "Failed"
                log_cb(f"{Path(job.source).name} · {job.state} · {exc}")
                if cancel_event.is_set():raise
            if self.pause.is_set():break
        return output


def compare(job,dest,cancel,log):
    # Draw the same moment on both halves, with slow playback matched on the left.
    v="[0:v]setpts="+str(job.settings.slow)+"*(PTS-STARTPTS),scale=960:540:force_original_aspect_ratio=decrease,"
    v+="pad=960:540:(ow-iw)/2:(oh-ih)/2,setsar=1,crop=480:540:0:0[l];"
    v+="[1:v]scale=960:540:force_original_aspect_ratio=decrease,pad=960:540:(ow-iw)/2:(oh-ih)/2,setsar=1,crop=480:540:480:0[r];"
    v+="[l][r]hstack=inputs=2:shortest=1[v]"
    cmd=["ffmpeg","-nostdin","-n","-v","error","-ss",str(job.start),"-t",str(job.length),
         "-protocol_whitelist","file","-i",job.source,"-protocol_whitelist","file","-i",job.output,
         "-filter_complex",v,"-map","[v]","-map","1:a?","-c:v","libx264","-preset","veryfast",
         "-pix_fmt","yuv420p","-c:a","copy",str(dest)]
    if Path(dest).exists():raise FileExistsError(dest)
    try:
        if _run_ffmpeg(cmd,cancel,log)[0]:raise RuntimeError("Split comparison failed. See activity log.")
    except Exception:
        Path(dest).unlink(missing_ok=True)
        raise
    return str(dest)
