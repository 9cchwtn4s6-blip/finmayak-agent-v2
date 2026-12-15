"""Confirm full alpha and padding for each encoded frame, then gather a reference sheet."""
from pathlib import Path
import subprocess as sp
import time, json
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).parent
clips={"listen":(13,"Внимание"),"nod":(9,"Кивок"),"weigh":(10,"Сравнение"),"guide":(12,"Подсказка"),
       "welcome":(10,"Приглашение"),"bounce":(11,"Прыжок"),"tap":(29,"Касание"),"tablet":(46,"Анкета")}
clips.update(inspect=(15,"Показатель"),reflect=(17,"Сомнение"))
deadline=time.time()+180
target=root.parent/"static"/"mr-fund"
while not (target/"bounce.webm").exists() and time.time()<deadline: time.sleep(2)
w,h=312,316
sheet=Image.new("RGB",(w*5,h*2),"#f5f4f2")
pen=ImageDraw.Draw(sheet)
font=ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf",19)
for i,(k,(sample,caption)) in enumerate(clips.items()):
    video=target/(k+".webm")
    stream=sp.Popen(["ffmpeg","-v","error","-threads","1","-c:v","libvpx-vp9","-i",str(video),"-an","-pix_fmt","rgba","-f","rawvideo","pipe:1"],stdout=sp.PIPE)
    j=0
    while True:
        raw=stream.stdout.read(384*384*4)
        if not raw:break
        frame=Image.frombytes("RGBA",(384,384),raw)
        left,top,right,bottom=frame.getchannel("A").point([0 if i<=8 else i for i in range(256)]).getbbox()
        assert left>0 and top>0 and right<384 and bottom<384 and right-left>=100,(k,j,left,top,right,bottom)
        if j==sample:
            x=i%5*w
            y=i//5*h
            pen.rounded_rectangle((x+7,y+7,x+w-7,y+h-7),17,fill="white")
            thumb=frame.crop((46,62,338,326))
            sheet.paste(thumb,(x+10,y+6),thumb)
            pen.text((x+w//2,y+281),caption,font=font,fill="#302d2b",anchor="mm")
        j+=1
    assert stream.wait()==0 and j>sample
    print(k,j,"alpha OK",flush=True)
sheet.save(root/"reactions"/"contact-sprint.png")
