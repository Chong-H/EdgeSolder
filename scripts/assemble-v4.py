"""Reuse unchanged presentation and network clips. Only the robot chapter was re-recorded."""
from pathlib import Path
import json
import subprocess

base=Path(__file__).resolve().parents[1]/'scratch'/'rework-v4'

def join(title,segments,frames):
    paths=[('' if seg=='robot' else '../rework-v3/')+seg+'.mp4' for seg in segments]
    manifest=base/f'{title}.ffconcat'
    manifest.write_text('ffconcat version 1.0\n'+''.join(f"file '{name}'\n" for name in paths),encoding='utf8')
    destination=base/f'{title}.mp4'
    subprocess.run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',str(manifest),
                    '-map','0:v:0','-c','copy','-movflags','+faststart',str(destination)],check=True)
    video=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(destination)]))['streams'][0]
    assert int(video['nb_frames'])==frames and video['r_frame_rate']=='30/1'
    assert abs(float(video['duration'])-frames/30)<.001
    print(title,video['duration'],frames)

if __name__=='__main__':
    frames=json.loads((base/'motion.json').read_text(encoding='utf8'))['frames']
    join('simulation',['robot','network709'],frames+38*30)
    join('master',['card1','card2','robot','card3','network709','card4'],frames+147*30)

