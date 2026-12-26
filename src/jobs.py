"""Bounded in-memory render queue. Only successful jobs leave the pending list."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event,Lock,Thread
from pathlib import Path
from dataclasses import replace
import time
import re
from .renderer import render_edit_plan
from .hardware import ram,gpu


class Stop:
    def __init__(self,parent):
        self.parent,self.local=parent,Event()

    def is_set(self):
        return self.parent.is_set() or self.local.is_set()


class Monitor:
    def __init__(self):
        self.states={}
        self.limit=1
        self.resources=''
        self.lock=Lock()

    def cancel(self,path):
        with self.lock:
            if path in self.states:self.states[path]["stop"].local.set()

    def lines(self):
        with self.lock:
            return {key:row["text"] for key,row in self.states.items()}

    def execute(self,jobs,progress,log,event):
        todo=list(jobs)
        free=ram()[1]
        concurrent=self.limit==2 and free and free>2048 and len(todo)>1 and free>min(8192,2*max(c.ram_mb for _,c in todo))
        # Shared cache eviction is serialized. Concurrent jobs bypass that cache in Studio.
        n=2 if concurrent else 1
        results=[]
        failures=[]
        with self.lock:
            for _,cfg in todo:
                self.states[cfg.output_path]=dict(text="Waiting",stop=Stop(event),fraction=0.)
        def one(job):
            plan,cfg=job
            key=cfg.output_path
            row=self.states[key]
            start=time.monotonic()
            encoder=""
            speed=""
            def stage(msg,f):
                nonlocal speed
                elapsed=time.monotonic()-start
                match=re.search(r"· ([0-9.]+) s of picture",msg)
                if match:speed=f"{float(match[1])/max(.001,elapsed):.2f}× picture"
                msg=" · ".join(x for x in (msg,encoder,speed) if x)
                with self.lock:
                    row.update(fraction=f,text=f"{msg} · {elapsed:.1f}s")
                    if f==1:row["text"]+=f" · {plan.music_duration/max(.001,elapsed):.2f}×"
                    done=sum(self.states[c.output_path]["fraction"] for _,c in todo)
                progress(f"{Path(key).name} · {msg}",done/len(todo))
            def detail(line):
                nonlocal encoder
                found=re.search(r"h264_nvenc|hevc_nvenc|av1_nvenc|libx264|libx265|libsvtav1",line)
                if found:encoder=found[0]
                log(f"{Path(key).name} · {line}")
            try:
                if n>1:cfg=replace(cfg,cache_dir="")
                path,enc=render_edit_plan(plan,cfg,stage,detail,row["stop"])
                elapsed=max(.001,time.monotonic()-start)
                with self.lock:
                    row["text"]=f"Complete · {enc} · {elapsed:.1f}s · {plan.music_duration/elapsed:.2f}×"
                    jobs.remove(job)
                    results.append((path,enc))
                detail("Verified "+path)
            except Exception as exc:
                msg="Cancelled" if row["stop"].is_set() else "Failed: "+str(exc)
                with self.lock:
                    row["text"]=msg
                    failures.append(msg)
                detail(msg)
        stop=Event()
        def sample():
            while not stop.wait(2):
                info=gpu() if any(c.use_gpu and c.processing!="CPU" for _,c in todo) else {}
                current=ram()[1]
                metrics=[]
                if current is not None:metrics.append(f"Available RAM {current} MiB")
                if info.get("free_MiB") is not None:metrics.append(f"Free VRAM {info['free_MiB']} MiB")
                if info.get("load_percent") is not None:metrics.append(f"GPU {info['load_percent']}%")
                if not stop.is_set():self.resources=" · ".join(metrics)
        watcher=Thread(target=sample,daemon=True)
        watcher.start()
        try:
            with ThreadPoolExecutor(max_workers=n) as pool:
                list(pool.map(one,todo))
        finally:
            stop.set()
            watcher.join(timeout=.4)
            self.resources=""
        if failures:raise RuntimeError(f"{len(failures)} jobs pending. Retry from Export queue. {failures[0]}")
        return results[-1]

