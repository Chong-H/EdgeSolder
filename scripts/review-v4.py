"""Extract the three changes from the narrated film, cutting during pauses only."""
from pathlib import Path
import json, subprocess

base=Path(__file__).resolve().parents[1]
dest=base/'deliverables'
source=dest/'EdgeSolder_云边协同返修_v4.mp4'
output=dest/'EdgeSolder_拆焊轻触与对位_v4.mp4'
review=dest/'EdgeSolder_关键分镜_v4.jpg'
# Half-open frame ranges in the 30 fps master.
segments=[(2137,2370),(2764,3131),(6277,6839),(7096,7276)]
timings=json.loads((base/'scratch/rework-v4/voice/final/aligned.json').read_text(encoding='utf-8'))
subs=source.with_suffix('.srt').read_text(encoding='utf-8-sig').strip().split('\n\n')
def ms(t):
    q=round(t*1000)
    return f'{q//3600000:02}:{q//60000%60:02}:{q//1000%60:02},{q%1000:03}'

def ff(*args):
    subprocess.run(['ffmpeg','-y','-v','error',*args],check=True)
def short():
    options=[]
    spans=[]
    texts=[]
    total=0
    for i,(a,z) in enumerate(segments):
        options += ['-ss',str(a/30),'-t',str((z-a)/30),'-i',str(source)]
        spans += [f'[{i}:v]trim=end_frame={z-a},setpts=PTS-STARTPTS[v{i}]',
                  f'[{i}:a]atrim=end_sample={(z-a)*1600},asetpts=PTS-STARTPTS[a{i}]']
        for cue,sub in zip(timings,subs):
            start,end=cue['speechStart'],cue['speechEnd']
            if start<z/30 and end>a/30:
                assert start>=a/30 and end<=z/30
                shift=(total-a)/30
                texts.append(f"{len(texts)+1}\n{ms(start+shift)} --> {ms(end+shift)}\n"+sub.split('\n',2)[-1])
        total+=z-a
    spans+=[''.join(f'[v{i}][a{i}]' for i in range(len(segments)))+f'concat=n={len(segments)}:v=1:a=1[v][a]']
    ff(*options,'-filter_complex',';'.join(spans),'-map','[v]','-map','[a]','-c:v','libx264','-crf','16','-preset','fast',
       '-pix_fmt','yuv420p','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-c:a','aac','-b:a','160k','-ar','48000',
       '-movflags','+faststart',str(output))
    output.with_suffix('.srt').write_text('\n\n'.join(texts)+'\n',encoding='utf-8-sig')
    print(total,len(texts),flush=True)
    ff('-xerror','-i',str(output),'-f','null','-')

def contacts():
    options=[]
    filters=[]
    for i,ts in enumerate([75.15,96.05,212.15,214.28,222.28,238.0]):
        options+=['-ss',str(ts),'-i',str(source)]
        filters.append(f'[{i}:v]trim=end_frame=1,setpts=PTS-STARTPTS,scale=864:486:flags=lanczos[s{i}]')
    filters+=[''.join(f'[s{i}]' for i in range(6))+'xstack=inputs=6:layout=0_0|872_0|0_494|872_494|0_988|872_988:fill=0x112331[shots]']
    ff(*options,'-filter_complex',';'.join(filters),'-map','[shots]','-frames:v','1','-q:v','2',str(review))
if __name__=='__main__':
    contacts()
    short()

