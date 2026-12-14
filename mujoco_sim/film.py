"""Full-frame MuJoCo edit. Run record.py once, then film.py [--proof]."""
import argparse
import json
import subprocess
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from run_sim import load_cn_font, make_ironbow_lut
from record import ROOT, DEFAULT
from build_model import build_xml

MOVIE = ROOT / "deliverables" / "EdgeSolder_MuJoCo_全过程_v2.mp4"
DARK = (11,23,34)
WHITE = (240,246,250)
MUTED = (159,182,199)
MINT = (75,226,195)
GOLD = (255,190,84)
W,H = 1920,1080
TOP, VIEW = 74, 898
TITLES = [
    ("定位故障芯片", "云端识别场景预设，边缘侧协调三台机械臂"),
    ("热风枪就位", "C 臂移至 U3 上方，准备环绕加热"),
    ("加热旧芯片", "根据模拟热场调整功率，跟踪四周焊点的温度"),
    ("触探与回弹", "A 臂用镊子轻触旧芯片，检测到微小位移就撤开"),
    ("移除旧芯片", "镊子夹起旧芯片，移入左侧回收盒"),
    ("整平焊盘", "B 臂沿四边拖动烙铁，去除凸起的残锡"),
    ("海绵清洁", "耐高温海绵贴合板面，擦除残留焊油"),
    ("逐点挤锡膏", "针头对准空焊盘，挤出焊锡膏后抬起"),
    ("贴装新芯片", "A 臂从供料盘夹取新芯片，放到已点膏的焊盘上"),
    ("拆焊涂焊油", "B 臂沿旧芯片四边涂焊油，为拆焊做准备"),
    ("热风回流", "已完成对位，直接加热使锡膏回流"),
]


def shot(d, age):
    n=d['step']+1
    if n==1:
        if age<2.45:
            return ([0,.025,.19],1.53-.05*age,85+age*2,-26)
        return ([0,0,.006],.25-.027*(age-2.45),74,-52)
    if n==2: return ([.01,.045,.083],.72,69,-27)
    if n==3: return ([.019,.0,.031],.275-.012*age,69+3*age,-30)
    if n==4: return ([-.012,-.002,.02],.213,108,-32)
    if n==5:
        if age<1.39: return ([0,0,.027],.235,111,-31)
        if age<2.52: return ([-.103,-.025,.064],.62,114,-29)
        return ([-.315,-.125,.058],.625,114,-24)
    if n==6: return ([0,0,.014],.225,75,-46)
    if n==7:
        if d["phase"]=='清洁后' and d['cam'][1]<.20: return ([0,.02,.01],.185,90,-41)
        if d["path"]==1: return ([0,-.039,.008],.133,83,-28)
        if d["path"] in (2,3): return ([0,0,.008],.18,90,-42)
        if d["path"]==4 and d["phase"]!='清洁后':
            return ([0,.034,.011],.157,104,-33)
        return ([0,0,0],.208,90,-69)
    if n==8:
        if d['phase']=='点膏后' and d['cam'][1]>.18: return ([0,0,0],.208,90,-69)
        if d['row']==2 and d['cam'][1]==.086:
            return ([.05,0,.007],.074,165,-48)
        if d['row']==4 and d['cam'][1]==.120:
            return ([-.04,0,.007],.104,12,-46)
        return d['cam']
    if n==9:
        if age<1.86: return ([-.427,.16,.039],.325,83,-31)
        if age<2.96: return ([-.135,.045,.072],.74,107,-26)
        return ([0,0,.019],.206,80,-36)
    if n==10:
        if age<1.33: return ([.390,-.167,.085],.447,59,-24)
        if age<2.27: return ([.112,-.05,.067],.64,76,-26)
        return ([.006,-.005,.015],.202,78+age*2,-42)
    if n==11:
        if age<1.15: return ([.0,.055,.071],.65,77,-24)
        if d['fan'] and age>9.45: return ([0,.03,.177],1.39+.06*(age-9.45),93,-27)
        if d['fan']: return ([0,0,.013],.178,94,-56)
        if age>5.45: return ([0,0,.011],.18,94,-37)
        return ([.02,0,.033],.26,67+age*3,-28)
    return d['cam']


def caption(d,age):
    j=d['step']
    title, desc=TITLES[j]
    right=['U3    /    QFP-40','UR5e   /   C',f"达到 217°C    {d['hot']:02d} / 40",
           "UR5e   /   A","UR5e   /   A",f"已整平    {d['level']:02d} / 40",
           f"焊油残留    {max(0.,1.-d['clean']):.0%}", f"已点膏    {d['count']:02d} / 40",
           "UR5e   /   A", f"已覆盖    {d['flux']:02d} / 40",f"焊盘最低温    {d['minpad']:.0f}°C"][j]
    if j==6:
        if d['phase']=='清洁前': desc='琥珀色斑点是旧芯片周围残留的焊油'
        elif d['phase']=='清洁后': desc='海绵抬起，露出清洁后的板面和四排空焊盘'
        else: desc=f"第 {d['path']} 道    耐高温海绵贴合板面，擦除残留焊油"
    if j==7:
        if d['row']==0: desc='焊锡膏针筒移到第一排空焊盘上方'
        elif d['count']==40: desc='四排焊盘点膏完毕，银灰色膏体留在各焊盘中央'
        elif d['row']>1: desc=f"第 {d['row']} 排    对准焊盘后开阀，出膏结束再移向下一点"
    if j==10 and d['fan']:
        title,desc="冷却固化","热风枪撤离，板面降温" if age<9.45 else "本片为简化仿真，焊接质量仍需实物验证"
        right=f"焊盘最低温    {d['minpad']:.0f}°C"
    return title,desc,right


class Film:
    def __init__(self,source):
        with np.load(source,allow_pickle=False) as z:
            self.info=json.loads(str(z['info']))
            self.meta=json.loads(str(z['meta']))
            self.poses,self.smoke,self.rgba,self.sizes,self.thermal=[z[k] for k in ('poses','smoke','rgba','size','thermal')]
        self.m=m=mujoco.MjModel.from_xml_path(build_xml())
        self.data=mujoco.MjData(m)
        self.ren=mujoco.Renderer(m,VIEW,W,max_geom=3000)
        self.cam=mujoco.MjvCamera()
        mujoco.mjv_defaultCamera(self.cam)
        self.v=mujoco.MjvOption()
        m.site_rgba[:,3]=0
        # Use a close focus plane for the microscope so the wrist behind the lens cannot obscure the foot.
        self.foam=m.geom("b_sponge_foam").id
        self.f = {n:load_cn_font(n,n in (31,36,39)) for n in (22,24,27,31,36,39)}
        self.mono = {n:ImageFont.truetype("C:/Windows/Fonts/consolab.ttf",n) for n in (25,27,30,35)}
        self.lut=make_ironbow_lut()
        self.before=None
        self.base=Image.new('RGB',(W,H),DARK)
        dr=ImageDraw.Draw(self.base)
        dr.rounded_rectangle((50,21,80,51),4,outline=MINT,width=3)
        for x in (57,65,73):
            for y in (17,53):
                dr.line((x,y,x,y+3),fill=MINT,width=3)
        for y in (28,36,44):
            for x in (46,82): dr.line((x,y,x+3,y),fill=MINT,width=3)
        dr.rectangle((60,31,70,41),fill=MINT)
        dr.text((104,35),"EdgeSolder",font=self.f[31],fill=WHITE,anchor='lm')
        dr.line((306,24,306,49),fill=(61,88,102),width=2)
        dr.text((331,35),"三臂协同返修仿真",font=self.f[24],fill=MUTED,anchor='lm')
        dr.text((1650,36),"MuJoCo    /    "+('云边协同' if self.info['mode']=='edge' else '云端控制'),
                font=self.f[24],fill=MUTED,anchor='rm')
        dr.ellipse((1707,31,1717,41),fill=MINT)
        dr.line((0,TOP+VIEW,W,TOP+VIEW),fill=(46,66,78),width=2)
        dr.line((158,1005,158,1047),fill=(60,91,101),width=2)

    def draw(self,i):
        d=self.meta[i]
        j=d['step']
        age=(i-next(e['frame'] for e in self.info['stages'] if e['stage']==j+1))/30.
        self.data.qpos[:]=self.poses[i]
        self.data.mocap_pos[:]=self.smoke[i]
        self.m.geom_rgba[:]=self.rgba[i]
        self.m.geom_size[:]=self.sizes[i]
        self.m.geom_pos[self.foam,2]=d['foam']
        mujoco.mj_fwdPosition(self.m,self.data)
        c=self.cam
        c.lookat[:],c.distance,c.azimuth,c.elevation=shot(d,age)
        self.m.vis.map.znear=(.055 if (j in (5,6,7,9) and .148<c.distance<.26) else .002)/self.m.stat.extent
        self.ren.update_scene(self.data,camera=c,scene_option=self.v)
        frame=self.base.copy()
        frame.paste(Image.fromarray(self.ren.render()),(0,TOP))
        dr=ImageDraw.Draw(frame)
        # Same fixed overhead pose before and after wiping. Keep the original frame for comparison.
        if j==6 and d['phase']=='清洁前' and self.before is None:
            self.before=frame.crop((575,138,1345,908)).resize((286,286),Image.Resampling.LANCZOS)
        if j==6 and d['phase']=='清洁后' and d['cam'][1]>=.20 and self.before is not None:
            dr.rounded_rectangle((1547,122,1871,483),radius=12,fill=DARK,outline=(65,99,114),width=2)
            dr.text((1566,151),"清洁前",font=self.f[24],fill=GOLD,anchor='lm')
            frame.paste(self.before,(1566,178))
        if j==7 and d['count']<40:
            # A fixed U3 locator keeps the moving side shots easy to follow.
            x,y=1622,118
            dr.rounded_rectangle((x,y,x+250,y+275),radius=12,fill=DARK,outline=(65,99,114),width=2)
            dr.text((x+21,y+29),"点膏进度",font=self.f[22],fill=WHITE,anchor='lm')
            dr.text((x+229,y+29),f"{min(d['dose']/40,.99):.0%}",font=self.mono[25],fill=MINT,anchor='rm')
            for k in range(40):
                side,index=divmod(k,10)
                off=round(13*(index-4.5))
                a,b=[(off,86),(86,-off),(-off,-86),(-86,off)][side]
                xx,yy=x+125+a,y+157+b
                w,h=(4,12) if side%2==0 else (12,4)
                col=MINT if k<d['count'] else GOLD if k==d['count'] else (68,88,100)
                dr.rounded_rectangle((xx-w,yy-h,xx+w,yy+h),radius=2,fill=col)
            dr.text((x+125,y+151),"U3",font=self.mono[30],fill=MUTED,anchor='mm')
            dr.text((x+125,y+183),f"{d['count']:02d}/40",font=self.mono[25],fill=WHITE,anchor='mm')
        clock=i//30
        dr.text((1874,37),f"{clock//60:02d}:{clock%60:02d}.{i%30//3}",font=self.mono[27],fill=WHITE,anchor='rm')
        if j in (2,10) and (d["gun"] or j==2):
            # Model-space heat field, +Y is up, independent of the perspective camera.
            x,y=1592,118
            dr.rounded_rectangle((x,y,x+280,y+363),radius=12,fill=DARK,outline=(65,99,114),width=2)
            dr.text((x+20,y+30),"模拟热场",font=self.f[22],fill=MUTED,anchor='lm')
            dr.text((x+260,y+32),f"{d['temp']:.0f}°C",font=self.mono[27],fill=GOLD,anchor='rm')
            rgb=self.lut[np.clip((self.thermal[i,::-1]-25)*255/235,0,255).astype(np.uint8)]
            frame.paste(Image.fromarray(rgb).resize((240,240),Image.Resampling.BILINEAR),(x+20,y+59))
            dr.rectangle((x+97,y+136,x+183,y+222),outline=(231,237,239),width=2)
            dr.text((x+20,y+327),"热风功率",font=self.f[22],fill=MUTED,anchor='lm')
            dr.text((x+260,y+328),f"{d['power']:.0%}",font=self.mono[25],fill=WHITE,anchor='rm')
        title,desc,right=caption(d,age)
        j=[0,9,1,2,3,4,5,6,7,8,10].index(j)
        dr.text((45,1025),f"{j+1:02d}",font=self.mono[35],fill=MINT,anchor='lm')
        dr.text((90,1028),"/11",font=self.mono[25],fill=MUTED,anchor='lm')
        dr.text((195,1022),title,font=self.f[39],fill=WHITE,anchor='lm')
        dr.text((465,1024),desc,font=self.f[27],fill=(203,218,227),anchor='lm')
        dr.text((1872,1023),right,font=self.f[31],fill=GOLD if j==6 else MINT,anchor='rm')
        for k in range(11):
            x0,x1=round(k*W/11),round((k+1)*W/11)-5
            dr.rectangle((x0,H-5,x1,H-1),fill=MINT if k<=j else (45,64,76))
        return frame

    def render(self,out):
        out=Path(out)
        out.parent.mkdir(parents=True,exist_ok=True)
        cmd=['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r','30','-i','-',
             '-an','-c:v','libx264','-preset','fast','-crf','16','-g','60','-pix_fmt','yuv420p',
             '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',
             '-vf','scale=out_color_matrix=bt709','-movflags','+faststart',str(out)]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE,bufsize=8*1024*1024) as proc:
            for i in range(len(self.meta)):
                proc.stdin.write(self.draw(i).tobytes())
                if i%300==0: print(f'{i} / {len(self.meta)}',flush=True)
            proc.stdin.close()
            if proc.wait()!=0: raise RuntimeError("ffmpeg encoding failed")

    def proof(self,folder):
        folder=Path(folder)
        folder.mkdir(parents=True,exist_ok=True)
        frames=[0,3,4.8,8,12.6,15.2,16.2,17.7,20.9,23.5,26.8,28.5,30.55,33.9,36.7,39.8,42.7,45.3,46.8,48.5,
                53.8,58.2,61.4,65.9,69.6,73.9,79.4,83.7,86,88.35,89.5,90.6,92.7,95.7,98.3,101.4,106,108.6,110.4]
        for n,t in enumerate(frames):
            im=self.draw(round(t*30))
            if n in (13,18): im.save(folder/f'full{n}.jpg',quality=96)
            im.resize((640,360),Image.Resampling.LANCZOS).save(folder/f'shot{n}.jpg',quality=93)
            if n%12==0: sheet=Image.new("RGB",(4*448,3*252))
            sheet.paste(im.resize((448,252),Image.Resampling.LANCZOS),(n%4*448,n%12//4*252))
            if n%12==11 or n==len(frames)-1: sheet.save(folder/f'proof{n//12}.jpg',quality=94)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--motion',type=Path,default=DEFAULT)
    ap.add_argument('--out',type=Path,default=MOVIE)
    ap.add_argument('--proof',action='store_true')
    args=ap.parse_args()
    film=Film(args.motion)
    try:
        if args.proof: film.proof(args.motion.parent)
        else: film.render(args.out)
    finally:
        film.ren.close()

