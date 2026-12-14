"""Map the independently verified network experiment into the closing slide."""
import json
from pathlib import Path

r=Path(__file__).resolve().parent.parent
d=json.loads((r/'scratch/rework-v3/network.json').read_text('utf8'))
c=d['cases']
content=json.loads((r/'scripts/presentation-v3-content.json').read_text('utf8'))
panels=[]
for key,title,note in [
    ('delay','正常通信','反馈延迟：本地4 ms，远程300 ms'),
    ('outage','通信中断0.70秒','远端反馈不可用，本地反馈继续')
]:
    e=c[key+'_edge']['summary']; q=c[key+'_cloud']['summary']
    panels.append({
        'title':title,
        'values':[
            ['指标','本地','远程'],
            ['区域峰值（°C）',f"{e['peakTemperatureC']:.1f}",f"{q['peakTemperatureC']:.1f}"],
            ['停热时刻（s）',f"{e['cutoffTimeS']:.3f}",f"{q['cutoffTimeS']:.3f}"]
        ],
        'widths':[250,150,150], 'note':note
    })
result={
    'title':'同一停热规则，反馈滞后导致额外加热',
    'subtitle':'独立试验：240°C阈值关断，反馈延迟4 ms与300 ms',
    'panels':panels,
    'script':content['slides'][3]['script'],
    'source':'scratch/rework-v3/network.json, cases.delay_edge/delay_cloud/outage_edge/outage_cloud.summary',
    'caveat':'本试验采用单次阈值关断。失联远程保持末次功率且无本地超时关断，为明确实验假设。',
    'notes':[
        '两侧同一ThermalField2D、相同热源轨迹和4ms更新步长，仅改变反馈数据龄期。',
        '独立网络试验控制器为240°C反馈阈值锁存停热，不是MuJoCo主工艺P控制器。',
        '通信中断/远端反馈不可用0.45–1.15模型秒，时长0.70秒。未模拟上行发送或丢包流程。',
        '温度为未标定二维模型区域最高温，不是实物芯片温度或真实网络测速。'
    ]
}
(r/'scratch/rework-v3/slides-build/network-deck-input.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
print('Network slide input generated from current controlled experiment')
