from style import *
srcEye=Sample(((cut==9)|(cut==12)))
def col(s):return np.array(list(bytes.fromhex(s)),float)
def edgecolor(j,mask):
 return sample(uv[(l==j)&mask[lf]]).mean(axis=0)
skinPick=Sample((shell==4)&(y<-1.05)&(z>4.50)&(z<5.55))
def reproj(ob,indices,colors):
    pts=np.array([ob.v[i][[0,2]] for i in indices])
    xx,zz=pts.mean(0)
    if (zz>5.115 and abs(xx)<.929) or (zz<4.88 and abs(xx)>.52) or abs(xx)<.248:
        info=skinPick(xx,zz)
        if info and uf[info[0]] in [89,179,311]:
            us=[]
            for X,Z in pts:
                r=skinPick(X,Z)
                if r and uf[r[0]]==uf[info[0]] and np.linalg.norm(info[3]-r[3])<.016:
                    us.append(r[3])
                else:
                    j=info[0]; ts=t[tf==j]
                    best=1e8
                    for tix in ts:
                        tri=v[l[tix]][:,[0,2]]
                        try:bc=np.linalg.solve(np.vstack([tri.T,np.ones(3)]),np.array([X,Z,1]))
                        except:continue
                        if abs(bc).sum()<best:
                            best=abs(bc).sum();uu=bc@uv[tix]
                    if best>8:break
                    us.append(uu)
            if len(us)==3:
                dots=sample(np.array(us))
                if np.min(dots[:,0])>105 or abs(xx)<.248:
                    return ob.poly(indices,mat='Anna',uvs=us)
    ob.poly(indices,colors)
def bridge(ob,seam,ring,rc,center,mask,eye=False):
 ids=[ob.idx[i] for i in seam]+ring
 colors=[]
 for i in seam:
    c=edgecolor(i,mask)
    if eye and (c[0]<170 or c[1]>200):c=[250,167,159] if v[i,2]>4.85 else [251,177,166]
    colors.append(c)
 colors+=list(rc)
 coords=np.array([ob.v[j][[0,2]] for j in ids])
 a=np.arange(len(seam));b=np.arange(len(seam),len(ids))
 indices=np.r_[a,b]
 segs=np.stack([indices,np.r_[np.roll(a,-1),np.roll(b,-1)]],1)
 z=triangle.triangulate(dict(vertices=coords,segments=segs,holes=[center]),'pQ')
 if len(z['vertices'])!=len(ids):print('clash',center,len(z['vertices'])-len(ids),z['vertices'][len(ids):]);raise ValueError('bridge')
 for tri in z['triangles']:
    (reproj if eye else Mesh.poly)(ob,[ids[j] for j in tri],[colors[j] for j in tri])
def suffix(s):return '.L' if s>0 else '.R'
R=.398
Ex=.578
Ey=-1.327
Ez=4.97
def eyepoint(s):return np.array([s*Ex,Ey,Ez])
def sphere(X,Z):
 return Ey-sqrt(max(.0001,R**2-(X-Ex)**2-(Z-Ez)**2))
def eyeball(s):
    ob=Mesh('Anna.Oeil'+suffix(s),'Eye'+suffix(s))
    pivot=eyepoint(s)
    # polar axis through the iris, directed at a shared neutral fixation
    tilt=.046*s
    axis=np.array([sin(tilt),-cos(tilt),0]);hvec=np.array([cos(tilt),sin(tilt),0]);up=np.array([0,0,1])
    nseg=72
    for step,alpha in enumerate(np.r_[np.linspace(0,.397,24),.405,.414,np.linspace(.438,pi,23)]):
        pt=[];cc=[]
        for i in range(nseg):
            a=2*pi*i/nseg
            q=pivot+R*(axis*cos(alpha)+sin(alpha)*(hvec*cos(a)+up*sin(a)))
            dx=R*sin(alpha)*cos(a);dz=R*sin(alpha)*sin(a)
            if alpha<.397:
                r=srcEye(s*.598+dx,Ez+dz)
                c=r[1] if r is not None else col('231351')
                if dz>.074:
                    c=mix(c,col('171346'),.89*smooth(.074,.127,dz))
                if dz<-.104:
                    c=mix(c,mix(col('46b8f3'),col('332570'),smooth(.113,.151,-dz)),smooth(.104,.139,-dz))
                if -.01<dz<.076 and .008<dx<.119:
                    shine=((dx-.062)/.035)**2+((dz-.021)/.024)**2
                    if min(c)>135:c=col('4e539d')
                    c=mix(c,col('fcffff'),smooth(1.24,.62,shine))
                if alpha>.352:c=mix(c,col('24164b'),smooth(.35,.397,alpha))
            elif alpha<.405:c=col('201341')
            else:
                c=mix(col('fcfaff'),col('b6b7d2'),.62*smooth(.41,1.14,alpha))
                if alpha<.414:c=col('797597')
            pt.append(ob.add(q) if i==0 or (alpha>.0001 and alpha<pi-.0001) else pt[0])
            cc.append(c)
        if step:ob.join(prev,pt,pc,cc,'Iris')
        prev,pc=pt,cc
    return ob
def eyelids(ob,seam,s,mask):
    side=suffix(s)
    N=36;A=np.linspace(0,1,N+1)
    ks=[0,.10,.25,.42,.56,.73,.89,1.]
    tp=interp(ks,[4.848,4.939,5.009,5.044,5.052,5.044,5.014,4.973])
    bt=interp(ks,[4.848,4.842,4.829,4.817,4.816,4.835,4.896,4.973])
    line=interp(ks,[4.848,4.844,4.846,4.85,4.856,4.875,4.915,4.973])
    xpos=interp([.24,.31,.48,.63,.76,.89,.98,1.09],[-1.78,-1.741,-1.72,-1.699,-1.66,-1.56,-1.48,-1.295])
    upc=[col(q) for q in ['4d3a5d','181334','0b0928','100c29','d17d85','ffc2ac','f6a796','cc7178','b4556c','f6a49a']]
    loc=[col(q) for q in ['a26b72','321931','120b25','241029','e68b91','fbb5a8','fbb2a5','faafa2','fba89f','fcb2a4']]
    # rows from inner rim, through lash contour and skin, to the crease
    spread=[0,0,.016,.039,.045,.051,.057,.062,.066,.070]
    outer=[0,0,.059,.124,.130,.137,.140,.144,.15,.154]
    up=[0,0,.024,.051,.055,.065,.081,.098,.106,.121]
    low=[0,0,.008,.015,.018,.024,.032,.041,.048,.058]
    moves=[1,1,1,1,.99,.95,.8,.53,.48,.28]
    paired={}
    for upper in [True,False]:
        coords=[]
        for j in range(10):
            row=[];cc=[]
            for ii,a0 in enumerate(A):
                a=float(a0)
                taper=sin(pi*a)**.74
                X=.304+.59*a+outer[j]*a**5-spread[j]*(1-a)**3
                Z0=float(tp(a) if upper else bt(a))
                high=(up[j]*(1+.24*a) if upper else -low[j])
                Z=Z0+taper*high+(.050*outer[j]/.154)*a**6
                ybase=float(xpos(X))
                lead=.024+.02*a
                Y=min(ybase-lead, sphere(X,Z)-.036)
                Y=mix(Y,ybase-.005-(.035 if upper else .012)*taper,smooth(3.,9.,j))
                Y-=.026*taper*exp(-((j-3)/2)**2)
                if j==0:Y=sphere(X,Z)+.018
                if j==1:Y=min(Y,sphere(X,Z)-.022)
                if j==0 and ii in (0,N):Z+=.001
                d=float(line(a))-Z0
                closeZ=Z+d*moves[j]
                closeY=min(Y,sphere(X,closeZ)-.027) if j<7 else Y
                if j==0:closeY=sphere(X,closeZ)+.015
                if j==0 and ii not in (0,N):closeZ+=(.002 if not upper else -.002)*taper
                if upper or ii not in (0,N):
                    k=ob.add([s*X,Y,Z],{'Blink'+side:[0,closeY-Y,closeZ-Z],
                        'Wide'+side:[0,-.004*taper*moves[j],(.041 if upper else -.019)*taper*moves[j]],
                        'Squint'+side:[0,-.015*taper*moves[j],(-.018 if upper else .063)*taper*moves[j]]})
                    if upper and ii in (0,N):paired[j,ii]=k
                else:k=paired[j,ii]
                row.append(k)
                c=(upc if upper else loc)[j]
                if not upper and j<=3:c=mix(col('d48a8c'),c,smooth(.13,.54,a))
                if not upper and j>=4:c=mix(col('fcc5b0'),c,smooth(.22,.76,a))
                if upper and j in (7,8):c=mix(col('fba59c'),c,taper)
                if j==0:c=mix(col('d5787f'),c,smooth(.02,.12,a))
                cc.append(c)
            if j:
                if j==1:
                    pc=[mix(col('efbbc0'),col('aaa2c4') if upper else col('fbf6fa'),smooth(0,.15,b)) for b in A]
                    edgec=[mix(col('b36e7e'),col('795c80') if upper else col('edb3b4'),smooth(0,.14,b)) for b in A]
                else:edgec=cc
                ob.join(prev,row,pc,edgec,'Cils' if j<=3 else 'Satin',flip=(upper==(s>0)),loop=False)
            coords.append(row);prev,pc=row,cc
        if upper:U=row;UC=cc;upperrows=coords
        else:L=row;LC=cc;lowerrows=coords
    bridge(ob,seam,U+L[-2:0:-1],UC+LC[-2:0:-1],[.6*s,4.97],mask,True)
def cutbase(mouth=True):
    mask=largest(face&~((eyeframe|(mframe if mouth else False))&(y<-1.04)))
    if not mouth:mask|=np.isin(cut,[11,13])
    obj=Mesh('Anna.Visage','Head').orig(mask)
    fixnose(obj)
    for cy in outer(mask):
        if v[cy,1].max()<-.96 and v[cy,2].min()>4.6:eyelids(obj,cy,int(np.sign(v[cy,0].mean())),mask)
    return obj,mask
if __name__=='__main__':
    m,mask=cutbase(False)
    dump(ensemble()+[m,eyeball(1),eyeball(-1)],'stage2')

