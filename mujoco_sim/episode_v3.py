"""A closed-loop dispensing failure, depth inspection and pose-correction episode."""
import math
from pathlib import Path
import numpy as np
import mujoco
from run_sim import EdgeSolderSim
from rework import Surface
from record import capture, ROOT

BASE=ROOT/'scratch'/'rework-v3'
BASE.mkdir(parents=True,exist_ok=True)
SOURCE=BASE/'motion.npz'
Z=.222
RES=900
GATE=.80
PAD_TOP=.0008
TARGET=.0034-PAD_TOP


def scan(sim):
    # Metric depth from a perpendicular virtual microscope. Measurement does
    # not access valve counters or the configured location of the defect.
    cam=mujoco.MjvCamera()
    mujoco.mjv_defaultCamera(cam)
    cam.lookat[:]=[0,0,0]
    cam.azimuth=90.
    cam.elevation=-90.
    cam.distance=Z
    ren=mujoco.Renderer(sim.model,RES,RES,max_geom=3000)
    try:
        ren.enable_depth_rendering()
        ren.update_scene(sim.data,camera=cam)
        depth=ren.render()
    finally:
        ren.close()
    z=Z-depth
    scale=RES/(2*math.tan(math.radians(sim.model.vis.global_.fovy/2))*(Z-PAD_TOP))
    coords=np.rint(sim.surface.xy*np.array([scale,-scale])+RES/2-.5).astype(int)
    estimates=[]
    for x,y in coords:
        values=z[y-6:y+7,x-6:x+7]
        estimates.append(max(0.,float(values.max()-PAD_TOP))/TARGET)
    return np.array(estimates),z,coords


class InspectSurface(Surface):
    def __init__(self,sim):
        super().__init__(sim)
        # Simulate an early shutoff on pad 36. The inspection algorithm gets no fault ID.
        self.first_pass[35]=.16

    def dispense(self):
        super().dispense()
        s=self.sim
        ratios,z,coords=scan(s)
        np.savez_compressed(s.output_dir/'depth_before.npz',heights=z,centres=coords)
        s.before=ratios
        bad=np.where(ratios<GATE)[0]
        print('DEPTH:',ratios.round(3),'BAD IDS:',bad+1,flush=True)
        if len(bad)!=1:
            raise RuntimeError('Expected one injected fault')
        k=int(bad[0])
        s.defect=k
        self.mark('scan')
        s.wait(6.0)
        self.mark('profile')
        s.wait(4.0)
        self.mark('return')
        x,y=self.xy[k]
        s.travel_arm('b',[x,y,.023],safe_z=.17,speed=.30)
        s.wait(.5)
        self.mark('topup')
        height=.00085+.00255*math.sqrt(self.dose[k])
        s.move_arm('b',[x,y,height+.00014],1.45)
        s.wait(.4)
        self.valve=(k,.25)
        until=s.data.time+4.5
        while self.dose[k]<1.:
            if s.data.time>=until:
                raise RuntimeError('Refill did not reach target')
            s.arm_cmd['b'][2]=.00095+.00245*math.sqrt(self.dose[k])
            s.step_once()
        self.valve=None
        s.wait(.22)
        s.move_arm('b',[x,y,.02],.83)
        self.mark('retract')
        s.travel_arm('b',s.homes['b'],safe_z=.17,speed=.38)
        self.mark('confirm')
        s.after,z,coords=scan(s)
        np.savez_compressed(s.output_dir/'depth_after.npz',heights=z,centres=coords)
        if not np.all(s.after>=GATE):
            raise RuntimeError('Inspection failed. Placement inhibited.')
        s.wait(4.1)


class Episode(EdgeSolderSim):
    def __init__(self):
        self.output_dir=BASE
        super().__init__('edge')
        self.surface=InspectSurface(self)
        self.data.qpos[self.qadr_new+3:self.qadr_new+7]=[2**-.5,0.,0.,2**-.5]
        self.model.site_rgba[:,3]=0.
        self.defect=-1
        self.before=self.after=None
        self.angles=[]
        self.initial=True
        self.placed=False
        mujoco.mj_forward(self.model,self.data)

    def run_pipeline(self):
        self.surface.mark('locate')
        self.wait(14.)
        self.surface.mark('task')
        super().run_pipeline()
        self.surface.mark('comparison')
        self.wait(6.0)

    def yaw(self):
        r=self.data.xmat[self.body_new].reshape((3,3))
        return float(math.atan2(r[1,0],r[0,0]))

    def step_once(self):
        # Increase actual capture rate on fast events. Physics continues at 500 Hz.
        slow = self.step_idx==3 or (self.step_idx==10 and self.reflow_start+.90 <= self.data.time < self.reflow_start+3.10)
        self.fps=120 if slow else 30
        super().step_once()

    def set_gripper(self,width,duration=.25):
        if self.step_idx==8 and self.initial:
            self.surface.mark('tray')
            self.wait(4.0)
            self.initial=False
            self.surface.mark('pickup')
        super().set_gripper(width,duration)

    def orient_new_part(self):
        self.surface.mark('align')
        self.move_arm('a',[-.246,.09,.15],1.35)
        self.wait(1.1)
        # The model supplies pose ground truth rather than a learned vision result.
        initial=self.yaw()
        correction=-initial
        self.angles.append(math.degrees(initial))
        self.surface.mark('rotate')
        self.move_arm('a',[-.246,.09,.15],4.,yaw=correction)
        self.wait(1.55)
        self.angles.append(math.degrees(self.yaw()))
        self.log('姿态',str(self.angles))
        if abs(self.angles[1])>2.:
            raise RuntimeError('Part direction could not be corrected')
        return correction

    def lock_grip(self,eq_id,chip_body_id,lock=True):
        if eq_id==self.eq_new and not lock:
            self.wait(.25)
            self.require_alignment()
        super().lock_grip(eq_id,chip_body_id,lock)
        if eq_id==self.eq_new and not lock:
            self.placed=True

    def video_sample(self):
        g=self.surface
        return dict(part=self.data.xpos[self.body_new].tolist(),yaw=math.degrees(self.yaw()), slow=self.fps==120,
                    b_tip=self.data.site_xpos[self.site_tip['b']].tolist(),placed=self.placed,
                    aliquots=g.dose.round(5).tolist(),target=g.valve[0] if g.valve else -1)

    def report(self):
        assert self.before[self.defect]<.5 and self.after[self.defect]>.99
        return dict(pre=self.before.tolist(),post=self.after.tolist(),defect=self.defect,
                    yaw=self.angles,height_threshold=GATE)

if __name__=='__main__':
    capture(SOURCE,simulation=Episode())


