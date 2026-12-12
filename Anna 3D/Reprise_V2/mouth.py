from eyes import *
def jw(w):
 w=sat(w)
 return {'Head':1-w,'Jaw':w}
def lips(ob,mask):
    seam=next(cy for cy in outer(mask) if v[cy,1].max()<-1.5 and np.mean(v[cy,2])<4.0)
    N=48
    ts=np.linspace(-1,1,N+1)
    profile=[0,.20,.45,.7,.87,1.]
    line=interp(profile,[3.835,3.844,3.839,3.835,3.835,3.839])
    bow=interp(profile,[3.954,3.976,3.941,3.892,3.852,3.839])
    low=interp(profile,[3.68,3.683,3.699,3.745,3.8,3.839])
    depth=interp(profile,[2.008,2.005,1.979,1.929,1.879,1.843])
    upperrim=interp(profile,[2.11,2.097,2.047,1.977,1.911,1.844])
    lowerrim=interp(profile,[1.981,1.964,1.91,1.877,1.844,1.842])
    paired={}
    def deform(t,top,fall,q,inner=0.):
        a=abs(t);mid=1-a*a
        s=1 if top else -1
        strength=fall*(1-inner)
        keys={'Part':np.array([-.017*t,-.012*mid,s*(.057 if top else .032)*mid])*strength,
              'Stretch':np.array([.086*t,.018*a,s*.006*mid])*strength,
              'Round':np.array([-.135*t,-.086*(.7+.3*mid),(.012 if top else -.030)*mid**1.45-.047*mid-.029*t*t])*strength,
              'Purse':np.array([-.177*t,-.123*(1-.24*a),(-.033 if top else -.041)*mid-.032*t*t])*strength,
              'Press':np.array([-.012*t,-.013*mid,-s*.026*mid*min(1,q*1.2)])*strength,
              'Bite':np.array([.010*t,(.007 if top else .071)*mid,(.052 if top else -.014)*mid])*strength*(1-.92*smooth(.16,1.10,q)),
              'UpperLift':np.array([0,-.015,.072])*mid*strength*(1 if top else 0),
              'LowerDrop':np.array([0,0,-.080])*mid*strength*(0 if top else 1)}
        for side in (1,-1):
            amt=(.50+.50*side*t)*(.065+.935*a**1.62)*strength
            keys['Smile'+suffix(side)]=np.array([.058*t,.024*a,.091])*amt
            keys['Frown'+suffix(side)]=np.array([.012*t,-.008,-.083])*amt
        return keys
    for top in (True,False):
        cols=['521224','891930','b62740','cb344d','de405b','e74a62','ed5670','ee6075','ea6376','e35a6a','f47b85','ffd4bb','ffccba','fdc5b2'] if top else ['541324','98273b','cb3b52','ed5466','f85d72','fa6676','fd7182','fc7181','fa6d7a','f56a76','f6727c','ed9a93','eda599','f3afa3']
        for j,q in enumerate([0,.035,.085,.17,.29,.4,.47,.55,.64,.81,.96,1.02,1.12,1.33]):
            row=[];cc=[]
            for i,t in enumerate(ts):
                a=abs(t);mid=1-a*a
                X=t*(.373+.013*min(1,q)+.047*smooth(.92,1.33,q))
                Z0=float(line(a));Z1=float((bow if top else low)(a))
                Z=mix(Z0,Z1,min(1.,q))
                if q>1:Z+=(1 if top else -1)*(.151 if top else .108)*(q-1)*mid**.45
                p0=float(depth(a));p1=float((upperrim if top else lowerrim)(a))
                lead=.016 if top else .057
                Y=-mix(p0,p1,min(1.,q))-lead*sin(pi*min(q,1.))*mid**.85
                if q>1:Y+=((.033 if top else .053)*mid+.028*a)*((q-1)/.33)
                if j==0:Z+=(0.0 if top else 0.0)*mid
                if a==1:Z=3.839;Y=-1.843+.032*sm((q-.95)/.38)-.002*sin(pi*min(1,q))
                amount=1-(.64-.35*sm(a))*smooth(.88,1.42,q)
                jawweight=mix(.43,0.025 if top else .965,sm((1-a)*1.65))
                if top or i not in (0,N):
                    idx=ob.add((X,Y,Z),deform(t,top,amount,q),jw(jawweight))
                    if top and a==1:paired[j,i]=idx
                else:idx=paired[j,i]
                row.append(idx)
                color=col(cols[j])
                if j<11:
                    color=mix(color,col('54111f'),smooth(.78,.997,a)*smooth(1.0,.1,q))
                    if not top:
                        g=exp(-((q-.454)/.078)**2)*exp(-(a/.24)**4)
                        color=mix(color,col('fff5ee'),g*.90)
                    if top:color=mix(color,col('f76c7c'),.53*mid*smooth(.1,.75,q))
                elif not top:color=mix(color,col('fdb7a9'),smooth(.34,.79,a))
                cc.append(color)
            if j:ob.join(prev,row,pc,cc,'Levres' if j<12 else 'Satin',flip=top,loop=False)
            else:
                if top:T0=row;CT0=cc
                else:B0=row;CB0=cc
            prev,pc=row,cc
        if top:T=row;CT=cc
        else:B=row;CB=cc
    bridge(ob,seam,T+B[-2:0:-1],CT+CB[-2:0:-1],[0,3.84],mask)
    # volume buccal continu depuis la ligne de contact
    prev=T0+B0[-2:0:-1];pc=CT0+CB0[-2:0:-1]
    for j,(Y0,w,hh,c) in enumerate([(-1.96,.363,.021,'671324'),(-1.91,.361,.069,'6b1b29'),(-1.876,.366,.135,'591424'),(-1.833,.388,.202,'421322'),(-1.735,.427,.236,'310e1b'),(-1.546,.454,.256,'310d1e'),(-1.32,.398,.232,'2b0b19'),(-1.153,.285,.201,'240b19'),(-1.065,.153,.118,'1b0811')]):
        row=[];cc=[]
        for i in range(2*N):
            t=ts[i if i<=N else 2*N-i]
            top=i<=N
            m=1-t*t
            p=(w*t,Y0+(.125*(1-smooth(3,7,j)))*t*t,3.839+hh*(1 if top else -1)*m**.66)
            wg=mix(.43,.02 if top else .93,sm((1-abs(t))*2.5))
            idx=ob.add(p,deform(t,top,1.,0.,smooth(-.55,2.,j)),jw(wg))
            row.append(idx);cc.append(col(c))
        ob.join(prev,row,pc,cc,'Muqueuse',flip=False)
        prev,pc=row,cc
    anchor=ob.add((0,-1.042,3.83),group=jw(.47))
    for i in range(2*N):ob.poly([row[i-1],anchor,row[i]],col('1b0811'),'Muqueuse',flip=False)
def anatomy(ob):
    for i,(X,Y,Z) in enumerate(ob.v):
        a=abs(X)
        if i in ob.groups:continue
        if Z<3.46:
            w=smooth(2.24,3.58,Z)
            if Y<-.75:w=max(w,smooth(2.4,3.15,Z))
            torso=smooth(2.52,1.96,Z)
            ob.groups[i]={'Head':w,'Neck':(1-w)*(1-torso),'Chest':(1-w)*torso}
        if (Y<-.26 and 3.0<Z<4.44):
            movable=smooth(-.30,-1.51,Y)*smooth(.92,.47,a)*smooth(3.04,3.24,Z)
            val=movable*smooth(4.08,3.63,Z)
            if val>.001:ob.groups[i]=jw(val)
            region=smooth(4.25,3.97,Z)*smooth(3.31,3.72,Z)*smooth(.86,.41,a)*smooth(-1.3,-1.68,Y)
            if region>0:
                for s in [-1,1]:
                    w=region*(.5+.5*sm(a/.15)*np.sign(X)*s)
                    ob.shape('Smile'+suffix(s),i,w*np.array([.047*np.sign(X)*sm(a/.38),.016,.061*sm(a/.35)]))
                    ob.shape('Frown'+suffix(s),i,w*np.array([0,0,-.039]))
                ob.shape('Round',i,region*np.array([-.126*X,-.041,-.022]))
                ob.shape('Purse',i,region*np.array([-.175*X,-.052,-.025]))
                ob.shape('Stretch',i,region*np.array([.064*X,0,0]))
        if Y<-1.03 and Z>4.15:
            w=smooth(.07,.31,a)*smooth(1.15,.82,a)*smooth(-1.1,-1.6,Y)
            brow=smooth(5.10,5.26,Z)*smooth(5.84,5.44,Z)*w
            if brow>.001:
                ob.shape('BrowUp'+suffix(X),i,[0,-.012*brow,.106*brow])
                ob.shape('BrowIn'+suffix(X),i,[0,-.013*brow,.104*brow*smooth(.82,.28,a)])
                ob.shape('BrowDown'+suffix(X),i,[-np.sign(X)*.032*brow,0,-.053*brow])
            cheek=smooth(4.20,4.59,Z)*smooth(4.91,4.72,Z)*smooth(.26,.59,a)*smooth(1.24,.90,a)
            if cheek>.001:ob.shape('Smile'+suffix(X),i,[.019*np.sign(X)*cheek,-.02*cheek,.039*cheek])
def facecomplete():
    ob,mask=cutbase()
    lips(ob,mask);anatomy(ob)
    return ob
if __name__=='__main__':
    m=facecomplete()
    dump(ensemble()+[m,eyeball(1),eyeball(-1)],'stage3')

