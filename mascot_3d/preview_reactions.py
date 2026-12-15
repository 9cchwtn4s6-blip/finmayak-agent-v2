from pathlib import Path
import subprocess as sp,json
target=Path("mascot_3d/reactions")
clips=[("welcome","Приглашение"),("listen","Внимание"),("nod","Кивок"),("weigh","Сравнение"),("guide","Подсказка"),("bounce","Прыжок"),("tap","Стук по стеклу"),("tablet-in","Анкета"),("tablet","Анкета")]
args=["ffmpeg","-v","error","-y","-filter_complex_threads","2"]
steps=[]
for i,(key,title) in enumerate(clips):
    path="static/mr-fund/"+key+".webm"
    args+=["-threads","1","-c:v","libvpx-vp9","-i",path]
    dur=float(sp.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",path]))
    steps.append(f"color=c=0xf5f4f2:size=640x640:rate=30:duration={dur}[bg{i}]")
    steps.append(f"[{i}:v]scale=640:640:flags=lanczos,format=yuva420p,fps=30[v{i}]")
    steps.append(f"[bg{i}][v{i}]overlay=0:-22,drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':fontsize=27:fontcolor=0x2a2520:text='{title}':x=(w-tw)/2:y=558,setsar=1,format=yuv420p[o{i}]")
    audio=f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,apad" if key=='tap' else "anullsrc=channel_layout=stereo:sample_rate=48000"
    steps.append(f"{audio},atrim=duration={dur},asetpts=PTS-STARTPTS[a{i}]")
steps.append(''.join(f'[o{i}][a{i}]' for i in range(len(clips)))+f'concat=n={len(clips)}:v=1:a=1[v][a]')
out=target/"mr-fund-motions.mp4"
sp.run(args+['-filter_complex',';'.join(steps),'-map','[v]','-map','[a]','-threads','3','-c:v','libx264','-preset','veryfast','-crf','16','-movflags','+faststart','-c:a','aac',str(out)],check=True)
sp.run(['ffprobe','-v','error','-show_entries','format=duration,size','-of','csv=p=0',str(out)],check=True)
sp.run(['ffmpeg','-loglevel','error','-y','-ss','5.65','-i',str(out),'-frames:v','1','reference/qa/reactions-check.png'],check=True)
