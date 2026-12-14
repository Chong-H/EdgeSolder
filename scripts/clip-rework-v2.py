"""Split the two new chapters on the actual simulated frame boundaries."""
from pathlib import Path
import json, subprocess

root=Path(__file__).resolve().parents[1]
out=root/'deliverables'
src=out/'EdgeSolder_返修全过程_中文解说_v2.mp4'
steps=json.loads((root/'scratch'/'rework-v2'/'motion.json').read_text(encoding='utf-8'))['stages']
for idx,name in [(6,'07_耐高温海绵清洁'),(7,'08_空焊盘逐点挤锡膏')]:
    start,end=[s['frame'] for s in steps[idx:idx+2]]
    subprocess.run(['ffmpeg','-loglevel','error','-y','-ss',f'{start/30:.8f}','-i',str(src),
                    '-t',f'{(end-start)/30:.8f}','-map','0:v:0','-map','0:a:0','-c:v','libx264',
                    '-preset','fast','-crf','15','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k',
                    '-movflags','+faststart',str(out/(name+'.mp4'))],check=True)
    print(name, end-start,'frames')

