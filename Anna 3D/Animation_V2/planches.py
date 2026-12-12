from portrait import Portrait,OUT
from mouvement import *
from PIL import Image,ImageDraw,ImageFont
p=Portrait()
font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',18)
def grid(names,labels,cols,w,h,center,span,filename,angles=False):
    img=Image.new('RGB',(w*cols,(h+38)*((len(names)+cols-1)//cols)),(10,17,33))
    draw=ImageDraw.Draw(img)
    for i,(name,label) in enumerate(zip(names,labels)):
        x=i%cols*w
        y=i//cols*(h+38)
        exp=pose(0,name,live=False) if name in EMOTIONS else pose(0,live=False,override=VISEMES[name])
        view=p.draw(exp,w,h,center,span,angle=42 if (angles and i>=cols) or label=='Trois quarts' else 0,ss=2)
        img.paste(view,(x,y))
        draw.text((x+w/2,y+h+17),label,anchor='mm',font=font,fill=(175,223,255))
    img.save(OUT/(filename+'.png'))
grid(list(EMOTIONS)+['neutral'],['Neutre','Joyeuse','Amusée','Surprise','Songeuse','Triste','Inquiète','Trois quarts'],4,298,322,(0,4.55,1.38),3.83,'05_Emotions')
names=['MBP','FV','A','I','O','OU','U','L']
grid(names*2,names*2,8,184,136,(0,3.79,1.935),1.28,'06_Visemes',True)
p.close()
