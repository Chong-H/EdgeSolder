"""Read-only geometric acceptance of a recorded QFP placement.

No MuJoCo model is instantiated, and build_xml is never imported or called.
The existing XML supplies joint layout and the actual pin-foot/pad geometry.
Only the side-effect-free pad_positions function is extracted from its AST.
Run with --report / --details to create optional new inspection artifacts.
All tolerances are scene-geometry acceptance limits, not hardware accuracy claims.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/'scratch'/'rework-v4'/'motion.npz'
LIMITS=dict(min_foot_overlap_fraction=.80, max_abs_transverse_scene=.00075,
            max_abs_longitudinal_scene=.0035, max_abs_yaw_deg=1., max_tilt_deg=1.,
            low_approach_foot_height_scene=.040, max_approach_xy_span_scene=.00075,
            max_approach_yaw_span_deg=.5, max_approach_upstep_scene=.0003,
            max_release_translation_step_scene=.002, max_release_rotation_step_deg=.5,
            max_settled_xy_step_scene=.0015,max_settled_z_step_scene=.001,
            max_settled_rotation_step_deg=.5,max_reflow_xy_excursion_scene=.001,
            max_reflow_yaw_excursion_deg=.5,max_settled_foot_penetration_scene=.0005,
            max_settled_foot_gap_scene=.0015)


def numbers(s):return np.fromstring(s,sep=' ',dtype=float)


def source_geometry(xml_path):
    path=ROOT/'mujoco_sim'/'build_model.py'
    source=path.read_text(encoding='utf-8');tree=ast.parse(source)
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='pad_positions')
    scope={'math':math,'__builtins__':{'range':range}}
    exec(compile(ast.Module(body=[function],type_ignores=[]),str(path),'exec'),scope)
    pads=np.asarray(scope['pad_positions'](),dtype=float)
    conversion=next(float(n.value.value) for n in tree.body if isinstance(n,ast.Assign)
                    and any(isinstance(t,ast.Name) and t.id=='MM_PER_UNIT' for t in n.targets))
    doc=ET.parse(xml_path);world=doc.getroot().find('worldbody')
    # XML qpos order is the preorder of body joints. These joint types use 7/4/1 qpos entries.
    adr=0;addresses={}
    def walk(body):
        nonlocal adr
        for node in body:
            if node.tag in ('joint','freejoint'):
                kind='free' if node.tag=='freejoint' else node.get('type','hinge')
                addresses[node.get('name')]=adr;adr+={'free':7,'ball':4,'hinge':1,'slide':1}[kind]
            elif node.tag=='body':walk(node)
    walk(world)
    chip=world.find("body[@name='new_chip']")
    if chip is None:raise ValueError('new_chip must be a top-level free body for this checker')
    feet=[];pad_boxes=[]
    for i,(px,py,side,angle) in enumerate(pads):
        foot=chip.find(f"geom[@name='new_pinB_{i}']")
        pad=world.find(f"geom[@name='copper_{i:02d}']")
        if foot is None or pad is None:raise ValueError(f'Missing foot or pad {i}')
        if foot.get('type')!='box' or pad.get('type')!='box':raise ValueError('Only box feet/pads supported')
        centre=numbers(foot.get('pos','0 0 0'));half=numbers(foot.get('size'))
        angle_geom=numbers(foot.get('euler','0 0 0'))
        if np.max(np.abs(angle_geom[:2]))>1e-10:raise ValueError('Unexpected pin geom Euler tilt')
        ca,sa=math.cos(angle_geom[2]),math.sin(angle_geom[2])
        rg=np.array([[ca,-sa,0],[sa,ca,0],[0,0,1.]])
        corners=np.array([[-half[0],-half[1],-half[2]],[half[0],-half[1],-half[2]],
                          [half[0],half[1],-half[2]],[-half[0],half[1],-half[2]]])
        feet.append(corners@rg.T+centre)
        pc=numbers(pad.get('pos'));ph=numbers(pad.get('size'))
        if np.linalg.norm(pc[:2]-[px,py])>1e-8:raise ValueError(f'pad_positions/XML mismatch at {i}')
        pe=numbers(pad.get('euler','0 0 0'))
        if abs(math.atan2(math.sin(pe[2]-angle),math.cos(pe[2]-angle)))>1e-4:
            raise ValueError(f'Pad orientation mismatch at {i}')
        pad_boxes.append((pc,ph))
    return dict(pads=pads,feet=np.asarray(feet),pad_centres=np.array([p[0] for p in pad_boxes]),
                pad_half=np.array([p[1] for p in pad_boxes]),qadr=addresses['new_chip_jnt'],
                nq=adr,mm_per_scene_unit=conversion,
                source_sha256=hashlib.sha256(source.encode()).hexdigest(),
                xml_sha256=hashlib.sha256(xml_path.read_bytes()).hexdigest())


def rotation(q):
    q=q/np.linalg.norm(q,axis=1)[:,None];w,x,y,z=q.T
    r=np.empty((len(q),3,3))
    r[:,0,0]=1-2*(y*y+z*z);r[:,0,1]=2*(x*y-z*w);r[:,0,2]=2*(x*z+y*w)
    r[:,1,0]=2*(x*y+z*w);r[:,1,1]=1-2*(x*x+z*z);r[:,1,2]=2*(y*z-x*w)
    r[:,2,0]=2*(x*z-y*w);r[:,2,1]=2*(y*z+x*w);r[:,2,2]=1-2*(x*x+y*y)
    return r


def angle_difference(a,b):return (np.asarray(a)-np.asarray(b)+180.)%360.-180.


def polygon_area(poly):
    if len(poly)<3:return 0.
    p=np.asarray(poly);return abs(float(np.dot(p[:,0],np.roll(p[:,1],-1))-np.dot(p[:,1],np.roll(p[:,0],-1))))*.5


def overlap(poly,half):
    # Sutherland-Hodgman clipping in pad coordinates: radial x, transverse y.
    subject=list(poly)
    for axis,bound,sign in ((0,-half[0],1),(0,half[0],-1),(1,-half[1],1),(1,half[1],-1)):
        previous=subject[-1] if subject else None;out=[]
        for current in subject:
            inside=(current[axis]-bound)*sign>=-1e-12
            prev_inside=(previous[axis]-bound)*sign>=-1e-12
            if inside != prev_inside:
                fraction=(bound-previous[axis])/(current[axis]-previous[axis])
                out.append(previous+fraction*(current-previous))
            if inside:out.append(current)
            previous=current
        subject=out
        if not subject:return 0.
    area=polygon_area(poly)
    return min(1.,max(0.,polygon_area(subject)/area)) if area>1e-15 else 0.


def check(source,xml,report=None,details=None):
    geo=source_geometry(xml)
    with np.load(source,allow_pickle=False) as z:
        poses=z['poses'];meta=json.loads(str(z['meta']));info=json.loads(str(z['info']))
    if len(poses)!=len(meta) or poses.shape[1]!=geo['nq']:raise ValueError('Recorded pose layout does not match existing XML')
    if not np.isfinite(poses).all():raise ValueError('Non-finite recorded qpos')
    times=np.array([d['t'] for d in meta]);steps=np.array([d['step'] for d in meta])
    if np.any(np.diff(times)<=0):raise ValueError('Model times must strictly increase')
    placed=np.array([bool(d.get('placed',d.get('new',False))) for d in meta])
    place=np.array([d.get('phase') in ('place','register','lower','seated') and d['step']==8 for d in meta])
    if not place.any() or not placed.any() or not np.any(steps==10):raise ValueError('Missing placement/release/reflow data')
    release=int(np.flatnonzero(placed)[0]);first=int(np.flatnonzero(place)[0]);last=len(meta)-1
    if steps[release]!=8:raise ValueError('First placed flag must occur in step 8')
    if np.any(np.diff(placed.astype(int))<0):raise ValueError('placed reverted after release')
    qadr=geo['qadr'];pos=poses[:,qadr:qadr+3];quat=poses[:,qadr+3:qadr+7]
    if np.any(np.linalg.norm(quat,axis=1)<1e-10):raise ValueError('Invalid freejoint quaternion')
    r=rotation(quat);yaw=np.degrees(np.arctan2(r[:,1,0],r[:,0,0]))
    tilt=np.degrees(np.arccos(np.clip(r[:,2,2],-1,1)))
    frames=np.arange(first,len(meta))
    corners=np.einsum('fij,pkj->fpki',r[frames],geo['feet'])+pos[frames,None,None,:]
    angles=geo['pads'][:,3];normal=np.c_[np.cos(angles),np.sin(angles)];tangent=np.c_[-np.sin(angles),np.cos(angles)]
    delta=corners[...,:2]-geo['pad_centres'][None,:,None,:2]
    radial=np.einsum('fpki,pi->fpk',delta,normal);lateral=np.einsum('fpki,pi->fpk',delta,tangent)
    longitudinal=radial.mean(axis=2);transverse=lateral.mean(axis=2)
    polygons=np.stack((radial,lateral),axis=-1)
    fraction=np.empty((len(frames),40))
    for fi in range(len(frames)):
        for p in range(40):fraction[fi,p]=overlap(polygons[fi,p],geo['pad_half'][p])
    heights=corners[:,:,:,2]-(geo['pad_centres'][:,2]+geo['pad_half'][:,2])[None,:,None]
    low=(place[frames]&~placed[frames]&(corners[:,:,:,2].min(axis=(1,2))<=LIMITS['low_approach_foot_height_scene'])
         &(np.linalg.norm(pos[frames,:2],axis=1)<.1))
    explicit_lower=np.array([d.get('phase')=='lower' and d['step']==8 and not d.get('placed',False) for d in meta])
    if explicit_lower.any():
        low=explicit_lower[frames].copy()
        # The final registration frame establishes alignment before descent begins.
        register=np.flatnonzero(np.array([d.get('phase')=='register' and d['step']==8 for d in meta]))
        if len(register):low[register[-1]-first]=True
    scored=low|placed[frames]
    if not low.any():raise ValueError('No recorded low vertical approach before release')
    failures=[]
    def gate(name,ok,value,limit):
        if not bool(ok):failures.append(dict(check=name,value=value,limit=limit))
    minimum=float(fraction[scored].min());lmax=float(np.abs(longitudinal[scored]).max());tmax=float(np.abs(transverse[scored]).max())
    gate('all_40_pin_foot_overlap',minimum>=LIMITS['min_foot_overlap_fraction'],minimum,LIMITS['min_foot_overlap_fraction'])
    gate('transverse_pad_centre_error',tmax<=LIMITS['max_abs_transverse_scene'],tmax,LIMITS['max_abs_transverse_scene'])
    gate('longitudinal_pad_centre_error',lmax<=LIMITS['max_abs_longitudinal_scene'],lmax,LIMITS['max_abs_longitudinal_scene'])
    maxyaw=float(np.max(np.abs(angle_difference(yaw[frames[scored]],0))))
    gate('aligned_before_contact_and_after_release',maxyaw<=LIMITS['max_abs_yaw_deg'],maxyaw,LIMITS['max_abs_yaw_deg'])
    maxtilt=float(tilt[frames[scored]].max());gate('chip_plane_tilt',maxtilt<=LIMITS['max_tilt_deg'],maxtilt,LIMITS['max_tilt_deg'])
    approach=frames[low];xy_span=float(np.linalg.norm(pos[approach,:2]-pos[approach[-1],:2],axis=1).max())
    yaw_span=float(np.abs(angle_difference(yaw[approach],yaw[approach[-1]])).max())
    upstep=float(max(0.,np.max(np.diff(pos[approach,2])))) if len(approach)>1 else 0.
    gate('vertical_approach_xy_drift',xy_span<=LIMITS['max_approach_xy_span_scene'],xy_span,LIMITS['max_approach_xy_span_scene'])
    gate('vertical_approach_yaw_drift',yaw_span<=LIMITS['max_approach_yaw_span_deg'],yaw_span,LIMITS['max_approach_yaw_span_deg'])
    gate('vertical_approach_no_upward_jump',upstep<=LIMITS['max_approach_upstep_scene'],upstep,LIMITS['max_approach_upstep_scene'])
    dp=np.diff(pos,axis=0);qn=quat/np.linalg.norm(quat,axis=1)[:,None]
    dq=np.degrees(2*np.arccos(np.clip(np.abs(np.sum(qn[1:]*qn[:-1],axis=1)),0,1)))
    window=np.arange(max(0,release-2),min(len(dp),release+4))
    release_jump=float(np.linalg.norm(dp[window],axis=1).max());release_rot=float(dq[window].max())
    gate('release_translation_continuity',release_jump<=LIMITS['max_release_translation_step_scene'],release_jump,LIMITS['max_release_translation_step_scene'])
    gate('release_rotation_continuity',release_rot<=LIMITS['max_release_rotation_step_deg'],release_rot,LIMITS['max_release_rotation_step_deg'])
    post=np.arange(release,len(dp));postxy=float(np.linalg.norm(dp[post,:2],axis=1).max());postz=float(np.abs(dp[post,2]).max());postrot=float(dq[post].max())
    gate('post_release_xy_continuity',postxy<=LIMITS['max_settled_xy_step_scene'],postxy,LIMITS['max_settled_xy_step_scene'])
    gate('post_release_z_continuity',postz<=LIMITS['max_settled_z_step_scene'],postz,LIMITS['max_settled_z_step_scene'])
    gate('post_release_rotation_continuity',postrot<=LIMITS['max_settled_rotation_step_deg'],postrot,LIMITS['max_settled_rotation_step_deg'])
    settled_heights=heights[placed[frames]]
    penetration=float(max(0.,-settled_heights.min()));gap=float(max(0.,settled_heights.max()))
    gate('no_gross_pin_foot_penetration',penetration<=LIMITS['max_settled_foot_penetration_scene'],penetration,LIMITS['max_settled_foot_penetration_scene'])
    gate('no_gross_pin_foot_hover_after_release',gap<=LIMITS['max_settled_foot_gap_scene'],gap,LIMITS['max_settled_foot_gap_scene'])
    flow=int(np.flatnonzero(steps==10)[0]);baseline=max(release,flow-1)
    reflow_excursion=float(np.linalg.norm(pos[flow:,:2]-pos[baseline,:2],axis=1).max())
    reflow_yaw=float(np.abs(angle_difference(yaw[flow:],yaw[baseline])).max())
    gate('no_large_reflow_self_alignment',reflow_excursion<=LIMITS['max_reflow_xy_excursion_scene'],reflow_excursion,LIMITS['max_reflow_xy_excursion_scene'])
    gate('no_large_reflow_rotation',reflow_yaw<=LIMITS['max_reflow_yaw_excursion_deg'],reflow_yaw,LIMITS['max_reflow_yaw_excursion_deg'])
    mpos=np.array([d.get('part',[np.nan]*3) for d in meta]);myaw=np.array([d.get('yaw',np.nan) for d in meta])
    metadata_pos_error=np.linalg.norm(mpos-pos,axis=1);metadata_yaw_error=np.abs(angle_difference(myaw,yaw))
    summary_frames=dict(low_approach_start=int(approach[0]),last_frame_before_release=release-1,
                        first_released=release,before_reflow=baseline,first_reflow=flow,final=last)
    def snapshot(frame):
        k=frame-first
        return dict(frame=frame,videoTimeS=frame/float(info.get('fps',30)),modelTimeS=float(times[frame]),
                    positionScene=pos[frame].tolist(),yawDeg=float(yaw[frame]),tiltDeg=float(tilt[frame]),
                    minFootOverlapFraction=float(fraction[k].min()),
                    pinsWithAnyOverlap=int(np.count_nonzero(fraction[k]>1e-8)),
                    pinsWith80PercentOverlap=int(np.count_nonzero(fraction[k]>=.8)),
                    maxAbsTransverseScene=float(np.abs(transverse[k]).max()),
                    maxAbsLongitudinalScene=float(np.abs(longitudinal[k]).max()),
                    minFootBottomMinusPadTopScene=float(heights[k].min()),
                    maxFootBottomMinusPadTopScene=float(heights[k].max()))
    result=dict(passed=not failures,source=str(source),sourceFrames=len(poses),sourceModelEndTimeS=float(times[-1]),
                existingXml=str(xml),qposNewChipAddress=qadr,
                method='actual recorded freejoint poses; full-quaternion pin-foot bottom polygons clipped against each indexed copper pad',
                mmPerSceneUnit=geo['mm_per_scene_unit'],tolerances=LIMITS,failures=failures,
                scoredFrames=int(scored.sum()),approachFrames=len(approach),allInspectedFrames=len(frames),
                globalScoredMinimumOverlap=minimum,globalScoredMaxAbsTransverseScene=tmax,
                globalScoredMaxAbsLongitudinalScene=lmax,globalScoredMaxAbsYawDeg=maxyaw,
                approach=dict(xySpanScene=xy_span,yawSpanDeg=yaw_span,largestUpstepScene=upstep,
                              phasePolicy='explicit lower plus final register frame' if explicit_lower.any() else 'legacy low place-phase approach'),
                continuity=dict(releaseTranslationStepScene=release_jump,releaseRotationStepDeg=release_rot,
                                postReleaseXYStepScene=postxy,postReleaseZStepScene=postz,postReleaseRotationStepDeg=postrot,
                                limitation='Continuity is bounded at recorded frame resolution; subframe discontinuities cannot be ruled out.'),
                settledPinFootClearance=dict(maxPenetrationBelowCopperPadTopScene=penetration,maxGapAboveCopperPadTopScene=gap),
                reflow=dict(maxXYExcursionScene=reflow_excursion,maxYawExcursionDeg=reflow_yaw,
                            finalXYChangeFromBeforeReflowScene=float(np.linalg.norm(pos[last,:2]-pos[baseline,:2]))),
                metadataCrossCheck=dict(maxPartPositionDifferenceScene=float(np.nanmax(metadata_pos_error)),
                                        maxYawDifferenceDeg=float(np.nanmax(metadata_yaw_error)),
                                        note='part/yaw may represent the previous mj_step kinematic update; recorded qpos is authoritative'),
                snapshots={name:snapshot(frame) for name,frame in summary_frames.items()},
                buildModelSourceSHA256=geo['source_sha256'],xmlSHA256=geo['xml_sha256'],
                scope='Geometric overlap and recorded motion only. Not solder wetting, electrical continuity, or hardware accuracy.')
    if details:
        details.parent.mkdir(parents=True,exist_ok=True)
        np.savez_compressed(details,frames=frames,model_time=times[frames],position=pos[frames],yaw_deg=yaw[frames],
                            bottom_corners_scene=corners,longitudinal_error_scene=longitudinal,transverse_error_scene=transverse,
                            foot_overlap_fraction=fraction,bottom_minus_pad_top_scene=heights,scored=scored,low_approach=low,
                            radial_projection_overlap_scene=np.maximum(0.,np.minimum(radial.max(axis=2),geo['pad_half'][None,:,0])-np.maximum(radial.min(axis=2),-geo['pad_half'][None,:,0])),
                            transverse_projection_overlap_scene=np.maximum(0.,np.minimum(lateral.max(axis=2),geo['pad_half'][None,:,1])-np.maximum(lateral.min(axis=2),-geo['pad_half'][None,:,1])),
                            pad_positions=geo['pads'],pad_half_sizes=geo['pad_half'])
        result['perFrameAll40PinsDetails']=str(details)
    if report:
        report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return not failures


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path,nargs='?',default=DEFAULT)
    p.add_argument('--xml',type=Path,default=ROOT/'mujoco_sim'/'workstation.xml')
    p.add_argument('--report',type=Path);p.add_argument('--details',type=Path)
    args=p.parse_args()
    try:passed=check(args.source,args.xml,args.report,args.details)
    except (ValueError,KeyError,StopIteration,OSError) as error:
        print(json.dumps(dict(passed=False,error=str(error)),ensure_ascii=False));return 2
    return 0 if passed else 1


if __name__=='__main__':sys.exit(main())
