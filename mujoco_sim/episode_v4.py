"""Capture the corrected desolder, inspection and pre-registered placement sequence."""
import numpy as np
from episode_v3 import Episode, ROOT
from record import capture

BASE=ROOT/'scratch'/'rework-v4'
SOURCE=BASE/'motion.npz'

class Rework(Episode):
    def __init__(self):
        super().__init__()
        self.output_dir=BASE
        self.probe_trace=[]
        self.placement_trace=[]

    def step_once(self):
        super().step_once()
        if self.step_idx==3:
            self.probe_trace.append([self.data.time,*self.data.qpos[self.qadr_old:self.qadr_old+3],*self.data.site_xpos[self.site_tip['a']]])
        if (self.step_idx==8 and self.surface.phase in ('register','lower','seated')) or self.step_idx==10:
            xy,ang=self.pose_error()
            self.placement_trace.append([self.data.time,*xy,ang,self.data.xpos[self.body_new,2]])

    def report(self):
        result=super().report()
        trace=np.array(self.probe_trace)
        align=np.array(self.placement_trace)
        np.savez_compressed(BASE/'measurements.npz',probe=trace,placement=align)
        result['probe_peak_um']=float(abs(trace[:,1]).max()*125000)
        result['probe_end_um']=float(trace[-1,1]*125000)
        result['peak_chip_xy_um']=float(np.max(np.linalg.norm(align[:,1:3],axis=1))*125000)
        return result

if __name__=='__main__':
    capture(SOURCE,simulation=Rework())

