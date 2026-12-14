"""Compose the presentation with the master 30 fps physics and network cuts."""
from pathlib import Path
import subprocess, sys, json

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'scratch'/'rework-v3'
sys.path.insert(0,str(ROOT/'mujoco_sim'))
from direct_v3 import Edit

def ff(*args):
    subprocess.run(['ffmpeg','-v','error','-y',*map(str,args)],cwd=BASE,check=True)

settings=['-an','-c:v','libx264','-crf','16','-preset','fast','-g','60','-pix_fmt','yuv420p',
          '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-movflags','+faststart']

def cover_inset():
    # A separate orbit of the actual undersized deposit followed by the correction movement.
    e=Edit()
    xy=e.xy[e.k]
    proc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','904x898',
          '-r','30','-i','-','-vf','scale=1086:1080:out_color_matrix=bt709,setsar=1',*settings,'detail.mp4'],
          cwd=BASE,stdin=subprocess.PIPE)
    try:
        for n in range(540):
            if n<354:
                f=e.start['profile']
                t=n/354
                pose=([*xy,.003],.050-.022*(1-(1-t)**3),63+36*t,-46+19*t)
            else:
                f=e.start['topup']+n-354
                pose=([*xy,.004],.034,99,-27)
            im=e.rgb(f,pose).crop((508,0,1412,898))
            proc.stdin.write(im.tobytes())
    finally:
        proc.stdin.close()
        e.ren.close()
    if proc.wait()!=0:raise RuntimeError('cover inset encoding failed')

def chapter_card(n,seconds,masks):
    # Timed dimming keeps the camera on the passage being discussed.
    filters=[f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0x07141f@0.78:t=fill:enable='between(t,{a},{b})'"
             for x,y,w,h,a,b in masks]
    filters.append('scale=out_color_matrix=bt709,format=yuv420p')
    if n==4:filters.append("fade=out:st=25.5:d=0.5")
    ff('-loop','1','-framerate','30','-i',f'slides/slide-{n:02}.png','-vf',','.join(filters),
       '-frames:v',str(30*seconds),*settings,f'card{n}.mp4')

def combine_names(names,stem,expected):
    manifest=BASE/f'{stem}.ffconcat'
    manifest.write_text('ffconcat version 1.0\n'+''.join(f"file '{name}.mp4'\n" for name in names),encoding='utf8')
    ff('-f','concat','-safe','0','-i',manifest,'-map','0:v:0','-c','copy','-movflags','+faststart',stem+'.mp4')
    fields=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(BASE/f'{stem}.mp4')]))
    v=fields['streams'][0]
    print(stem,v['duration'],v['nb_frames'],v['r_frame_rate'],flush=True)
    assert int(v['nb_frames'])==expected and v['r_frame_rate']=='30/1'

if __name__=='__main__':
    if '--reuse-inset' not in sys.argv:cover_inset()
    ff('-loop','1','-framerate','30','-i','slides/slide-01.png','-i','detail.mp4',
        '-filter_complex','[0:v]scale=out_color_matrix=bt709,format=yuv420p[bg];[1:v]format=yuva420p,fade=in:st=0:d=0.4:alpha=1,fade=out:st=17.5:d=0.5:alpha=1,setpts=PTS+6.5/TB[fg];[bg][fg]overlay=x=834:y=0:eof_action=pass[v]',
        '-map','[v]','-frames:v','750',*settings,'card1.mp4')
    chapter_card(2,28,[(890,288,1020,644,0,11.9),(905,555,950,365,12,15.0),(905,782,950,138,15.03,17.1)])
    chapter_card(3,30,[(665,305,1215,542,0,13.9),(1270,305,611,548,13.95,21.5),(42,852,1833,146,0,20.9)])
    chapter_card(4,26,[(991,300,887,588,0,6.95),(50,890,1830,103,0,12.9)])
    # Normalise the network clip's BT.601 conversion for the project BT.709 master.
    ff('-i','network.mp4','-vf','scale=in_color_matrix=bt601:out_color_matrix=bt709',*settings,'network709.mp4')
    combine_names(['robot','network709'],'simulation',6627)
    combine_names(['card1','card2','robot','card3','network709','card4'],'master',9897)

