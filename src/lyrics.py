"""Local timestamp files, parsed as plain text and burned in by FFmpeg/libass."""
from pathlib import Path
import re


def stamp(s):
    parts = s.replace(",",".").split(":")
    return round(sum(float(v)*60**i for i,v in enumerate(reversed(parts))),3)


def parse(path):
    from .output import local
    file = local(path)
    raw = file.read_text(encoding="utf-8-sig").replace("\r","")
    cues=[]
    if file.suffix.lower()==".srt":
        for block in re.split(r"\n\s*\n",raw.strip()):
            rows=block.splitlines()
            for i,line in enumerate(rows):
                if "-->" in line:
                    a,b=line.split("-->",1)
                    text="\n".join(rows[i+1:]).strip()
                    cues.append((stamp(a.strip()),stamp(b.strip().split()[0]),text))
                    break
    else:
        offset=re.search(r"\[offset:([+-]?\d+)\]",raw,re.I)
        delta=int(offset[1])/1000 if offset else 0.
        tag=r"\[(\d+:\d+(?:[.:]\d+)?)\]"
        events=[]
        for row in raw.splitlines():
            text=re.sub(tag,"",row).strip()
            for token in re.findall(tag,row):
                if token.count(":")==2:
                    token=".".join(token.rsplit(":",1))
                events.append((max(0,round(stamp(token)+delta,3)),text))
        events.sort()
        for i,(t,text) in enumerate(events):
            cues.append((t,events[i+1][0] if i+1<len(events) else t+5,text))
    cues=tuple(sorted((a,b,t) for a,b,t in cues if t and 0<=a<b))
    if not cues:
        raise ValueError("No valid timestamps. Use a UTF-8 LRC or SRT file.")
    return cues


def ass_time(t):
    cs = round(t*100)
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"


def subtitles(plan,folder,w,h):
    if not plan.lyrics or not plan.subtitle_style:
        return ""
    font,size,color,position,animation = plan.subtitle_style
    font = font.replace(","," ").replace("\n"," ")
    bgr = bytes.fromhex(color.lstrip("#"))[::-1].hex()
    align = {"Top":8,"Middle":5,"Bottom":2}[position]
    width = round(720*w/h)
    lines = ["[Script Info]","ScriptType: v4.00+",f"PlayResX: {width}","PlayResY: 720",
        "ScaledBorderAndShadow: yes","[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        f"Style: Lyric,{font},{size},&H00{bgr},&H00FFFFFF,&H00161616,&H80000000,0,0,0,0,100,100,0,0,1,2,1,{align},24,24,54,1",
        "[Events]","Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"]
    for start,end,text in plan.lyrics:
        if start>=plan.music_duration:
            continue
        fade=min(220,int((end-start)*300))
        effect={"None":"","Fade":r"{\fad(%d,%d)}"%(fade,fade),
                "Rise":r"{\fad(%d,%d)\fscx90\fscy90\t(0,%d,\fscx100\fscy100)}"%(fade,fade,fade)}[animation]
        safe=text.replace("{","(").replace("}",")").replace("\\","/").replace("\n",r"\N")
        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Lyric,,0,0,0,,{effect}{safe}")
    path=Path(folder)/"lyrics.ass"
    path.write_text("\n".join(lines)+"\n",encoding="utf-8-sig")
    escaped=path.as_posix().replace(":","\\:").replace("'","'\\''")
    return f"ass=filename='{escaped}'"
