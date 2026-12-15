"""Motion design layer for the matching master renders. The rings and the tablet
selection tracker follow the exact 30 fps contact timeline in the master."""
from pathlib import Path
import math, os, sys, subprocess as sp
from PIL import Image,ImageDraw

ROOT=Path(__file__).parent
BUILD=ROOT/"reactions"
OUT=ROOT.parent/"static"/"mr-fund"
RED=(230,47,37)
PAPER=(255,249,245)
INK=(55,48,53)
def clamp(x):
    return min(max(0,x),1)
def cue(frame,clip):
    ink=Image.new("RGBA",(560,560))
    pen=ImageDraw.Draw(ink)
    def color(value,alpha):
        return (*value,round(clamp(alpha)*255))
    def stroke(points,hue,a,width):
        pen.line(points,color(hue,a),width=width,joint="curve")
        for x,y in points:
            r=width*.43
            pen.ellipse([x-r,y-r,x+r,y+r],fill=color(hue,a))
    def circle(x,y,r,hue,a,width):
        pen.ellipse([x-r,y-r,x+r,y+r],outline=color(hue,a),width=width)
    for i,hit in enumerate([24,36] if clip=="tap" else [14,39]):
        f=frame-hit
        if clip=="tap" and 0<=f<14:
            t=f/14
            scale=(1-(1-t)**2)
            a=clamp(1.35-1.42*t)
            x,y=399,271-2*i
            r=10+scale*(32+i*4)
            # Specular moving rim with three directional accents at the unoccluded edge.
            circle(x,y,r,PAPER,.93*a,6)
            circle(x,y,r-1,RED,.84*a,3)
            for theta in [-.91,-.16,.58]:
                d=math.cos(theta),math.sin(theta)
                start=r+7
                end=start+15*math.sin(math.pi*t)**.52
                points=[(x+d[0]*z,y+d[1]*z) for z in [start,end]]
                stroke(points,PAPER,a*.9,6)
                stroke(points,RED,a,4)
        if clip=="tablet" and 0<=f<47:
            k=clamp(f/6)
            a=clamp(f/2)*clamp((47-f)/8)
            x=297+14*i
            y=337+8*i
            # Progress bars follow the display's slight clockwise shift in perspective.
            p1=(257+5*i,y+7);p2=(p1[0]+(30+10*i)*k,p1[1]-k*(5+i))
            stroke([p1,p2],RED,a*.95,4)
            # A compact green check drawn directly onto the tablet, with a bright press pulse.
            if f<11:
                circle(247+i*5,348+9*i,4+12*(1-(1-f/11)**2),RED,(1-f/11),3)
            if f>=3:
                d=clamp((f-3)/4)
                size=6*(1+.2*math.sin(math.pi*d))
                pen.ellipse([x-size,y-size,x+size,y+size],fill=color((13,128,95),a*d))
                if d>.6:stroke([(x-3,y),(x-1,y+2),(x+3,y-3)],PAPER,a,2)
    return ink

def export(name,source,total):
    src=Path(source)
    overlay=BUILD/(name+"-accent")
    overlay.mkdir(exist_ok=True,parents=True)
    for i in range(total):
        cue(i,name).save(overlay/("%03d.png"%i),compress_level=1)
    sound=["-i",str(src/"glass.wav")] if name=="tap" else []
    audio=["-map","2:a","-c:a","libopus","-b:a","64k"] if name=="tap" else []
    vf="[0:v][1:v]overlay=format=rgb,scale=384:384:flags=lanczos,format=yuva420p[v]"
    sp.run(["ffmpeg","-v","error","-y","-filter_complex_threads","1","-threads","2","-framerate","30","-i",str(src/name/"frame_%03d.png"),"-threads","2","-framerate","30","-i",str(overlay/"%03d.png"),*sound,"-filter_complex",vf,"-map","[v]",*audio,"-c:v","libvpx-vp9","-deadline","good","-cpu-used","4","-threads","2","-b:v","0","-crf","20","-row-mt","1","-auto-alt-ref","0",str(BUILD/(name+"-v2.webm"))],check=True)
    print("ready:",name,flush=True)
if __name__=="__main__":
    export("tap",sys.argv[1],68)
    export("tablet",sys.argv[2],92)
