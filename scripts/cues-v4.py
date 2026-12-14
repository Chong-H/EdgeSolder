"""Build narration cues using the recorded robot chapter boundaries."""
import json
from pathlib import Path

root=Path(__file__).resolve().parents[1]/'scratch'
b=root/'rework-v4'
old=json.loads((root/'rework-v3/cues.json').read_text(encoding='utf-8-sig'))
motion=json.loads((b/'motion.json').read_text(encoding='utf-8'))
length=motion['frames']/motion['fps']
lift=next(s['frame'] for s in motion['stages'] if s['stage']==5)/motion['fps']
def shifted(cues,delta):
    return [dict(c,start=round(c['start']+delta,3),end=round(c['end']+delta,3)) for c in cues]

def line(start,end,text):
    return dict(start=round(start+53,3),end=round(end+53,3),text=text)
cues=old[:11]+[
    line(18.42,25.85,'拆旧芯片前，沿四排引脚涂上焊油。等针筒撤离，再用热风加热。'),
    line(26.15,32.48,'热风枪环绕加热。等温度最低的焊盘也达到熔点，再开始触探。'),
    line(32.8,39.2,'现在是四分之一速慢放。镊子靠近旧芯片，接近侧边时再减速。'),
    line(39.3,46.15,'轻触一下，检测到微小位移就退开。看右上角的曲线，芯片微微弹回原位。'),
]+shifted(old[14:31],lift-37.866667)+[
    line(156.4,161.92,'先对准四排引脚和焊盘，再让芯片垂直下降。'),
    line(162.08,167.78,'引脚落在锡膏上，镊子松开。接着直接加热回流。'),
    line(167.97,174.76,'这时焊盘上已经有锡膏，无需再加焊油。注意看锡膏熔化时引脚的位置。'),
    line(174.98,179.5,'控制器跟踪焊盘温度，调节热风枪功率。'),
    line(179.67,183.39,'热风枪撤离，焊点逐渐冷却。'),
    line(183.67,189.42,'对照这两帧。回流前，四十个引脚就已落在对应的焊盘内。'),
]+shifted(old[37:],length-182.9)
assert all(a['end']<=z['start'] for a,z in zip(cues,cues[1:])),[(a,z) for a,z in zip(cues,cues[1:]) if a['end']>z['start']]
assert cues[-1]['end']<=147+length
(b/'cues.json').write_text(json.dumps(cues,ensure_ascii=False,indent=2),encoding='utf8')
print(len(cues),147+length)

