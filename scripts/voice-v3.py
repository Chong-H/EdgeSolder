"""Continuous-cue Chinese SAPI narration with absolute-timestamp alignment.

Trial arbitrary files without rendering or touching the master:
  python scripts/voice-v3.py --cues <array.json> --prepare-only --work <trial-folder>
Compare installed voices on a supplied sentence:
  python scripts/voice-v3.py --trial-text "..."
Final production (only after the owning agent freezes cues and master):
  python scripts/voice-v3.py --cues scratch/rework-v3/cues.json --source scratch/rework-v3/master.mp4

Default: one global voice/rate, with at most 12% local speed adjustment. Picture packets
are copied unchanged; subtitles remain external. Optional `spoken` overrides pronunciation
only; `text` stays the authoritative displayed caption.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
import wave

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WORK = ROOT/'scratch'/'rework-v3'/'voice'

def run(args: list[str]) -> str:
    p=subprocess.run(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                     text=True,encoding='utf-8',errors='replace')
    if p.returncode:
        raise RuntimeError(p.stderr[-9000:] or p.stdout[-9000:])
    return p.stdout

def load(path: Path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def save(path: Path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def sha(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def probe(path: Path):
    return json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))

def wav_info(path: Path):
    with wave.open(str(path),'rb') as w:
        return {'duration':w.getnframes()/w.getframerate(),'rate':w.getframerate(),
                'channels':w.getnchannels(),'width':w.getsampwidth()}

def tts(cues: Path,work: Path,voice: str,rate: int,reuse=False):
    work.mkdir(parents=True,exist_ok=True)
    raw_path=work/'raw.json'
    if not reuse or not raw_path.exists():
        host=shutil.which('pwsh.exe') or shutil.which('powershell.exe')
        if not host:raise RuntimeError('A PowerShell host is required for installed Windows voices')
        run([host,'-ExecutionPolicy','Bypass','-File',str(ROOT/'scripts'/'voice-v3.ps1'),
             '-CuePath',str(cues.resolve()),'-AudioDir',str(work.resolve()),'-Voice',voice,'-Rate',str(rate)])
    raw=load(raw_path)
    if raw['voice']!=voice or raw['rate']!=rate or raw['cueSha256']!=sha(cues):
        raise ValueError('Cached narration no longer matches cues, voice, or global rate')
    rows=[]
    for c in raw['cues']:
        info=wav_info(work/c['file'])
        assert (info['rate'],info['channels'],info['width'])==(24000,1,2)
        available=float(c['end'])-float(c['start'])-.17
        rows.append({**c,'rawSpeechS':info['duration'],
                     'chineseCharsPerSecond':c['chineseChars']/info['duration'],
                     'availableSpeechS':available,
                     'neededTempo':max(1,info['duration']/available) if available>0 else None})
    result={'voice':voice,'rate':rate,'cueSha256':sha(cues),'cues':rows}
    save(work/'timing-report.json',result)
    return result

def srt_time(t: float):
    ms=round(t*1000)
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'

def caption_lines(text: str):
    """At most two balanced lines, preferring a sentence/comma boundary."""
    if len(text)<=26:return text
    middle=len(text)/2
    breaks=[i+1 for i,ch in enumerate(text[:-1]) if ch in '，。；：、？！ ' and abs(i+1-middle)<=10]
    point=min(breaks,key=lambda n:abs(n-middle)) if breaks else round(middle)
    return text[:point].rstrip()+'\n'+text[point:].lstrip()

def subtitles(path: Path,rows):
    path.write_text('\n\n'.join(f"{i}\n{srt_time(c['speechStart'])} --> {srt_time(c['speechEnd'])}\n{caption_lines(c['text'])}" for i,c in enumerate(rows,1))+'\n',encoding='utf-8-sig')

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--cues',type=Path,default=ROOT/'scratch'/'rework-v3'/'cues.json')
    ap.add_argument('--source',type=Path)
    ap.add_argument('--output',type=Path,default=ROOT/'deliverables'/'EdgeSolder_云边协同返修_v3.mp4')
    ap.add_argument('--work',type=Path,default=DEFAULT_WORK)
    ap.add_argument('--voice',default='Microsoft Yaoyao')
    ap.add_argument('--rate',type=int,default=2)
    ap.add_argument('--version',type=int,default=3,help='Artifact version written to the final production metadata')
    ap.add_argument('--max-tempo',type=float,default=1.12)
    ap.add_argument('--reuse',action='store_true')
    ap.add_argument('--prepare-only',action='store_true')
    ap.add_argument('--align-only',action='store_true')
    ap.add_argument('--duration',type=float)
    ap.add_argument('--trial-text')
    args=ap.parse_args()
    work=args.work.resolve()
    if args.trial_text:
        reports=[]
        for voice in ['Microsoft Huihui Desktop','Microsoft Kangkang','Microsoft Yaoyao']:
            for rate in [0,1,2]:
                sample=work/'trials'/(voice.replace(' ','_')+f'-rate{rate}')
                sample.mkdir(parents=True,exist_ok=True)
                cue_file=sample/'cues.json'
                save(cue_file,[{'start':0.,'end':40.,'text':args.trial_text}])
                r=tts(cue_file,sample,voice,rate)
                row={'voice':voice,'rate':rate,'rawSpeechS':r['cues'][0]['rawSpeechS'],
                     'chineseCharsPerSecond':r['cues'][0]['chineseCharsPerSecond'],'file':str(sample/'cue-001.wav')}
                reports.append(row)
                print(json.dumps(row,ensure_ascii=True),flush=True)
        save(work/'trials'/'comparison.json',reports)
        return
    cues=load(args.cues)
    if not isinstance(cues,list) or not cues:raise ValueError('Cues must be a nonempty JSON array')
    previous=0.
    for c in cues:
        if not c.get('text') or float(c['start'])<previous-.001 or float(c['end'])<=float(c['start']):
            raise ValueError('Cues must contain text and non-overlapping ascending absolute timestamps')
        previous=float(c['end'])
    report=tts(args.cues,work,args.voice,args.rate,args.reuse)
    for c in report['cues']:
        print(f"cue {c['index']:03}: {c['rawSpeechS']:.2f}s speech, {c['availableSpeechS']:.2f}s room, tempo {c['neededTempo']}",flush=True)
    if args.prepare_only:return
    if not args.source and not (args.align_only and args.duration):
        raise ValueError('A frozen new master is required for final muxing')
    source=args.source.resolve() if args.source else None
    duration=args.duration if args.align_only else float(probe(source)['format']['duration'])
    if float(cues[-1]['end'])>duration+.034:raise ValueError('Cues exceed the master duration')
    audio=bytearray(round(duration*24000)*2)
    aligned=[]
    for c in report['cues']:
        if c['neededTempo'] is None or c['neededTempo']>args.max_tempo:
            raise ValueError(f"Cue {c['index']} needs shorter copy or a reviewed global rate: {c['neededTempo']}")
        tempo=c['neededTempo']
        target=work/f"cue-{c['index']:03}-aligned.wav"
        run(['ffmpeg','-y','-v','error','-i',str(work/c['file']),'-af',
             f'atempo={tempo:.12f},afade=t=in:st=0:d=0.006',
             '-ar','24000','-ac','1','-c:a','pcm_s16le',str(target)])
        with wave.open(str(target),'rb') as w:
            pcm=w.readframes(w.getnframes());seconds=w.getnframes()/24000
        speech_start=float(c['start'])+.08
        speech_end=speech_start+seconds
        if speech_end>float(c['end'])-.06:
            raise ValueError(f"Cue {c['index']} does not fit after synthesis: {speech_end}")
        pos=round(speech_start*24000)*2
        if pos+len(pcm)>len(audio):raise ValueError('Speech exceeds the video')
        audio[pos:pos+len(pcm)]=pcm
        aligned.append({'index':c['index'],'cueStart':c['start'],'cueEnd':c['end'],
                        'speechStart':speech_start,'speechEnd':speech_end,'text':c['text'],
                        'spoken':c['spoken'],'rawSpeechS':c['rawSpeechS'],'tempo':tempo})
    whole=work/'narration-aligned.wav'
    with wave.open(str(whole),'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(audio)
    subtitles(work/'narration-aligned.srt',aligned)
    save(work/'aligned.json',aligned)
    if args.align_only:
        print(json.dumps({'alignedWav':str(whole),'durationS':duration},ensure_ascii=True),flush=True)
        return
    output=args.output.resolve()
    if source==output:raise ValueError('The master must remain unchanged')
    source_hash=sha(source)
    output.parent.mkdir(parents=True,exist_ok=True)
    run(['ffmpeg','-y','-v','error','-i',str(source),'-i',str(whole),'-map','0:v:0','-map','1:a:0',
         '-c:v','copy','-af','loudnorm=I=-16:TP=-2:LRA=9','-c:a','aac','-b:a','160k','-ar','48000',
         '-t',str(duration),'-movflags','+faststart',str(output)])
    subtitles(output.with_suffix('.srt'),aligned)
    picture_hashes=[]
    for file in [source,output]:
        picture_hashes.append(run(['ffmpeg','-v','error','-i',str(file),'-map','0:v:0','-c','copy',
                                  '-f','hash','-hash','sha256','-']).strip())
    assert picture_hashes[0]==picture_hashes[1],'The encoded picture stream changed'
    assert sha(source)==source_hash,'The master changed during production'
    run(['ffmpeg','-v','error','-xerror','-i',str(output),'-f','null','-'])
    info=probe(output)
    result={'version':args.version,'source':str(source),'sourceSha256':source_hash,'cueSha256':sha(args.cues),
            'output':str(output),'outputSha256':sha(output),'durationS':float(info['format']['duration']),
            'voice':args.voice,'rate':args.rate,'maxLocalTempo':max(c['tempo'] for c in aligned),
            'pictureStreamCopiedUnchanged':True,'pictureStreamHash':picture_hashes[0],
            'externalSubtitlesOnly':True,'fullDecodePassed':True,'segments':aligned,
            'streams':[{k:s.get(k) for k in ['codec_type','codec_name','width','height','r_frame_rate','nb_frames','sample_rate','channels']} for s in info['streams']]}
    save(output.with_suffix('.json'),result)
    print(json.dumps({'output':str(output),'durationS':result['durationS'],'sha256':result['outputSha256']},ensure_ascii=True),flush=True)

if __name__=='__main__':main()
