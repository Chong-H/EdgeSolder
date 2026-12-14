"""Capture the simulation once so that shot composition can be checked without re-running physics."""
import argparse
import json
from pathlib import Path
import numpy as np
from run_sim import EdgeSolderSim, STEPS

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / 'scratch' / 'rework-v2' / 'motion.npz'


def capture(output=DEFAULT, mode="edge", simulation=None):
    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    s = EdgeSolderSim(mode=mode) if simulation is None else simulation
    poses, smoke, colors, sizes, meta, thermal = [], [], [], [], [], []
    steps=[]
    def frame(s):
        g=s.surface
        if not steps or steps[-1]['stage'] != s.step_idx+1:
            steps.append(dict(stage=s.step_idx+1, label=STEPS[s.step_idx], frame=len(poses), seconds=round(len(poses)/30,3)))
        poses.append(s.data.qpos.copy())
        smoke.append(s.data.mocap_pos.copy())
        colors.append(s.model.geom_rgba.copy())
        sizes.append(s.model.geom_size.astype('f'))
        thermal.append(s.thermal.T.astype('f'))
        data=dict(step=s.step_idx, t=round(s.data.time,4), phase=g.phase, path=g.path, row=g.row,
                  clean=float(g.clean), count=g.done, dose=float(g.dose.sum()), touching=bool(g.contact),
                  extruding=bool(g.extruding), level=int(g.levelled.sum()), foam=float(s.model.geom_pos[g.foam,2]),
                  temp=float(s.T_max), minpad=float(s.pad_min), hot=int(np.count_nonzero(s.pad_temps>=217.)),
                  power=s.gun_u, offset=float(s.active_chip_disp_mm), flux=int(np.count_nonzero(s.flux_amt)),
                  valve_flux=s.dispensing_flux, tool=s.b_tool, gun=s.gun_on, fan=s.fan_on, melt=s.molten, old=s.old_attached,
                  new=s.new_on_board, peak=s.peak_T, cam=[s.cam_goal['lookat'].tolist(), s.cam_goal['distance'],
                  s.cam_goal['azimuth'], s.cam_goal['elevation']])
        if simulation is not None:
            data.update(s.video_sample())
        meta.append(data)
    s.on_frame_cb=frame
    s.run_pipeline()
    g=s.surface
    assert len(steps)==11 and np.all(g.levelled) and g.clean>.99 and g.done==40 and g.errors
    rgba=np.asarray(colors)
    by_id={r['stage']:r['frame'] for r in steps}
    start,clean,place=[by_id[k] for k in (7,8,9)]
    assert not rgba[start:,s.flux_gids,3].any()
    assert all(d['tool']!='flux' and d['flux']==0 for d in meta[start:])
    assert not rgba[start:,s.solder_gids,3].any(), "Residual solder reappeared"
    assert not rgba[clean:,g.oil,3].any(), "Flux film remains"
    assert not rgba[:clean,g.drops,3].any(), "Paste deposited too early"
    assert np.all(rgba[place:,g.drops,3]==1.), "Missing deposit"
    assert np.all(np.diff(rgba[:,g.drops,3],axis=0)>=0)
    assert np.all(np.asarray(poses)[start:,s.qadr_old+2]>-.041), "Part penetrated bin"
    assert max(g.errors)<=.00075 and all(a['t']<b['t'] for a,b in zip(meta,meta[1:]))
    assert all(not b['extruding'] or b['step']==7 for b in meta)
    assert all(all(a[k]<=b[k]+1.e-8 for k in ('clean','count','dose')) for a,b in zip(meta,meta[1:]))
    assert np.isfinite(poses).all() and s.new_on_board and not s.molten
    info=dict(mode=mode, fps=30, frames=len(poses), seconds=round(len(poses)/30,4), stages=steps, shots=g.events,
              wiped_fraction=round(float(g.clean),6), residue_samples=len(g.left),
              levelled=int(g.levelled.sum()), deposited=g.done, max_tip_error_scene_units=max(g.errors),
              pad_doses=g.dose.tolist(), post_reflow_offset_scene_units=float(np.linalg.norm(s.data.qpos[s.qadr_new:s.qadr_new+2])),
              peak_simulated_chip_temp=round(s.peak_T,3))
    if simulation is not None:
        info.update(s.report())
    info.update(probe_release=s.probe_release, probe_start=s.probe_start, reflow_start=s.reflow_start)
    print(json.dumps(info,ensure_ascii=False),flush=True)
    output.with_suffix('.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
    np.savez_compressed(output, poses=poses, smoke=smoke, rgba=colors, size=sizes, thermal=thermal,
                        meta=json.dumps(meta,ensure_ascii=False), info=json.dumps(info,ensure_ascii=False))
    return output


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path,default=DEFAULT)
    ap.add_argument('--mode',choices=['edge','cloud'],default='edge')
    args=ap.parse_args()
    capture(args.out,args.mode)

