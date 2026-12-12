"""Prévisualisation du même mouvement sur le GLB. Limite de cadence volontaire."""
from portrait import Portrait,OUT
from mouvement import Track,speaking,showcase,smooth
import json,subprocess,time
from PIL import Image
data=json.loads((OUT/'Anna_FR.json').read_text('utf8'))
track=Track(data['rate'],data['spans'])
p=Portrait()
cmd=['ffmpeg','-loglevel','error','-y','-threads','1','-filter_threads','1',
     '-f','rawvideo','-pix_fmt','rgb24','-s','640x640','-r','30','-i','pipe:0',
     '-i',str(OUT/'Anna_FR.wav'),'-af','adelay=300:all=1,apad','-t','20','-pix_fmt','yuv420p',
     '-c:v','libx264','-crf','15','-preset','veryfast','-threads','2','-c:a','aac','-b:a','128k',
     '-movflags','+faststart',str(OUT/'Anna_Demo.mp4')]
with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
    for frame in range(600):
        start=time.monotonic()
        t=frame/30 if frame<180 else (frame-180)/30
        d=speaking(t,track) if frame<180 else showcase(t)
        fade=smooth(t/.25)*(smooth((6-t)/.62) if frame<180 else smooth((14-t)/.49))
        for k,v in d.items():
            d[k]=tuple(a*fade for a in v) if isinstance(v,tuple) else v*fade
        im=p.draw(d,640,center=(0,3.76,0),span=7.87,ss=2)
        proc.stdin.write(im.tobytes())
        time.sleep(max(0,.04-(time.monotonic()-start)))
    proc.stdin.close()
    assert proc.wait()==0
p.close()
