from mouth import *
def teeth(upper):
    ob=Mesh('Anna.Dents'+('.Haut' if upper else '.Bas'),'UpperTeeth' if upper else 'Jaw')
    r=.331 if upper else .309
    yc=-1.463
    s=1 if upper else -1
    # anatomically curved dental arch with rounded incisal edges
    for side in (-1,1):
        theta=0
        for j,width in enumerate([.104,.084,.079,.073,.072,.072] if upper else [.079,.078,.075,.072,.072,.072]):
            alpha=side*(theta+.5*width/r);theta+=width/r
            X=r*sin(alpha);Y=yc-r*cos(alpha)
            baseZ=(3.814 if upper else 3.775)+s*[0,.007,.002,.005,.010,.012][j]
            length=[.142,.132,.144,.13,.12,.12][j]*(1 if upper else .86)
            strength=(.93-.5*(j/5)**1.25)*(1 if upper else .57)
            for k,(q,sx,sy,light) in enumerate([(0,.74,.42,.88),(.07,.95,.81,1.),(.35,1.,.92,1.),(.77,.90,1.,.79),(1.,.72,.78,.61)]):
                row=[];cc=[]
                for i in range(12):
                    a=2*pi*i/12
                    u=math.copysign(abs(cos(a))**.53,cos(a))*width*.498*sx
                    d=math.copysign(abs(sin(a))**.62,sin(a))*(.033+.003*j)*sy
                    tip=(.010 if j==2 else .003)*abs(cos(a))**2*(1-q)
                    row.append(ob.add((X+cos(alpha)*u-sin(alpha)*d,Y+sin(alpha)*u+cos(alpha)*d,baseZ+s*(length*q+tip))))
                    cc.append(col('fff2e9')*light*strength)
                if k:ob.join(prev,row,pc,cc,'Email',flip=upper)
                else:ob.poly(row,cc,'Email',flip=upper)
                prev,pc=row,cc
            ob.poly(row,cc,'Email',flip=not upper)
    for j,a in enumerate(np.linspace(-1.47,1.47,31)):
        ring=[];colors=[]
        for i in range(12):
            t=2*pi*i/12
            rr=r-.011+.041*cos(t)
            ring.append(ob.add((rr*sin(a),yc-rr*cos(a),3.796+s*(.153+.044*sin(t)))))
            colors.append(col('87353e')*(.9+.1*cos(t)))
        if j:ob.join(prev,ring,pc,colors,'Muqueuse',flip=not upper)
        else:ob.poly(ring,colors,'Muqueuse',flip=not upper)
        prev,pc=ring,colors
    ob.poly(ring,colors,'Muqueuse',flip=upper)
    return ob
def tongue():
    ob=Mesh('Anna.Langue','Tongue')
    for j in range(21):
        u=j/20;h=pi*u
        Y=-1.457-.246*cos(h)
        top=.085*sin(h)**.76
        width=.194*sin(h)**.64
        Z=3.72-.033*cos(h)
        ring=[];colors=[]
        for i in range(32):
            a=2*pi*i/32
            X=width*cos(a)
            z0=Z+top*sin(a)-.012*exp(-(X/.037)**2)*max(0.,sin(a))*sin(h)
            k=smooth(.6,0,u)
            ring.append(ob.add((X,Y,z0),{'TipUp':(0,.006*k,.203*k),'TipFront':(0,-.086*k,.042*k)}) if i==0 or j not in (0,20) else ring[0])
            colors.append(mix(col('681629'),col('e5757c'),(.28+.72*max(0,sin(a)))*(.93-.71*u)))
        if j:ob.join(prev,ring,pc,colors,'Muqueuse')
        prev,pc=ring,colors
    return ob
import math
if __name__=='__main__':
    m=facecomplete()
    ms=ensemble()+[m,eyeball(1),eyeball(-1),teeth(True),teeth(False),tongue()]
    dump(ms,'stage3')
    for o in ms:
        ed=Counter((a,b) for F in o.fs for a,b in zip(F,F[1:]+F[:1]))
        print(o.name,len(o.v),len(o.fs),'reversed',sum(x>1 for x in ed.values()),'multi',sum(ed[(a,b)]+ed[(b,a)]>2 for a,b in ed),'border',sum((b,a) not in ed for a,b in ed))

