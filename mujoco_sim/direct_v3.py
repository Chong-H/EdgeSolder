"""Compose the v3 inspection and rework episode from recorded MuJoCo states."""
from film import Film, DARK, GOLD, MUTED, WHITE, MINT, VIEW, TOP, W, H, shot, caption
from episode_v3 import BASE, SOURCE, GATE
from build_model import pad_positions
from PIL import Image, ImageDraw
import numpy as np
import math
import mujoco
import sys
import json

RED=(255,118,95)
FILL=(21,40,54)
EXT=['scan','profile','return','topup','retract','confirm']
RACK=['tray','pickup','align','rotate','place']
order=[(i+30)%40 for i in range(40)]


def hotspot():
    # Independent virtual diagnostic exposure on a board with three power sources.
    x,y=np.meshgrid(np.linspace(-.33,.33,264),np.linspace(.23,-.23,184))
    T=np.full_like(x,25.)
    q=sum(g*np.exp(-.5*(((x-cx)/sx)**2+((y-cy)/sy)**2))
          for cx,cy,g,sx,sy in [(0,0,12,.034,.034),(.21,-.10,3.5,.026,.024),(-.21,.1,2.2,.025,.022)])
    for _ in range(420):
        for _ in range(3):
            p=np.pad(T,1,mode='edge')
            T+=(q+2*(p[2:,1:-1]+p[:-2,1:-1]+p[1:-1,:-2]+p[1:-1,2:]-4*T)-.145*(T-25))/90
        yield T.copy()


class Edit(Film):
    def __init__(self,source=SOURCE):
        super().__init__(source)
        self.inspection={m:np.load(source.parent/f'depth_{m}.npz') for m in ('before','after')}
        self.stage={d['stage']-1:d['frame'] for d in self.info['stages']}
        self.start={}
        for i,d in enumerate(self.meta):
            self.start.setdefault(d['phase'],i)
        self.hot=np.array(list(hotspot()),dtype=np.float32)
        self.k=self.info['defect']
        self.xy=np.array([p[:2] for p in pad_positions()])
        self.pos=np.array([d['part'] for d in self.meta])
        self.cr=np.linalg.norm(self.pos[:,:2],axis=1)*125.
        self.trace=np.array([d['offset'] for d in self.meta])
        self.t0=next(i for i,d in enumerate(self.meta) if d['step']==10 and d['slow'])
        self.t1=next(i for i,d in enumerate(self.meta) if i>self.t0 and not d['slow'])
        self.v3frames=len(self.meta)
        self.info['cutlist']=dict(start=self.start,slow_reflow=[self.t0,self.t1])
        (source.parent/'cuts.json').write_text(json.dumps(self.info['cutlist'],ensure_ascii=False,indent=2),encoding='utf8')
        self.summary=None

    def feed(self,i):
        self.data.qpos[:]=self.poses[i]
        self.data.mocap_pos[:]=self.smoke[i]
        self.m.geom_rgba[:]=self.rgba[i]
        self.m.geom_size[:]=self.sizes[i]
        self.m.geom_pos[self.foam,2]=self.meta[i]['foam']
        mujoco.mj_fwdPosition(self.m,self.data)

    def project(self,p):
        # Project world-space sites using the actual camera, including the off-axis angle.
        c=self.cam
        a,e=math.radians(c.azimuth),math.radians(c.elevation)
        view=np.array([math.cos(a)*math.cos(e),math.sin(a)*math.cos(e),math.sin(e)])
        right=np.array([math.sin(a),-math.cos(a),0])
        up=np.cross(right,view)
        delta=np.array(p)-np.asarray(c.lookat)
        scale=(VIEW/2)/math.tan(math.radians(self.m.vis.global_.fovy/2))/(c.distance+np.dot(delta,view))
        return (round(W/2+np.dot(delta,right)*scale),round(TOP+VIEW/2-np.dot(delta,up)*scale))

    def rgb(self,i,pose):
        self.feed(i)
        c=self.cam
        c.lookat[:],c.distance,c.azimuth,c.elevation=pose
        self.m.vis.map.znear=.002/self.m.stat.extent
        self.ren.update_scene(self.data,camera=c,scene_option=self.v)
        return Image.fromarray(self.ren.render())

    def board(self,i,pose):
        im=self.base.copy()
        im.paste(self.rgb(i,pose),(0,TOP))
        return im

    def label(self,draw,x,y,text,font=27,color=WHITE,anchor='lm',mono=False):
        f=self.mono[font] if mono else self.f[font]
        draw.text((x,y),text,anchor=anchor,font=f,fill=color)

    def header(self,im,i,num,title,desc,right='',warn=False):
        dr=ImageDraw.Draw(im)
        dr.rectangle((1690,0,1919,TOP-1),fill=DARK)
        dr.ellipse((1706,31,1717,42),fill=MINT)
        clock=i//30
        self.label(dr,1874,37,f"{clock//60:02d}:{clock%60:02d}.{i%30//3}",27,WHITE,'rm',True)
        dr.rectangle((0,TOP+VIEW,W,H),fill=DARK)
        self.label(dr,45,1026,f"{num:02d}",35,MINT,mono=True)
        self.label(dr,90,1028,"/15",25,MUTED,mono=True)
        dr.line((157,1003,157,1047),fill=(65,92,108),width=2)
        self.label(dr,192,1023,title,39)
        self.label(dr,479,1024,desc,27,(205,221,233))
        self.label(dr,1872,1024,right,31,RED if warn else MINT,'rm')
        for k in range(15):
            dr.rectangle((round(k*W/15),1075,round((k+1)*W/15)-5,H-1),fill=MINT if k<num else (49,68,83))
        return im

    def graph(self,dr,x,y,series,n,limit,title,value,base=0):
        w,h=408,236
        dr.rounded_rectangle((x,y,x+w,y+h),12,fill=DARK,outline=(75,102,113),width=2)
        self.label(dr,x+22,y+36,title,24,MUTED)
        self.label(dr,x+w-22,y+36,value,27,GOLD,'rm',True)
        for yline in (y+77,y+139,y+201):
            dr.line((x+22,yline,x+w-22,yline),fill=(53,80,94),width=1)
        def py(a):
            return y+201-round(124*(min(limit,max(base,a))-base)/(limit-base))
        if base<0:
            dr.line((x+22,py(0),x+w-22,py(0)),fill=MUTED,width=1)
        pts=[(x+22+round(j*(w-44)/(len(series)-1)),py(v)) for j,v in enumerate(series[:n+1])]
        if len(pts)>1:dr.line(pts,fill=MINT,width=4)
        a,b=pts[-1]
        dr.ellipse((a-5,b-5,a+5,b+5),fill=WHITE)

    def locate(self,i,a):
        if a<3.:
            im=self.board(i,([0,.02,.18],1.54-.08*a,81+3*a,-28))
        else:
            im=self.board(i,([.137,0,.012],.64,90,-88))
        dr=ImageDraw.Draw(im)
        field=self.hot[min(i,len(self.hot)-1)]
        p=field.max()
        if a>=3:
            x1,y1=self.project((-.33,.23,0))
            x2,y2=self.project((.33,-.23,0))
            x2=min(x2,1235)
            dr.rounded_rectangle((1264,122,1874,913),radius=11,fill=DARK,outline=(60,97,117),width=2)
            self.label(dr,1298,176,'开机热场模拟',31)
            self.label(dr,1845,177,f'{p:.1f} °C',31,GOLD,'rm')
            rgb=Image.fromarray(self.lut[np.clip((field-25)*255/72,0,255).astype('uint8')])
            im.paste(rgb.resize((548,382),Image.Resampling.BILINEAR),(1296,240))
            self.label(dr,1296,660,'25 °C',24,MUTED)
            self.label(dr,1844,660,'97 °C',24,MUTED,'rm')
            scale=Image.fromarray(self.lut[None]).resize((363,14))
            im.paste(scale,(1387,653))
            for px,py,n in [(-.21,.10,'U5'),(.21,-.10,'L1'),(0.,0.,'U3')]:
                if a<6 and n=='U3':continue
                cx,cy=self.project((px,py,.009))
                color=GOLD if n=='U3' else MINT
                hw=90 if n=='U3' else 53
                dr.rectangle((cx-hw,cy-hw,cx+hw,cy+hw),outline=color,width=4)
                dr.rectangle((cx-hw,cy-hw-36,cx-hw+62,cy-hw),fill=DARK)
                self.label(dr,cx-hw+10,cy-hw-19,n,24,color)
                hx=int(1570+px*548/.66)
                hy=int(431-py*382/.46)
                dr.rectangle((hx-30,hy-30,hx+30,hy+30),outline=WHITE,width=2)
                self.label(dr,hx-24,hy-51,n,22)
            self.label(dr,1297,762,'三个器件采用不同的模拟发热功率',24,MUTED)
            self.label(dr,1297,831,'最高温区域落在 U3' if a>6 else '采集温度分布',31,GOLD)
        return self.header(im,i,1,'定位热点','从模拟热场选出待检查区域，故障原因仍需确认',f'最高温   {p:.1f} °C')

    def draw_scan(self,i,p,a):
        post=p=='confirm'
        state='after' if post else 'before'
        ratios=self.info['post' if post else 'pre']
        if p=='profile':
            im=self.board(i,([.009,-.05,.005],.038,83,-26))
            dr=ImageDraw.Draw(im)
            x,y=self.project((*self.xy[self.k],.00175))
            dr.ellipse((x-114,y-119,x+114,y+119),outline=RED,width=5)
            x0,y0=1310,151
            dr.rounded_rectangle((x0,y0,1862,878),12,fill=DARK,outline=(63,92,107),width=2)
            self.label(dr,x0+34,209,'36 号焊盘的深度剖面',31)
            self.label(dr,x0+34,268,'相对目标高度',24,MUTED)
            depth=self.inspection['before']
            cx,cy=depth['centres'][self.k]
            for idx,col in ((self.k-1,MUTED),(self.k,RED)):
                u,v=depth['centres'][idx]
                line=(depth['heights'][v-29:v+30,u-1:u+2].max(1)-.0008)/.0026
                pts=[(x0+38+8*j,round(642-286*max(0.,v))) for j,v in enumerate(line)]
                dr.line(pts,fill=col,width=5)
            dr.line((x0+37,642,x0+502,642),fill=MUTED,width=2)
            dr.line((x0+37,413,x0+502,413),fill=GOLD,width=3)
            self.label(dr,x0+40,388,'80% 门槛',22,GOLD)
            self.label(dr,x0+35,705,f'35 号   {ratios[self.k-1]:.0%}',27,MUTED)
            self.label(dr,x0+300,705,f'36 号   {ratios[self.k]:.0%}',27,RED)
            self.label(dr,x0+35,808,'欠量，暂缓贴片',36,RED)
            return self.header(im,i,9,'定位欠量','用相邻焊盘作参照，比较膏体的峰值高度','未达高度门槛',True)
        im=self.board(i,([.026,0,0],.194,90,-90))
        dr=ImageDraw.Draw(im)
        n=min(40,int(40*a/(2.4 if post else 4.5)))
        for idx in order[:n]:
            x,y=self.project((*self.xy[idx],.002))
            w,h=(19,52) if idx//10%2 else (52,19)
            color=MINT if ratios[idx]>=GATE else RED
            dr.rectangle((x-w,y-h,x+w,y+h),outline=color,width=4)
            if ratios[idx]<GATE:
                dr.ellipse((x-48,y-65,x+48,y+65),outline=RED,width=4)
                dr.line((x,y-65,x,y-189),fill=RED,width=4)
                dr.rounded_rectangle((x-99,y-236,x+99,y-181),8,fill=DARK,outline=RED,width=2)
                self.label(dr,x,y-209,'36 号欠量',27,RED,'mm')
        count=sum(ratios[k]>=GATE for k in order[:n])
        dr.rounded_rectangle((1330,128,1860,905),12,fill=DARK,outline=(63,92,107),width=2)
        self.label(dr,1369,193,'补膏后复检' if post else '逐点深度检查',36)
        self.label(dr,1369,267,'峰值高度占目标的比例',24,MUTED)
        for row in range(4):
            for j in range(10):
                v=ratios[order[10*row+j]]
                x=1371+j*45
                y=408+row*113
                dr.rectangle((x,y-84,x+30,y),fill=FILL)
                if row*10+j<n:
                    dr.rectangle((x,y-round(v*83),x+30,y),fill=MINT if v>=GATE else RED)
            dr.line((1370,y-67,1810,y-67),fill=GOLD,width=2)
        self.label(dr,1370,800,'黄色线为 80% 高度门槛',24,GOLD)
        self.label(dr,1370,857,f'已检查 {n:02d}    通过 {count:02d}    异常 {n-count:02d}',24)
        return self.header(im,i,10 if post else 9,'复检放行' if post else '检测锡膏',
            '重新检查所有焊盘，全部通过后才允许贴片' if post else '虚拟深度相机测量膏体高度，按焊盘位置逐一判断',
            f'通过   {count:02d} / 40',n!=count)

    def dosing(self,i,d,age):
        n=sum(v>0. for v in d['aliquots'])
        im=self.board(i,shot(d,age))
        dr=ImageDraw.Draw(im)
        x,y=1622,118
        dr.rounded_rectangle((x,y,x+250,y+275),12,fill=DARK,outline=(65,99,114),width=2)
        self.label(dr,x+21,y+29,"点膏路径",24)
        self.label(dr,x+229,y+29,f"{n}/40",25,MINT,'rm',True)
        for idx,(xx,yy) in enumerate(self.xy):
            u,v=round(x+125+xx*1740),round(y+157-yy*1740)
            w,h=(4,12) if idx//10%2 else (12,4)
            col=GOLD if idx==d['target'] else MINT if d['aliquots'][idx]>0 else (68,88,100)
            dr.rounded_rectangle((u-w,v-h,u+w,v+h),radius=2,fill=col)
        self.label(dr,x+125,y+155,'U3',30,MUTED,'mm',True)
        m=d['row']
        desc='B 臂将点膏针头移至首排焊盘上方'
        if m:
            desc=['','','第 2 排    只有针尖位置和高度同时达标，阀门才会打开',
                '第 3 排    出膏时同步升针，再关阀、抬针、平移',
                '第 4 排    记录各点的开阀时长和沉积量'][m]
            if m==1:desc='第 1 排    观察针尖下降、挤出锡膏和抬针的过程'
        if d['phase']=='点膏后':desc='40 个位置均已走过，贴片前还要检查实际沉积结果'
        return self.header(im,i,8,'逐点挤锡膏',desc,f'已到达   {n:02d} / 40')

    def orient(self,i,d,p,a):
        pt=d['part']
        if p=='tray': pose=([-.44,.17,.012],.187,90,-77)
        if p=='pickup': pose=([-.44,.17,.042],.30,60,-31)
        if p=='align': pose=([-.329,.12,.119],.37,75,-30)
        if p=='rotate': pose=([pt[0]+.026,pt[1],pt[2]+.007],.179,85,-46)
        if p=='place':
            pose=([-.125,.04,.09],.58,114,-30) if a<.92 else ([.0,.0,.022],.207,79,-36)
        im=self.board(i,pose)
        dr=ImageDraw.Draw(im)
        angle=d['yaw']
        if p in ('tray','rotate'):
            m=self.data.xmat[self.m.body('new_chip').id].reshape(3,3)
            x,y=self.project(np.array(pt)+m@np.array([-.0286,.0286,.0061]))
            dr.ellipse((x-31,y-31,x+31,y+31),outline=GOLD,width=5)
            x0,y0=1392,180
            dr.rounded_rectangle((x0,y0,1850,829),12,fill=DARK,outline=(63,92,107),width=2)
            self.label(dr,x0+35,248,'第一引脚方向',31)
            self.label(dr,x0+35,304,'由芯片刚体姿态计算',24,MUTED)
            cx,cy=1621,511
            dr.rectangle((cx-113,cy-113,cx+113,cy+113),outline=MINT,width=4)
            dr.ellipse((cx-100,cy-100,cx-66,cy-66),outline=MINT,width=3)
            rad=math.radians(angle)
            def rotate(a,b):
                return (cx+int(a*math.cos(rad)+b*math.sin(rad)),cy+int(b*math.cos(rad)-a*math.sin(rad)))
            dr.line([rotate(u,v) for u,v in [(-107,-107),(107,-107),(107,107),(-107,107),(-107,-107)]],fill=GOLD,width=4)
            px,py=rotate(-83,-83)
            dr.ellipse((px-11,py-11,px+11,py+11),fill=GOLD)
            self.label(dr,x0+45,716,'目标方向',24,MINT)
            self.label(dr,x0+272,716,'当前方向',24,GOLD)
            self.label(dr,x0+46,772,f'角度差     {abs(angle):.1f}°',31,WHITE)
        if p=='place':
            return self.header(im,i,12,'贴装芯片','特意保留少量位置和角度偏差，用于观察回流时的归正','夹持已释放' if d['placed'] else 'A 臂搬运')
        return self.header(im,i,11,'校正方向',{'tray':'新芯片在供料盘内转了 90°，先确定第一引脚方向','pickup':'镊子夹住器件两侧，垂直提离供料盘',
            'align':'将芯片移至板面上方，留出转动空间','rotate':'末端根据角度差反向转动，使第一引脚与目标方向一致'}[p],
            f'方向偏差   {abs(angle):.1f}°')

    def compare(self,i):
        if self.summary is None:
            # Matched pose before and after reflow.
            ids=(self.stage[9]-1,len(self.meta)-1)
            pair=[self.rgb(a,([0,0,.01],.171,90,-79)).crop((565,61,1355,841)) for a in ids]
            self.summary=(ids,pair)
        ids,images=self.summary
        im=self.base.copy()
        dr=ImageDraw.Draw(im)
        for j,(t,img) in enumerate(zip(ids,images)):
            x=112+908*j
            im.paste(img.resize((776,762)),(x,173))
            self.label(dr,x,124,['贴装后','冷却后'][j],31)
            self.label(dr,x+776,124,f"中心偏差   {self.cr[t]:.2f} mm      角度差   {abs(self.meta[t]['yaw']):.2f}°",27,GOLD if j==0 else MINT,'rm')
            dr.line((x+367,554,x+409,554),fill=GOLD,width=2)
            dr.line((x+388,534,x+388,574),fill=GOLD,width=2)
        return self.header(im,i,15,'同视角复核','读取冷却后的模型位置，不能据此判断实际焊接质量','模型显示尺度')

    def draw(self,i):
        d=self.meta[i]
        p=d['phase']
        j=d['step']
        a=(i-self.start[p])/30
        age=(i-self.stage[j])/30
        if p=='locate': return self.locate(i,a)
        if p in ('scan','confirm','profile'): return self.draw_scan(i,p,a)
        if p in ('return','retract','topup'):
            xy=self.xy[self.k]
            pose=([*xy,.005],.034,92,-31) if p=='topup' else ([.04,-.03,.04],.264,72,-27)
            im=self.board(i,pose)
            dr=ImageDraw.Draw(im)
            x,y=self.project((*xy,.00083))
            if p=='topup':
                dr.line((x-40,y+101,x,y+68,x+40,y+101),fill=DARK,width=7)
                dr.rounded_rectangle((x-76,y+112,x+76,y+169),8,fill=DARK)
                self.label(dr,x,y+140,'36 号',31,GOLD,'mm')
            return self.header(im,i,10,'局部补膏','根据深度检查结果返回 36 号位置，补足缺少的锡膏',
                          f"模拟出膏量   {d['aliquots'][self.k]:.0%}")
        if p in RACK and j==8: return self.orient(i,d,p,a)
        if p=='comparison': return self.compare(i)
        if j==7:return self.dosing(i,d,age)
        if j==0:
            return self.header(self.board(i,([0,0,.009],.264-.012*a,77+2*a,-51)),i,1,'选定返修区','云端规划采用预设场景，边缘端接收 U3 的返修任务','U3    /    QFP-40')
        if j==3:
            im=self.board(i,([-.017,0,.014],.194,107,-38))
            self.graph(ImageDraw.Draw(im),1452,137,self.trace[self.stage[3]:self.stage[4]],i-self.stage[3],2.1,'芯片横移',f"{d['offset']+0.:.2f} mm".replace('-0.00','0.00'),-.75)
            return self.header(im,i,4,'触探回弹','镊子撤开后，观察芯片在弹簧阻尼模型中的回弹','0.25 倍速')
        if j==10 and d['slow']:
            im=self.board(i,([.016,0,.009],.175,90,-44))
            dr=ImageDraw.Draw(im)
            self.graph(dr,1444,135,self.cr[self.t0:self.t1],i-self.t0,1.18,'中心偏差',f'{self.cr[i]:.3f} mm')
            self.label(dr,1496,451,f"角度差    {abs(d['yaw']):.2f}°",31,GOLD)
            return self.header(im,i,14,'回流自对中','平均焊盘温度达到模型阈值后，等效恢复力带动芯片回正','0.25 倍速')
        im=super().draw(i)
        title,desc,right=caption(d,age)
        if j==10:
            # Use simulation time for the post-slow-motion camera and caption.
            if d['fan']:
                im=self.board(i,([0,0,.013],.186,94,-56) if d['t']<158.3 else ([0,.03,.17],1.52,89,-29))
                desc='撤走热风枪，冷却后再比较芯片的位置'
            elif i>=self.t1:
                desc='继续跟踪温度分布，全程由本地模型计算'
        return self.header(im,i,[1,2,3,4,5,6,7,8,12,13,14][j],title,desc,right)

    def proof(self):
        times=[2,9,16,22,31,36,40,46,51,54,66,73,79,91,102,109,115.6,118,122,126,132.8,136,141,143,144.8,147,150,155,160,163,168,172,175,180]
        for n,t in enumerate(times):
            im=self.draw(int(t*30))
            im.resize((864,486),Image.Resampling.LANCZOS).save(BASE/f'k{n}.jpg',quality=94)
            if n%9==0: sheet=Image.new('RGB',(3*496,3*279))
            sheet.paste(im.resize((496,279),Image.Resampling.LANCZOS),(n%3*496,n%9//3*279))
            if n%9==8 or n==len(times)-1:sheet.save(BASE/f'proof{n//9}.jpg',quality=92)

if __name__=='__main__':
    edit=Edit()
    try:
        if '--proof' in sys.argv: edit.proof()
        else: edit.render(BASE/'robot.mp4')
    finally:
        edit.ren.close()

