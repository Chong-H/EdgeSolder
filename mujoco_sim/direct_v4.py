"""Render the revised v4 process with true-scale probing and aligned touchdown."""
import sys
import numpy as np
import mujoco
from PIL import Image, ImageDraw
from direct_v3 import Edit, DARK, MINT, MUTED, WHITE, GOLD, TOP, VIEW
from episode_v4 import BASE, SOURCE
from film import shot, Film, caption


class Revised(Edit):
    def __init__(self):
        super().__init__(SOURCE)
        self.seat=self.start['seated']
        self.probe_end=self.info['probe_release']
        self.probe=self.poses[self.stage[3]:self.stage[4],0]*125000.
        # The fixed microscope shows actual projected pin footprints, not offset arrows.
        self.feet=[self.m.geom(f'new_pinB_{j}').id for j in range(40)]
        self.lands=[self.m.geom(f'copper_{j:02d}').id for j in range(40)]

    def header(self,im,i,num,title,desc,right='',warn=False):
        # Surface, inspection and controller IDs in the recording stay compatible with v3.
        new_order=[0,1,3,4,5,6,7,8,9,10,11,12,13,2,14,15]
        return super().header(im,i,new_order[num],title,desc,right,warn)

    def touching(self,i):
        d=self.meta[i]
        dt=d['t']-self.probe_end
        if dt<-.79:
            pose=([-.012,0,.023],.218,108,-31)
        elif dt<.54:
            pose=([-.042,-.001,.008],.041,70,-34)
        else:
            pose=([-.012,0,.018],.187,107,-35)
        im=self.board(i,pose)
        dr=ImageDraw.Draw(im)
        n=i-self.stage[3]
        v=self.probe[n]
        self.graph(dr,1440,130,self.probe,n,25.,'横向位移',f'{v if abs(v)>.05 else 0.:.1f} µm',-6)
        dr.rounded_rectangle((1440,382,1848,449),radius=9,fill=DARK)
        self.label(dr,1460,415,'曲线放大显示，模型尺度',22,MUTED)
        desc=('镊子靠近旧芯片侧面，降低接触速度' if dt<-.2 else
              '轻触后立即撤开，观察芯片的微小回弹' if dt<.54 else '芯片保持在原焊盘上，镊子退开准备夹取')
        return self.header(im,i,4,'轻触旧芯片',desc,'0.25 倍速')

    def over(self,i):
        # Use the near plane to see past the wrist in this overhead microscope.
        self.feed(i)
        self.cam.lookat[:]=[0,0,.009]
        self.cam.distance=.204
        self.cam.azimuth=90.
        self.cam.elevation=-90.
        self.m.vis.map.znear=.165/self.m.stat.extent
        self.ren.update_scene(self.data,camera=self.cam,scene_option=self.v)
        im=self.base.copy()
        im.paste(Image.fromarray(self.ren.render()),(0,TOP))
        return im

    def coverage(self):
        # All four foot vertices must lie within the matching land in top view.
        r=self.data.geom_xmat[self.feet].reshape(-1,3,3)
        rotation=self.data.geom_xmat[self.lands].reshape(-1,3,3)
        s=self.m.geom_size[self.feet]
        local=np.asarray([[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1]])*s[:,None,:]
        xyz=(self.data.geom_xpos[self.feet]-self.data.geom_xpos[self.lands])[:,None,:]+local@r.transpose(0,2,1)
        rel=xyz@rotation
        return int(np.all(abs(rel[:,:,:2])<=self.m.geom_size[self.lands,None,:2],axis=(1,2)).sum())

    def placement(self,i,p,a):
        d=self.meta[i]
        if p=='place':
            im=self.board(i,([-.142,.045,.081],.615,106,-32) if a<1.06 else ([0,0,.033],.24,89,-34))
            return self.header(im,i,12,'移至焊盘','先在板面上方完成平移，保持第一引脚方向','A 臂夹持')
        if p=='register':
            im=self.over(i)
            title='落片前对位'
            desc='从正上方核对四排引脚，确认每个引脚都对准对应焊盘'
        elif p=='lower' or (p=='seated' and a<1.45):
            im=self.board(i,([0,-.048,.011],.075,92,-18))
            title='垂直落片' if p=='lower' else '松开镊子'
            desc='保持平面坐标与角度，沿竖直方向下降' if p=='lower' else '引脚落在锡膏上，松开夹持并向上撤离'
        else:
            im=self.over(i)
            title='检查落点'
            desc='四排引脚保持对齐，下一步直接回流'
        count=self.coverage()
        return self.header(im,i,12,title,desc,f'投影对齐   {count:02d} / 40',count!=40)

    def draw(self,i):
        d=self.meta[i]
        step=d['step']
        p=d['phase']
        age=(i-self.stage[step])/30
        if p=='comparison':
            if self.summary is None:
                ids=self.stage[10]-1,len(self.meta)-1
                self.summary=[(self.rgb(j,([0,0,.01],.177,90,-81)).crop((565,61,1355,841)),self.coverage()) for j in ids]
            im=self.base.copy()
            dr=ImageDraw.Draw(im)
            for idx,(img,n) in enumerate(self.summary):
                x=112+908*idx
                im.paste(img.resize((776,762)),(x,173))
                self.label(dr,x,124,['落片后 · 回流前','回流冷却后'][idx],31)
                self.label(dr,x+776,124,f'引脚投影落在焊盘内    {n} / 40',27,MINT,'rm')
            return self.header(im,i,15,'同视角复核','比较引脚与焊盘的位置，实际焊接质量仍需检测','几何对位检查')
        if step==9:
            im=self.board(i,shot(d,age))
            return self.header(im,i,13,'拆焊前涂焊油','沿旧芯片四边引脚涂焊油，随后用热风加热拆焊',f"已涂覆   {d['flux']:02d} / 40")
        if step==3:
            return self.touching(i)
        if step==8 and p in ('place','register','lower','seated'):
            return self.placement(i,p,(i-self.start[p])/30.)
        if step==10:
            if d['slow']:
                im=self.board(i,([.004,0,.018],.204,90,-35))
                dr=ImageDraw.Draw(im)
                x,y=1450,133
                dr.rounded_rectangle((x,y,x+408,y+238),12,fill=DARK,outline=(65,98,114),width=2)
                self.label(dr,x+24,y+40,'焊盘温度范围',27,MUTED)
                self.label(dr,x+24,y+96,'最低温度',24)
                self.label(dr,x+378,y+96,f"{d['minpad']:.1f} °C",27,GOLD,'rm',True)
                self.label(dr,x+24,y+149,'已达 217°C',24)
                self.label(dr,x+378,y+149,f"{d['hot']:02d} / 40",27,MINT,'rm',True)
                dr.rectangle((x+24,y+197,x+378,y+210),fill=(60,72,83))
                if d['hot']:dr.rectangle((x+24,y+197,x+24+round(354*d['hot']/40),y+210),fill=MINT)
                return self.header(im,i,14,'锡膏回流','对准后直接加热，观察锡膏熔融和引脚位置','0.25 倍速')
            if d['fan']:
                pose=([0,0,.012],.195,86,-42) if i<self.start['comparison']-65 else ([0,.035,.18],1.53,89,-26)
                im=self.board(i,pose)
                return self.header(im,i,14,'冷却固化','热风枪撤离，跟踪焊盘降温过程',f"最低温度   {d['minpad']:.0f}°C")
            im=Film.draw(self,i)
            return self.header(im,i,14,'热风回流','芯片已对准焊盘，直接对锡膏加热',f"最低温度   {d['minpad']:.0f}°C")
        return super().draw(i)

    def proof(self):
        peak=self.stage[3]+int(np.argmax(abs(self.probe)))
        ids=[self.stage[9]+107,self.stage[9]+197,self.stage[2]+66,self.stage[3]+70,
             peak-38,peak,peak+22,self.stage[4]+43,self.start['清洁前']+26,self.start['第1排点膏']+92,
             self.start['profile']+15,self.start['rotate']+86,self.start['place']+49,self.start['register']+28,
             self.start['lower']+4,self.start['lower']+32,self.seat-1,self.seat+21,self.seat+76,self.t0+95,
             self.t1+66,self.start['comparison']+26]
        for n,i in enumerate(ids):
            sample=self.draw(i)
            sample.resize((896,504),Image.Resampling.LANCZOS).save(BASE/f'frame{n}.jpg',quality=96)
            if n%9==0:sheet=Image.new('RGB',(3*480,3*270))
            sheet.paste(sample.resize((480,270),Image.Resampling.LANCZOS),(n%3*480,n%9//3*270))
            if n%9==8 or n==len(ids)-1:sheet.save(BASE/f'proof{n//9}.jpg',quality=94)

if __name__=='__main__':
    e=Revised()
    try:
        if '--proof' in sys.argv:e.proof()
        else:e.render(BASE/'robot.mp4')
    finally:
        e.ren.close()

