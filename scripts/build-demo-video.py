"""Assemble the reviewed deck, system narration, and ordinary-browser simulation recording.

Inputs remain editable in scripts/presentation-content.json. Captures and render artifacts
live in scratch/. This produces a clearly identified 1080p30 review cut, not a 60 fps master.
"""
from __future__ import annotations
import json
import math
from pathlib import Path
import subprocess
import wave
import hashlib
import sys

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "scratch" / "video-build"
OUT = ROOT / "deliverables"
FONT = "Microsoft YaHei"
FPS = 30

def run(args: list[str]):
    p = subprocess.run(args, cwd=ROOT, text=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
    if p.returncode:
        raise RuntimeError(p.stderr[-7000:])

def duration(file: Path) -> float:
    p = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                "format=duration", "-of", "json", str(file)], text=True)
    return float(json.loads(p)["format"]["duration"])

def ts(t: float) -> str:
    cs = round(t * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"

def srt_ts(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"

def wrap(text: str) -> str:
    text = text.replace("{", "（").replace("}", "）")
    if len(text) <= 26:
        return text
    mid = len(text) // 2
    choices = [i + 1 for i, c in enumerate(text) if c in "，。；：、 " and abs(i - mid) < 8]
    n = min(choices, key=lambda x: abs(x - mid)) if choices else mid
    return text[:n] + r"\N" + text[n:]

def ass_file(file: Path, captions: list[dict], label: str = ""):
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,{FONT},28,&H00FFFFFF,&H000000FF,&H00101820,&H8F101820,0,0,0,0,100,100,0,0,1,1.8,0.6,2,140,140,12,1
Style: Label,{FONT},18,&H0066D9F5,&H000000FF,&H00101820,&H8F101820,0,0,0,0,100,100,0,0,1,1.5,0.5,7,100,100,978,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    lines = [header]
    for c in captions:
        lines.append(f"Dialogue: 0,{ts(c['start'])},{ts(c['end'])},Default,,0,0,0,,{wrap(c['text'])}\n")
    if label:
        lines.append(f"Dialogue: 1,0:00:00.00,0:20:00.00,Label,,0,0,0,,{label}\n")
    file.write_text("".join(lines), encoding="utf-8-sig")

def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(exist_ok=True)
    slides = json.loads((ROOT / "scripts" / "presentation-content.json").read_text(encoding="utf-8-sig"))["slides"]
    captions_all = []
    segments = []
    timeline = []
    cursor = 0.0
    sim = BUILD / "simulation-edge.mp4"
    if not sim.exists():
        raise FileNotFoundError("Run record-simulation.cjs after the simulation has passed review")
    sim_duration = duration(sim)
    for n, slide in enumerate(slides, 1):
        image = ROOT / "scratch" / "presentation-build" / f"slide-{n:02}.png"
        if not image.exists():
            raise FileNotFoundError(image)
        manifest = json.loads((BUILD / "audio" / f"slide-{n:02}.json").read_text(encoding="utf-8-sig"))
        wavout = BUILD / f"slide-{n:02}.wav"
        caps = []
        local_cursor = .65
        with wave.open(str(wavout), "wb") as dst:
            dst.setnchannels(1)
            dst.setsampwidth(2)
            dst.setframerate(24000)
            for seg in manifest["segments"]:
                with wave.open(str(BUILD / "audio" / seg["file"]), "rb") as src:
                    assert src.getframerate() == 24000 and src.getnchannels() == 1
                    d = src.getnframes() / src.getframerate()
                    dst.writeframes(src.readframes(src.getnframes()))
                caps.append({"start": local_cursor, "end": local_cursor + d, "text": seg["text"]})
                local_cursor += d
        length = math.ceil((local_cursor + 1.1) * FPS) / FPS
        if n == 5:
            length = max(length, 52.0)
        length = round(length * FPS) / FPS
        ass = BUILD / f"slide-{n:02}.ass"
        label = "EdgeSolder 概念演示  /  1080p30 初剪" if n == 1 else ""
        if n == 5:
            label = "仿真程序运行录像  /  按工序变速剪辑  /  简化物理模型"
        ass_file(ass, caps, label)
        subfilter = ass.relative_to(ROOT).as_posix()
        fit = "scale=1728:972:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:0:color=0x09131f,setsar=1"
        args = ["ffmpeg", "-y", "-hide_banner", "-loop", "1", "-framerate", str(FPS), "-i", str(image)]
        if n == 5:
            # Match operation boundaries to the narration; the raw continuous recording
            # remains a separate deliverable. Clip positions use the verified phase times
            # and the ordinary player's requested 2x simulation clock.
            verified = json.loads((ROOT/'deliverables'/'verification'/'edge-seed42.json').read_text(encoding='utf-8'))
            phase = {p['step']:p['t']/2+.07 for p in verified['phaseTimes']}
            cuts = [
                (phase[1],phase[3],3,caps[1]['start']),
                (phase[3],phase[4],caps[1]['start'],caps[2]['start']),
                (phase[4],phase[5],caps[2]['start'],caps[2]['start']+2.7),
                (phase[5],phase[6],caps[2]['start']+2.7,caps[3]['start']),
                (phase[6],phase[7],caps[3]['start'],caps[3]['start']+2.5),
                (phase[7],phase[8],caps[3]['start']+2.5,caps[4]['start']),
                (phase[8],phase[9],caps[4]['start'],caps[4]['end']-1.65),
                (phase[9],min(phase[10],sim_duration),caps[4]['end']-1.65,caps[5]['start'])
            ]
            filt=f"[0:v]split=2[s0][s9];[s0]{fit},trim=duration=3,setpts=PTS-STARTPTS[v0];"
            for i,(a,b,start,end) in enumerate(cuts,1):
                args += ['-ss',str(a),'-t',str(b-a),'-i',str(sim)]
                filt += f"[{i}:v]setpts={(end-start)/(b-a):.12f}*(PTS-STARTPTS),fps={FPS},{fit},trim=duration={end-start}[v{i}];"
            args += ['-i',str(wavout)]
            filt += f"[s9]{fit},trim=duration={length-caps[5]['start']},setpts=PTS-STARTPTS[v9];"
            filt += ''.join(f'[v{i}]' for i in range(10))+'concat=n=10:v=1:a=0'
            audioidx = 9
        else:
            args += ["-i", str(wavout)]
            filt = f"[0:v]{fit}"
            audioidx = 1
        filt += f",subtitles={subfilter},fade=t=in:st=0:d=0.25,fade=t=out:st={length-.3:.6f}:d=0.3,format=yuv420p[v];[{audioidx}:a]adelay=650,apad,atrim=duration={length}[a]"
        target = BUILD / f"segment-{n:02}.mp4"
        args += ["-filter_complex", filt, "-map", "[v]", "-map", "[a]", "-t", str(length), "-r", str(FPS),
                 "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", str(target)]
        print(f"Encoding slide {n}, {length:.2f} s", flush=True)
        if '--reuse-static' not in sys.argv or n == 5 or not target.exists():
            run(args)
        segments.append(target)
        timeline.append({"slide": n, "title": slide["title"], "startS": cursor, "durationS": length})
        captions_all.extend([{**c, "start": c["start"] + cursor, "end": c["end"] + cursor} for c in caps])
        cursor += length
    concat = BUILD / "segments.ffconcat"
    concat.write_text("\n".join("file '" + p.name + "'" for p in segments), encoding="utf-8")
    target = OUT / "EdgeSolder_Demo_初剪_1080p30.mp4"
    print("Joining final review cut", flush=True)
    run(["ffmpeg", "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", str(concat), "-c:v", "copy", "-af",
         "loudnorm=I=-16:TP=-1.5:LRA=9", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(target)])
    srt = OUT / "EdgeSolder_Demo_字幕.srt"
    srt.write_text("\n\n".join(f"{i}\n{srt_ts(c['start'])} --> {srt_ts(c['end'])}\n{wrap(c['text']).replace(chr(92)+'N',chr(10))}" for i,c in enumerate(captions_all,1)) + "\n", encoding="utf-8-sig")
    metadata = {"file": str(target), "voice": "Microsoft Huihui Desktop", "kind": "review cut", "encodedFps": FPS,
                "width":1920,"height":1080,"durationS":duration(target), "simulationSource":str(sim), "timeline":timeline,
                "disclosure":"System TTS narration. Ordinary-browser simulation footage, edited for pacing. Simplified, uncalibrated model; VLM/RAG/AOI are illustrative."}
    metadata['sha256'] = hashlib.sha256(target.read_bytes()).hexdigest()
    metadata['simulationCapture'] = json.loads((BUILD / 'capture-edge.json').read_text(encoding='utf-8'))
    metadata['scriptSha256'] = hashlib.sha256((ROOT / 'scripts' / 'presentation-content.json').read_bytes()).hexdigest()
    (BUILD / "video-manifest.json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2), encoding="utf-8")
    print(json.dumps(metadata, ensure_ascii=False, indent=2), flush=True)

if __name__ == "__main__":
    main()
