"""Package the presentation, clips, subtitles and inspection notes for local playback."""
import hashlib, json, zipfile
from pathlib import Path

base=Path(__file__).resolve().parents[1]
d=base/'deliverables'
output=base/'EdgeSolder_课堂汇报_v4.zip'
verification=d/'verification'/'v4.json'
report=json.loads(verification.read_text(encoding='utf8'))
with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_STORED) as z:
    for name,entry in report['videos'].items():
        video=d/f'EdgeSolder_{name}_v4.mp4'
        assert hashlib.sha256(video.read_bytes()).hexdigest()==entry['sha256']
        z.write(video,video.name)
        z.write(video.with_suffix('.srt'),video.with_suffix('.srt').name,compress_type=zipfile.ZIP_DEFLATED)
    for asset in ('EdgeSolder_技术精简版_v3.pptx','EdgeSolder_关键分镜_v4.jpg','EdgeSolder_分镜与实验说明_v4.md'):
        z.write(d/asset,asset)
    z.write(verification,'verification/v4.json',compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(output) as z:
    assert len(z.infolist())==10 and z.testzip() is None
    print(output,output.stat().st_size,'bytes',len(z.infolist()),'entries, verified')

