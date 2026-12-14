"""Check v3 timecodes, presentation values and simulated fault/repair sequence."""
from pathlib import Path
import json, hashlib, re, subprocess, zipfile, numpy as np
from xml.etree import ElementTree as ET
base=Path(__file__).resolve().parents[1]
b=base/'scratch'/'rework-v3'
d=base/'deliverables'
result={'videos':{}}
def hh(t):
    a,b,c,remainder=map(int,re.split(r'[:,]',t))
    return a*3600+b*60+c+remainder*.001
for stem,frames,count in [('云边协同返修',9897,50),('仿真专辑',6627,34)]:
    path=d/f'EdgeSolder_{stem}_v3.mp4'
    v,a=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))['streams']
    assert (v['codec_name'],v['r_frame_rate'],v['width'],v['height'],int(v['nb_frames']))==('h264','30/1',1920,1080,frames)
    assert a['codec_name']=='aac' and abs(float(a['duration'])-frames/30)<.05
    subs=path.with_suffix('.srt').read_text(encoding='utf-8-sig').strip().split('\n\n')
    assert len(subs)==count
    end=0.
    for i,sub in enumerate(subs):
        label,span,*text=sub.splitlines()
        lo,hi=map(hh,span.split(' --> '))
        assert int(label)==i+1 and end<=lo<hi<=frames/30 and text
        end=hi
    result['videos'][stem]=dict(frames=frames,seconds=frames/30,cues=len(subs),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
net=json.loads((b/'network.json').read_text(encoding='utf8'))
with zipfile.ZipFile(d/'EdgeSolder_技术精简版_v3.pptx') as z:
    assert not z.testzip()
    assert len([a for a in z.namelist() if re.fullmatch('ppt/slides/slide[0-9]+.xml',a)])==4
    tree=ET.fromstring(z.read('ppt/slides/slide4.xml'))
    values=[a.text for a in tree.iter() if a.tag.endswith('}t')]
    for k,v in net['cases'].items():
        s=v['summary']
        assert f"{s['peakTemperatureC']:.1f}" in values
        assert f"{s['cutoffTimeS']:.3f}" in values
    result['slide_count']=4
z=np.load(b/'motion.npz',allow_pickle=False)
info=json.loads(str(z['info']))
m=json.loads(str(z['meta']))
assert len(m)==5487 and max(d['count'] for d in m)==40
assert all(a['t']<b['t'] for a,b in zip(m,m[1:]))
def sample(label):
    return next(d for d in m if d['phase']==label)
for event in ('scan','profile','return','topup'):
    d0=sample(event)
    assert d0['count']==39 and not d0['new'] and .155<=d0['aliquots'][35]<.17
assert sample('confirm')['count']==40 and not sample('confirm')['new']
assert sample('tray')['count']==40 and m[-1]['new']
assert sum(x<info['height_threshold'] for x in info['pre'])==1 and info['defect']==35 and min(info['post'])>.99
assert abs(info['yaw'][0]-90)<.1 and abs(info['yaw'][1])<.1
assert info['wiped_fraction']>.99 and info['levelled']==40
result['process']=dict(armSeconds=5487/30,networkSeconds=1140/30,clean=info['wiped_fraction'],pad36Dose=sample('scan')['aliquots'][35],
                        pad36HeightBefore=info['pre'][35],pad36HeightAfter=info['post'][35],correctedYawDeg=info['yaw'],gate=.8)
result['controlledComparison']={k:v['summary'] for k,v in net['cases'].items()}
(d/'verification'/'v3.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(result['videos'],result['process'],flush=True)
