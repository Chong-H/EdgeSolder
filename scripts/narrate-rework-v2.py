"""New MuJoCo rework narration; copy the supplied video unchanged and add speech.

Prepare trial speech before timestamps arrive:
  python scripts/narrate-rework-v2.py --prepare-only
After setting the current MuJoCo plan's start/end media times:
  python scripts/narrate-rework-v2.py --source <silent-video.mp4>

No old browser-version measurements, slides, or burned-in subtitles are used.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import wave

ROOT = Path(__file__).resolve().parent.parent
AUDIO = ROOT / 'scratch' / 'rework-v2' / 'audio'

def command(args: list[str]) -> str:
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True, encoding='utf-8', errors='replace', cwd=ROOT)
    if p.returncode:
        raise RuntimeError(p.stderr[-8000:] or p.stdout[-8000:])
    return p.stdout

def load(path: Path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()

def probe(path: Path):
    return json.loads(command(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))

def wav_duration(path: Path) -> float:
    with wave.open(str(path),'rb') as w:
        return w.getnframes() / w.getframerate()

def srt_time(t: float) -> str:
    ms = round(t*1000)
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', type=Path)
    ap.add_argument('--plan', type=Path, default=ROOT/'scripts'/'narrate-rework-v2.json')
    ap.add_argument('--output', type=Path, default=ROOT/'deliverables'/'EdgeSolder_返修全过程_中文解说_v2.mp4')
    ap.add_argument('--prepare-only', action='store_true')
    ap.add_argument('--align-only', action='store_true', help='Fit speech to provided media times without opening or muxing a video')
    ap.add_argument('--duration', type=float, help='Known new-video duration for --align-only')
    ap.add_argument('--reuse-audio', action='store_true')
    ap.add_argument('--max-tempo', type=float, default=1.3)
    args = ap.parse_args()
    plan = load(args.plan)
    AUDIO.mkdir(parents=True,exist_ok=True)
    raw_manifest = AUDIO/'narration-raw.json'
    if not args.reuse_audio or not raw_manifest.exists():
        print(command(['powershell.exe','-ExecutionPolicy','Bypass','-File',str(ROOT/'scripts'/'narrate-rework-v2.ps1'),
                       '-PlanPath',str(args.plan.resolve()),'-AudioDir',str(AUDIO)]),flush=True)
    raw = load(raw_manifest)
    # Timing edits do not require re-synthesis; text and selected voice must match.
    assert raw['voice'] == plan['voice'] and raw['rate'] == plan['rate']
    raw_by_id = {s['id']:s for s in raw['segments']}
    trials=[]
    for segment in plan['segments']:
        speech=raw_by_id[segment['id']]
        assert ''.join(p['text'] for p in speech['parts']) == segment['text']
        duration=sum(wav_duration(AUDIO/p['file']) for p in speech['parts'])
        trials.append({'step':segment['step'],'id':segment['id'],'rawSpeechS':duration,'text':segment['text']})
    (AUDIO/'trial-durations.json').write_text(json.dumps(trials,ensure_ascii=False,indent=2),encoding='utf-8')
    for t in trials:
        print(f"step {t['step']:02} raw speech {t['rawSpeechS']:.3f}s",flush=True)
    if args.prepare_only:
        return
    if not args.source and not (args.align_only and args.duration):
        raise ValueError('--source must name the new silent MuJoCo video')
    if not args.align_only and plan.get('status') != 'timings_confirmed':
        raise ValueError('Use the current MuJoCo media timestamps and set plan.status=timings_confirmed')
    source = args.source.resolve() if args.source else None
    source_duration = args.duration if args.align_only else float(probe(source)['format']['duration'])
    audio = bytearray(round(source_duration*24000)*2)
    captions=[]
    aligned=[]
    previous_end=0.0
    for segment in plan['segments']:
        start,end=float(segment['start']),float(segment['end'])
        if not (start>=previous_end-.001 and end>start and end<=source_duration+.034):
            raise ValueError(f"Invalid or overlapping new timestamps: {segment['id']} {start}-{end}")
        previous_end=end
        speech=raw_by_id[segment['id']]
        merged=AUDIO/f"{int(segment['step']):02}-{segment['id']}-raw.wav"
        parts=[]
        with wave.open(str(merged),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000)
            for part in speech['parts']:
                path=AUDIO/part['file']
                with wave.open(str(path),'rb') as src:
                    assert src.getnchannels()==1 and src.getframerate()==24000 and src.getsampwidth()==2
                    d=src.getnframes()/24000
                    parts.append({**part,'duration':d})
                    w.writeframes(src.readframes(src.getnframes()))
        raw_seconds=sum(p['duration'] for p in parts)
        lead=min(.10,(end-start)*.025)
        room=end-start-lead-.08
        tempo=max(1.0,raw_seconds/room)
        if tempo>args.max_tempo:
            raise ValueError(f"Step {segment['step']} needs shorter copy: {raw_seconds:.2f}s speech, {room:.2f}s room, {tempo:.2f}x tempo")
        fitted=AUDIO/f"{int(segment['step']):02}-{segment['id']}-aligned.wav"
        command(['ffmpeg','-y','-v','error','-i',str(merged),'-af',f'atempo={tempo:.10f}',
                 '-ar','24000','-ac','1','-c:a','pcm_s16le',str(fitted)])
        with wave.open(str(fitted),'rb') as w:
            data=w.readframes(w.getnframes())
            actual_seconds=w.getnframes()/24000
        if actual_seconds>room+.045:
            raise ValueError(f"Aligned speech does not fit {segment['id']}")
        offset=round((start+lead)*24000)*2
        if offset+len(data)>len(audio):
            raise ValueError('Speech exceeds the video duration')
        audio[offset:offset+len(data)]=data
        cursor=start+lead
        scale=actual_seconds/raw_seconds
        for part in parts:
            stop=cursor+part['duration']*scale
            captions.append({'start':cursor,'end':stop,'text':part['text']})
            cursor=stop
        aligned.append({'step':segment['step'],'stepRange':segment.get('stepRange',[segment['step']]),'title':segment['title'],'start':start,'end':end,
                        'speechStart':start+lead,'speechEnd':start+lead+actual_seconds,
                        'rawSpeechS':raw_seconds,'fittedSpeechS':actual_seconds,'tempo':tempo,'text':segment['text']})
    whole=AUDIO/'narration-aligned.wav'
    with wave.open(str(whole),'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(audio)
    if args.align_only:
        (AUDIO/'aligned-segments.json').write_text(json.dumps(aligned,ensure_ascii=False,indent=2),encoding='utf-8')
        (AUDIO/'narration-aligned.srt').write_text('\n\n'.join(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}" for i,c in enumerate(captions,1))+'\n',encoding='utf-8-sig')
        print(f'Prepared aligned narration only: {whole}, {source_duration:.6f}s',flush=True)
        return
    output=args.output.resolve()
    if source==output:
        raise ValueError('The source video must remain unchanged')
    output.parent.mkdir(parents=True,exist_ok=True)
    command(['ffmpeg','-y','-v','error','-i',str(source),'-i',str(whole),'-map','0:v:0','-map','1:a:0',
             '-c:v','copy','-af','loudnorm=I=-16:TP=-1.5:LRA=9','-c:a','aac','-b:a','160k','-ar','48000',
             '-t',str(source_duration),'-movflags','+faststart',str(output)])
    subtitle=output.with_suffix('.srt')
    subtitle.write_text('\n\n'.join(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}" for i,c in enumerate(captions,1))+'\n',encoding='utf-8-sig')
    source_video_hash=command(['ffmpeg','-v','error','-i',str(source),'-map','0:v:0','-c','copy','-f','hash','-hash','sha256','-']).strip()
    output_video_hash=command(['ffmpeg','-v','error','-i',str(output),'-map','0:v:0','-c','copy','-f','hash','-hash','sha256','-']).strip()
    assert source_video_hash==output_video_hash, 'The compressed picture stream changed'
    command(['ffmpeg','-v','error','-i',str(output),'-f','null','-'])
    info=probe(output)
    covered_steps=sorted({n for segment in plan['segments'] for n in segment.get('stepRange',[segment['step']])})
    result={'version':2,'source':str(source),'sourceSha256':sha(source),'sourceDurationS':source_duration,
            'output':str(output),'outputSha256':sha(output),'outputDurationS':float(info['format']['duration']),
            'voice':raw['voice'],'pictureStreamCopiedUnchanged':True,'pictureStreamHash':source_video_hash,
            'externalSubtitlesOnly':True,'noOldBrowserDataUsed':True,'fullDecodePassed':True,
            'coveredSteps':covered_steps,'planSha256':sha(args.plan),
            'segments':aligned,'streams':[{k:s.get(k) for k in ('codec_type','codec_name','width','height','r_frame_rate','sample_rate','channels')} for s in info['streams']]}
    record=output.with_suffix('.json')
    record.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'file':str(output),'durationS':result['outputDurationS'],'sha256':result['outputSha256'],'unchangedPictureStream':True},ensure_ascii=True),flush=True)

if __name__=='__main__':
    main()
