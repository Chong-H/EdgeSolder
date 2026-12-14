"""Check v4 timecodes, presentation values and simulated fault/repair sequence."""
from pathlib import Path
import json, hashlib, re, subprocess, zipfile, numpy as np
from xml.etree import ElementTree as ET
base=Path(__file__).resolve().parents[1]
b=base/'scratch'/'rework-v4'
d=base/'deliverables'
result={'videos':{}}
def hh(t):
    a,b,c,remainder=map(int,re.split(r'[:,]',t))
    return a*3600+b*60+c+remainder*.001
for stem,frames,count in [('云边协同返修',10096,51),('仿真专辑',6826,35),('拆焊轻触与对位',1342,7)]:
    path=d/f'EdgeSolder_{stem}_v4.mp4'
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
net=json.loads((base/'scratch'/'rework-v3'/'network.json').read_text(encoding='utf8'))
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
assert len(m)==5686 and max(d['count'] for d in m)==40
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
result['process']=dict(armSeconds=5686/30,networkSeconds=1140/30,clean=info['wiped_fraction'],pad36Dose=sample('scan')['aliquots'][35],
                        pad36HeightBefore=info['pre'][35],pad36HeightAfter=info['post'][35],correctedYawDeg=info['yaw'],gate=.8)

# Check the actual controller and geometry, independently of the narration.
assert [x['stage'] for x in info['stages']]==[1,10,2,3,4,5,6,7,8,9,11]
assert all(x['step']==9 for x in m if x['valve_flux'] or x['tool']=='flux')
assert all(x['flux']==0 for x in m if x['step'] in (5,6,7,8,10))
assert sum(now['valve_flux'] and not prev['valve_flux'] for prev,now in zip(m,m[1:]))==4
assert next(x['flux'] for x in m if x['gun'])==40
assert all(x['placed'] for x in m if x['step']==10)
assert all(not x['placed'] for x in m if x['phase']=='lower')
probe=np.load(b/'measurements.npz')['probe']
x_um=(probe[:,1]-probe[0,1])*125000
peak=int(x_um.argmax())
assert 0<x_um[peak]<25 and x_um.min()>-1 and abs(x_um[-1])<.01
assert probe[peak,0]-info['probe_release']<.05 and probe[-1,4]<probe[peak,4]
assert np.max(abs(probe[:,2]-probe[0,2]))*125000<1
assert np.max(abs(probe[:,3]-probe[0,3]))*125000<1
subframes=[i for i,d in enumerate(m) if d['step']==3]
poses=z['poses'][subframes]
yaw=np.degrees(np.unwrap(np.arctan2(2*(poses[:,3]*poses[:,6]+poses[:,4]*poses[:,5]),1-2*(poses[:,5]**2+poses[:,6]**2))))
assert np.ptp(yaw)<.01
geom=json.loads((b/'placement-check.json').read_text(encoding='utf-8-sig'))
assert geom['passed'] and geom['sourceFrames']==len(m)
assert geom['globalScoredMinimumOverlap']>.99999
assert geom['reflow']['maxXYExcursionScene']*125000 < 10
assert geom['globalScoredMaxAbsYawDeg']<.01
assert len([x for x in m if x['placed']])+geom['approachFrames']==geom['scoredFrames']
result['process']['fluxPassesBeforeDesolder']=4
result['process']['fluxAfterPaste']=False
result['probeModelMicrons']=dict(peak=float(x_um.max()),min=float(x_um.min()),end=float(x_um[-1]),yawRangeDeg=float(np.ptp(yaw)))
result['placement']=dict(checkedFrames=geom['scoredFrames'],pinsPerFrame=40,minFootOverlap=geom['globalScoredMinimumOverlap'],
        maxYawDeg=geom['globalScoredMaxAbsYawDeg'],maxReflowExcursionModelMicrons=geom['reflow']['maxXYExcursionScene']*125000)
result['scope']='Uncalibrated demonstration model. Projected pin-to-pad overlap does not establish solder joint quality.'

result['controlledComparison']={k:v['summary'] for k,v in net['cases'].items()}
(d/'verification'/'v4.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(result['videos'],result['process'],flush=True)
