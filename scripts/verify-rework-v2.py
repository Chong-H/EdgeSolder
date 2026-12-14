"""Check simulation gates and verify the archived v2 deliverables, without hardware."""
import json
import subprocess
import sys
from pathlib import Path
import numpy as np
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'mujoco_sim'))
from run_sim import EdgeSolderSim
from record import DEFAULT

def check():
    sim=EdgeSolderSim()
    g=sim.surface
    sim.set_b_tool('sponge')
    g.expose()
    def stroke(z):
        for x in np.linspace(-.08,.08,120):
            g.tick(np.array([x,-.052,z]),.004)
    stroke(.012)
    assert np.all(g.left==1.)
    g.previous=None
    here=np.array([-.05,-.052,-.001])
    g.tick(here,.004)
    g.tick(here,.004)
    assert np.all(g.left==1.)
    stroke(-.001)
    assert .1<g.clean<.5 and np.all(g.left[g.film[:,1]>.01]==1.)
    sim.set_b_tool('paste')
    p=np.r_[g.xy[30],.0015]
    g.valve=(30,2.)
    g.tick(p,.004)  # Still blocked by old solder.
    g.levelled[30]=True
    g.tick(p+[0,0,.01],.004)
    g.tick(p+[.007,0,0],.004)
    g.valve=None
    g.tick(p,.004)
    assert not np.any(g.dose)
    g.valve=(30,2.)
    g.tick(p,.004)
    assert g.dose[30]>.0 and np.count_nonzero(g.dose)==1
    with np.load(DEFAULT,allow_pickle=False) as file:
        info=json.loads(str(file['info']))
        shots=json.loads(str(file['meta']))
        colors=file['rgba']
    start,mid,end=[info['stages'][step-1]['frame'] for step in (7,8,9)]
    assert len(shots)==info['frames']==3335
    assert len(shots)==len(colors)
    assert not np.any(colors[start:,sim.solder_gids,3])
    assert np.all(colors[start,g.oil,3]>.5) and not np.any(colors[mid:,g.oil,3])
    assert not np.any(colors[:mid,g.drops,3]) and np.all(colors[end:,g.drops,3]>.99)
    changes=np.diff(colors[:,g.drops,3],axis=0)
    assert np.all(changes>=0) and np.all(changes.sum(axis=1)<=1.0)
    order=np.where(changes>0)[1]
    assert order.tolist()==list(range(30,40))+list(range(30))
    assert len({d['path'] for d in shots[start:mid] if d['touching']})==4
    assert all(shots[i]['step']==6 for i in range(start,mid))
    assert all(shots[i]['step']==7 for i in range(mid,end))
    print('PASS: contact, motion, valve, empty-pad and distance gates. Four wipes, forty separate deposits.')
    out=root/'deliverables'
    files=[('EdgeSolder_MuJoCo_全过程_v2',len(shots),False),
           ('EdgeSolder_返修全过程_中文解说_v2',len(shots),True),
           ('07_耐高温海绵清洁',mid-start,True),('08_空焊盘逐点挤锡膏',end-mid,True)]
    for name,expected,audio in files:
        path=out/(name+'.mp4')
        streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))['streams']
        v=streams[0]
        assert (v['codec_name'],v['width'],v['height'],v['r_frame_rate'],int(v['nb_frames']))==('h264',1920,1080,'30/1',expected)
        assert len(streams)==1+int(audio)
        if audio:
            assert streams[1]['codec_name']=='aac' and abs(float(streams[1]['duration'])-float(v['duration']))<.05
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(path),'-f','null','-'],check=True)
        print('PASS:',name,expected,'frames')
    return info

if __name__=="__main__":
    check()
