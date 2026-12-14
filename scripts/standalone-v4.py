"""Join just the two simulation chapters with frame-matched narration."""
from pathlib import Path
import subprocess, json, re, wave
root=Path(__file__).resolve().parents[1]
b=root/'scratch'/'rework-v4'
v=b/'voice'/'final'
out=root/'deliverables'/'EdgeSolder_仿真专辑_v4.mp4'
n=json.loads((b/'motion.json').read_text(encoding='utf8'))['frames']/30
ranges=[(53.,53.+n,0.),(83.+n,121.+n,n)]
audio=b/'simvoice.wav'
with wave.open(str(v/'narration-aligned.wav'),'rb') as reader,wave.open(str(audio),'wb') as writer:
    writer.setparams(reader.getparams())
    for a,z,_ in ranges:
        reader.setpos(round(reader.getframerate()*a))
        writer.writeframes(reader.readframes(round(reader.getframerate()*(z-a))))
sub=(v/'narration-aligned.srt').read_text(encoding='utf-8-sig').strip().split('\n\n')
timing=json.loads((v/'aligned.json').read_text(encoding='utf8'))
def stamp(x):
    ms=round(x*1000)
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
cues=[]
assert len(timing)==len(sub)
for item,block in zip(timing,sub):
    for a,z,offset in ranges:
        if a<=item['speechStart']<z:
            assert item['speechEnd']<=z
            begin=stamp(item['speechStart']-a+offset)
            end=stamp(item['speechEnd']-a+offset)
            cues.append(f"{len(cues)+1}\n{begin} --> {end}\n"+block.split('\n',2)[-1])
out.with_suffix('.srt').write_text('\n\n'.join(cues)+'\n',encoding='utf-8-sig')
subprocess.run(['ffmpeg','-y','-v','error','-i',str(b/'simulation.mp4'),'-i',str(audio),'-map','0:v:0','-map','1:a:0',
    '-c:v','copy','-af','loudnorm=I=-16:TP=-2:LRA=9','-c:a','aac','-b:a','160k','-ar','48000',
    '-t',str(n+38),'-movflags','+faststart',str(out)],check=True)
print(out,len(cues),flush=True)
subprocess.run(['ffmpeg','-xerror','-v','error','-i',str(out),'-f','null','-'],check=True)

