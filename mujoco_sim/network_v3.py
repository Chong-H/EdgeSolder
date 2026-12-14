"""Deterministic paired feedback-delay experiment, rendered as a 38 s classroom film.

Reuses run_sim.ThermalField2D without modifying the repair simulation. The controller
is explicitly a one-shot threshold cutoff experiment, not a reflow recipe. The cloud
loss policy is an experimental assumption: hold the last command, no local watchdog.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from run_sim import ThermalField2D, load_cn_font, make_ironbow_lut
from build_model import pad_positions

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'scratch' / 'rework-v3'
W, H, FPS, FRAMES = 1920, 1080, 30, 1140
DT, MODEL_END, TARGET = .004, 2., 240.
OUTAGE = (.45, 1.15)
BG, PANEL, LINE = (9, 22, 36), (15, 34, 52), (47, 73, 94)
WHITE, MUTED = (238, 246, 251), (164, 186, 205)
MINT, GOLD, RED = (75, 226, 195), (255, 190, 84), (255, 111, 111)
FONTS = {n: load_cn_font(n, n >= 30) for n in (22, 24, 26, 28, 30, 32, 36, 42, 46, 52, 64)}
MONO = {n: ImageFont.truetype('C:/Windows/Fonts/consolab.ttf', n) for n in (24, 28, 32, 42, 52, 64)}
LUT = make_ironbow_lut()


def trajectory(t):
    return (.016 * math.cos(3.2*t), .016 * math.sin(3.2*t), .062)


def simulate(delay, *, outage=None, local_feedback=False):
    field = ThermalField2D(n=80, half_span=.14)
    ts = np.arange(round(MODEL_END/DT)+1)*DT
    temps = np.zeros(len(ts)); powers = np.zeros(len(ts))
    feedback = np.zeros(len(ts)); ages = np.zeros(len(ts))
    fields = np.zeros((len(ts), 80, 80), dtype=np.float32)
    power, off_time, first_cross, last_sample_t, measured = 1., None, None, 0., 25.
    for k, t in enumerate(ts):
        temps[k] = field.chip_max()
        fields[k] = field.T
        if first_cross is None and temps[k] >= TARGET:
            first_cross = float(t)
        lost = outage is not None and outage[0] <= t < outage[1]
        if local_feedback or not lost:
            j = math.floor((t-delay+1e-10)/DT)
            measured = float(temps[j]) if j >= 0 else 25.
            last_sample_t = float(ts[j]) if j >= 0 else float(t-delay)
            # Same controller on both sides: latch OFF once the feedback reaches 240 C.
            if off_time is None and measured >= TARGET:
                off_time, power = float(t), 0.
        feedback[k], ages[k], powers[k] = measured, t-last_sample_t, power
        if k < len(ts)-1:
            field.step(DT, trajectory(t), power, 465., (0., 0., 1.), False, power == 0.)
    peak_i = int(np.argmax(temps))
    return dict(delayS=delay, times=ts, temperatureC=temps, power=powers,
                measuredTemperatureC=feedback, sampleAgeS=ages, fields=fields,
                summary=dict(peakTemperatureC=float(temps[peak_i]), peakTimeS=float(ts[peak_i]),
                             overshootAboveTargetC=float(max(0., temps[peak_i]-TARGET)),
                             firstActualThresholdCrossingS=first_cross, cutoffTimeS=off_time,
                             finalTemperatureC=float(temps[-1]),
                             exposureAbove260S=float(np.count_nonzero(temps[:-1]>260)*DT)))


def make_data():
    cases = {
        'delay_edge': simulate(.004, local_feedback=True),
        'delay_cloud': simulate(.300),
        'outage_edge': simulate(.004, outage=OUTAGE, local_feedback=True),
        'outage_cloud': simulate(.300, outage=OUTAGE),
    }
    info = dict(version=3, video=dict(width=W,height=H,fps=FPS,frames=FRAMES,durationS=38.,audio=False),
                model=dict(source='mujoco_sim/run_sim.py:ThermalField2D', grid=[80,80], dtS=DT,
                           modelHorizonS=MODEL_END, ambientC=25., hotAirC=465.,
                           trajectory='x=.016*cos(3.2*t), y=.016*sin(3.2*t), z=.062',
                           temperature='ThermalField2D.chip_max() region maximum, not a calibrated package sensor'),
                controller=dict(type='one-shot threshold cutoff, identical on both sides', targetC=TARGET,
                                initialPower=1., latchOffAtFeedbackThreshold=True, updatePeriodS=DT,
                                feedbackDelayS=dict(edge=.004,cloud=.300),
                                coolingFanAfterCutoff=True, actuatorInertia=False),
                fault=dict(modelStartS=OUTAGE[0],modelEndS=OUTAGE[1],durationS=OUTAGE[1]-OUTAGE[0],
                           definition='receiver cannot obtain remote feedback during this window; sender packets and packet loss are not simulated',
                           edgePolicy='remote feedback unavailable; local sensing and cutoff continue',
                           cloudPolicy='hold last power command until link recovers; no local watchdog (experimental assumption)'),
                timeline=[dict(videoStartS=0.,videoEndS=14.,title='反馈延迟对照',
                               modelTimeMapping='clamp((videoTime-1.5)/11,0,1)*2'),
                          dict(videoStartS=14.,videoEndS=30.,title='远端反馈不可用对照',
                               modelTimeMapping='clamp((videoTime-15)/13.5,0,1)*2',
                               outageVideoStartS=18.0375,outageVideoEndS=22.7625),
                          dict(videoStartS=30.,videoEndS=38.,title='本轮结果与假设')],
                caveat='Enlarged, uncalibrated 2D thermal model. No claim of hardware latency, solder quality, or industrial controller behavior.',
                cases={})
    for key,c in cases.items():
        info['cases'][key] = dict(delayS=c['delayS'],summary=c['summary'],
            samples=[dict(t=round(float(t),4),temperatureC=float(v),power=float(u),
                          feedbackTemperatureC=float(m),actualSampleAgeS=float(a),
                          gunXYZ=list(trajectory(float(t))))
                     for t,v,u,m,a in zip(c['times'],c['temperatureC'],c['power'],c['measuredTemperatureC'],c['sampleAgeS'])])
    info['videoEvents'] = [
        dict(case=key,event='cutoff',modelTimeS=c['summary']['cutoffTimeS'],
             videoTimeS=(15.+c['summary']['cutoffTimeS']/MODEL_END*13.5)
             if key.startswith('outage') else (1.5+c['summary']['cutoffTimeS']/MODEL_END*11.))
        for key,c in cases.items()]
    info['resultsRevealVideoS'] = dict(peakEdge=30.65,peakCloud=32.,cutoffEdge=33.25,
                                      cutoffCloud=34.35,designImplication=35.2)
    return cases,info


def txt(d, xy, s, n=28, color=WHITE, anchor=None, mono=False):
    d.text(xy, s, font=(MONO if mono else FONTS)[n], fill=color, anchor=anchor)


def rounded(d, box, fill=PANEL, outline=LINE, radius=18):
    d.rounded_rectangle(box,radius=radius,fill=fill,outline=outline,width=2)


def chart(d, c, k, box, color, fault=False):
    x,y,r,b = box; l=x+58; top=y+36; bot=b-39; right=r-22
    X=lambda t:l+(right-l)*t/MODEL_END
    Y=lambda v:bot-(bot-top)*(v-25)/(350-25)
    if fault:
        d.rectangle((X(OUTAGE[0]),top,X(OUTAGE[1]),bot),fill=(64,40,49))
    for value in (100,200,300):
        d.line((l,Y(value),right,Y(value)),fill=(43,65,83),width=1)
        txt(d,(l-11,Y(value)),str(value),22,MUTED,'rm')
    d.line((l,Y(TARGET),right,Y(TARGET)),fill=GOLD,width=2)
    txt(d,(right-4,Y(TARGET)-10),'停热阈值 240°C',22,GOLD,'rb')
    pts=[(X(float(t)),Y(float(v))) for t,v in zip(c['times'][:k+1],c['temperatureC'][:k+1])]
    if len(pts)>1:d.line(pts,fill=color,width=4)
    for t in (0,1,2):txt(d,(X(t),bot+13),str(t)+'s',22,MUTED,'mt')
    t=float(c['times'][k]);d.line((X(t),top,X(t),bot),fill=(110,135,154),width=1)
    d.ellipse((X(t)-6,Y(c['temperatureC'][k])-6,X(t)+6,Y(c['temperatureC'][k])+6),fill=color)


def case_panel(frame, c, t, x, title, subtitle, color, fault=False):
    d=ImageDraw.Draw(frame);k=min(len(c['times'])-1,round(t/DT));t=float(c['times'][k])
    rounded(d,(x,188,x+908,936))
    d.rectangle((x+1,207,x+5,277),fill=color)
    txt(d,(x+28,216),title,36,color)
    txt(d,(x+28,265),subtitle,26,MUTED)
    # Heat fields and outline share a single orthographic coordinate transform.
    side=340;hx,hy=x+29,326
    rgb=LUT[np.clip((c['fields'][k][::-1]-25)/325*255,0,255).astype(np.uint8)]
    frame.paste(Image.fromarray(rgb).resize((side,side),Image.Resampling.BILINEAR),(hx,hy))
    d=ImageDraw.Draw(frame)
    def P(a,b):return hx+(a+.14)/.28*side,hy+(.14-b)/.28*side
    p0=P(-.04,.04);p1=P(.04,-.04)
    d.rectangle((*p0,*p1),outline=(242,246,248),width=2)
    for px,py,*_ in pad_positions():
        xx,yy=P(px,py);d.ellipse((xx-2,yy-2,xx+2,yy+2),fill=(238,239,234))
    gx,gy,gz=trajectory(t);xx,yy=P(gx,gy)
    d.ellipse((xx-15,yy-15,xx+15,yy+15),outline=WHITE,width=3)
    d.line((xx-21,yy,xx+21,yy),fill=WHITE,width=1)
    d.line((xx,yy-21,xx,yy+21),fill=WHITE,width=1)
    txt(d,(hx+side/2,hy+side+18),'热场俯视 · 十字为热风位置',24,MUTED,'mt')
    # Common thermal color scale.
    for a in range(side):
        col=tuple(int(z) for z in LUT[round(255*a/(side-1))])
        d.line((hx+a,hy+side+53,hx+a,hy+side+61),fill=col,width=1)
    txt(d,(hx,hy+side+70),'25°C',22,MUTED)
    txt(d,(hx+side,hy+side+70),'350°C',22,MUTED,'rt')
    nx=x+409
    temp=float(c['temperatureC'][k]);past_peak=float(max(c['temperatureC'][:k+1]));power=c['power'][k]
    txt(d,(nx,323),'当前区域最高温',26,MUTED)
    txt(d,(nx,359),f'{temp:5.1f}°C',52,WHITE,mono=True)
    txt(d,(nx,431),'本轮峰值',26,MUTED)
    txt(d,(nx,468),f'{past_peak:5.1f}°C',42,color,mono=True)
    lost=fault and OUTAGE[0]<=t<OUTAGE[1]
    status='持续本地反馈' if title.startswith('边缘') else ('失联 · 保持最后指令' if lost else '云端反馈可用')
    txt(d,(nx,535),status,26,GOLD if lost else color)
    txt(d,(nx,578),'热风功率',26,MUTED)
    txt(d,(x+874,578),f'{power:.0%}',32,color,'rt',mono=True)
    d.rounded_rectangle((nx,623,x+874,637),radius=7,fill=(36,55,71))
    if power>0:d.rounded_rectangle((nx,623,nx+(465*power),637),radius=7,fill=color)
    if c['summary']['cutoffTimeS'] is not None and t>=c['summary']['cutoffTimeS']:
        txt(d,(nx,663),f"已停热  t={c['summary']['cutoffTimeS']:.3f}s",26,color)
    else:txt(d,(nx,663),'反馈达到阈值后停热',26,MUTED)
    txt(d,(nx,706),f"反馈 {c['measuredTemperatureC'][k]:.1f}°C · 龄期 {c['sampleAgeS'][k]*1000:.0f}ms",24,MUTED)
    chart(d,c,k,(x+18,732,x+890,918),color,fault)


def draw_frame(i,cases):
    vt=i/FPS;frame=Image.new('RGB',(W,H),BG);d=ImageDraw.Draw(frame)
    txt(d,(46,29),'EdgeSolder',36,WHITE)
    d.line((291,25,291,65),fill=LINE,width=2)
    txt(d,(321,34),'同模型 · 同热风轨迹 · 同控制器',30,MUTED)
    txt(d,(1874,36),f'{vt:04.1f} / 38.0 s',28,MUTED,'rt',mono=True)
    d.line((44,91,1876,91),fill=LINE,width=2)
    if vt<30:
        fault=vt>=14;local=vt-14 if fault else vt
        model_t=float(np.clip((local-(1 if fault else 1.5))/(13.5 if fault else 11),0,1)*MODEL_END)
        prefix='outage' if fault else 'delay'
        title='02  通信中断：本地反馈与保持末次指令' if fault else '01  只改变反馈延迟，观察停热超调'
        txt(d,(46,115),title,42,WHITE)
        txt(d,(1868,128),f'模型时间  {model_t:.3f}s',30,GOLD,'rt')
        case_panel(frame,cases[prefix+'_edge'],model_t,38,'边缘本地闭环','反馈延迟 4 ms  /  每 4 ms 更新',MINT,fault)
        case_panel(frame,cases[prefix+'_cloud'],model_t,974,'纯云端反馈','反馈延迟 300 ms  /  每 4 ms 更新',GOLD,fault)
        d=ImageDraw.Draw(frame)
        if fault:
            if model_t<OUTAGE[0]:line='重新从 25°C 开始；远端反馈将在模型 t=0.45–1.15 s 不可用，本地传感正常'
            elif model_t<OUTAGE[1]:line='通信中断中  |  云端保持最后功率；边缘仍根据本地温度达到阈值后停热'
            else:line='链路恢复后，云端依据延迟反馈停热；两侧继续采用相同的冷却模型'
            txt(d,(960,964),line,28,GOLD if OUTAGE[0]<=model_t<OUTAGE[1] else WHITE,'mt')
            txt(d,(960,1010),'失联策略是假设：云端无本地超时关断；实际设备通常还需独立安全保护。',24,MUTED,'mt')
        else:
            txt(d,(960,964),'停热实验：反馈温度达到 240°C 即锁存关断，比较实际温度峰值。',28,WHITE,'mt')
            txt(d,(960,1010),'同样的初温、热源和冷却；放慢显示。二维模型未做实物标定，不代表真实设备性能。',24,MUTED,'mt')
    else:
        txt(d,(46,117),'本轮仿真结果',46,WHITE)
        txt(d,(46,183),'峰值来自热场积分，停热时刻来自控制器；所有数值均由本次模型计算。',30,MUTED)
        cols=(60,647,1234);width=550
        cards=[('正常链路 · 峰值温度','delay','°C'),('通信中断 · 峰值温度','outage','°C'),('中断场景 · 停热时刻','outage','s')]
        for ci,(title,prefix,unit) in enumerate(cards):
            x=cols[ci];rounded(d,(x,274,x+width,696))
            txt(d,(x+28,310),title,30,WHITE)
            for j,(name,col,key) in enumerate((('边缘',MINT,'edge'),('云端',GOLD,'cloud'))):
                s=cases[prefix+'_'+key]['summary'];v=s['cutoffTimeS'] if unit=='s' else s['peakTemperatureC']
                yy=397+j*143
                reveal=(30.65 if j==0 else 32.) if ci<2 else (33.25 if j==0 else 34.35)
                if vt>=reveal:
                    txt(d,(x+29,yy),name,28,col)
                    txt(d,(x+width-30,yy-8),f'{v:.3f}s' if unit=='s' else f'{v:.1f}°C',52,col,'rt',mono=True)
            if unit=='s':label='模型时间；中断区间为 0.45–1.15 s'
            else:label='停热阈值 240°C；两侧控制律相同'
            txt(d,(x+28,651),label,22,MUTED)
        if vt>=35.2:
            rounded(d,(60,738,1784,912),fill=(20,44,62))
            txt(d,(94,770),'局部闭环的位置，影响延迟与失联时的温度响应',36,MINT)
            txt(d,(94,830),'结果取决于延迟、热响应和失联策略；不能推导所有云端控制都会失效。',28,WHITE)
        txt(d,(960,972),'实验假设：云端失联保持最后功率，无本地看门狗；模型不含热风枪热惯性。',26,MUTED,'mt')
        txt(d,(960,1020),'简化二维热模型 / 放大展示尺度 / 非实物标定 / 不评价焊接质量',24,MUTED,'mt')
    # Exact-duration progress marker, ending at frame 1139.
    d.rectangle((0,1074,round(W*(i+1)/FRAMES),1079),fill=MINT)
    return frame


def main():
    p=argparse.ArgumentParser();p.add_argument('--data-only',action='store_true');p.add_argument('--proof',action='store_true');args=p.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    cases,info=make_data()
    assert np.array_equal(cases['delay_edge']['temperatureC'],cases['outage_edge']['temperatureC'])
    for c in cases.values():
        assert np.isfinite(c['fields']).all() and np.isfinite(c['temperatureC']).all()
        assert c['summary']['cutoffTimeS'] is not None
        off=round(c['summary']['cutoffTimeS']/DT)
        assert np.all(c['power'][off:]==0.) and c['temperatureC'][0]==25.
    (OUT/'network.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v['summary'] for k,v in cases.items()},ensure_ascii=False,indent=2),flush=True)
    if args.data_only:return
    proof_times=(0,5,10,13.8,16,20,23.5,28.5,31,37.9)
    for t in proof_times:draw_frame(round(t*FPS),cases).save(OUT/f'network-proof-{t:04.1f}.png')
    if args.proof:return
    cmd=['ffmpeg','-hide_banner','-loglevel','warning','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r','30','-i','-',
         '-an','-c:v','libx264','-preset','medium','-crf','18','-pix_fmt','yuv420p','-frames:v',str(FRAMES),'-movflags','+faststart',str(OUT/'network.mp4')]
    with (OUT/'network-ffmpeg.log').open('wb') as log:
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=log)
        try:
            for i in range(FRAMES):
                proc.stdin.write(draw_frame(i,cases).tobytes())
                if i%150==0:print(f'frame {i}/{FRAMES}',flush=True)
        finally:
            proc.stdin.close()
        code=proc.wait()
        if code:raise RuntimeError(f'ffmpeg exited {code}; see network-ffmpeg.log')
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(OUT/'network.mp4')]))
    video=[s for s in probe['streams'] if s['codec_type']=='video'][0]
    assert len(probe['streams'])==1 and video['codec_name']=='h264'
    assert int(video['nb_read_frames'])==FRAMES and abs(float(probe['format']['duration'])-38.)<.001
    (OUT/'network-probe.json').write_text(json.dumps(probe,ensure_ascii=False,indent=2),encoding='utf-8')
    print('VERIFIED: 1920x1080 H264, 30 fps, 1140 frames, 38.000 s, no audio',flush=True)


if __name__=='__main__':main()
