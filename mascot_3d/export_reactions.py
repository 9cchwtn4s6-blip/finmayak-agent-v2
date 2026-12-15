"""Compile discrete 3D poses into 16fps VP9 transparent loops. Set FFmpeg on PATH."""
import time,os
from pathlib import Path
import subprocess as sp
p=Path(__file__).parent
src=p/"reactions"
out=p.parent/"static"/"mr-fund"
clips={"listen":(1,15),"nod":(16,28),"weigh":(29,50),"guide":(51,66),"welcome":(67,82),"bounce":(83,94)}
clips.update(inspect=(95,110),reflect=(111,128))
def encode(name,first,last):
    frames=list(range(first,last+1))
    # Reverse the actual rig motion to return to the identical transition frame.
    # Brief hold at attention and natural ease into neutral.
    tail=list(reversed(frames[1:-1]))
    if name in {"nod","bounce"}:
        sequence=frames+tail+[first]*4
    else:
        sequence=frames+[last]*2+tail
    path=lambda i: src/("pose_%04d.png"%i)
    deadline=time.time()+900
    while not path(last).exists() and time.time()<deadline:
        time.sleep(2)
    time.sleep(.8)
    proc=sp.Popen(["ffmpeg","-v","error","-y","-threads","2","-framerate","16","-f","image2pipe","-c:v","png","-i","pipe:0","-vf","format=yuva420p","-pix_fmt","yuva420p","-c:v","libvpx-vp9","-deadline","good","-cpu-used","4","-threads","2","-b:v","0","-crf","20","-row-mt","1","-auto-alt-ref","0",str(src/(name+".webm"))],stdin=sp.PIPE)
    proc.communicate(b''.join(path(i).read_bytes() for i in sequence))
    if proc.returncode:raise ValueError(name)
    from PIL import Image
    imgs=[Image.open(path(i)).convert("RGBA") for i in sequence]
    imgs[0].save(out/(name+".webp"),save_all=True,append_images=imgs[1:],duration=[62,63]*(len(imgs)//2),loop=0,quality=88)
    os.replace(src/(name+".webm"),out/(name+".webm"))
    print(name,len(sequence)/16,flush=True)
for k,interval in clips.items():
    if len(os.sys.argv)==1 or k in os.sys.argv[1:]: encode(k,*interval)
