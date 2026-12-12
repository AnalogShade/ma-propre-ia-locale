from meshlib import *
def relabel(ob,fi,col,mat='Satin'):
    j=ob.back[fi];ob.mat[j]=mat;ob.color[j]=np.array(col)
def hair_make():
    keep=(np.isin(shell,[1,2,3,8,10,11]))&(~np.isin(np.arange(len(f)),[13603,13604,14522]))
    obj=Mesh('Anna.Chevelure','Head').orig(keep)
    # A twisted ribbon edge is split along its hidden underside.
    j=obj.back[5559];old=obj.idx[5278];obj.fs[j][0]=obj.add(v[5278])
    for i in obj.source:
        if i==8810:relabel(obj,i,[[16,31,85],[11,24,74],[11,25,76],[15,28,86]])
        if i==8760:
            relabel(obj,i,[[21,32,94],[14,26,77],[11,24,74],[16,31,85]])
    # Follow the narrow raised strip on the back of the bob.
    border=outer(shell==1)[4]
    center=v[border[7:27]]
    other=v[np.r_[border[7::-1],border[38:26:-1]]]
    highlight=set()
    for ix in range(1,18):
        for ed in (border[7+ix:9+ix],[border[(7-ix)%39],border[(6-ix)%39]]):
            idx=np.where(np.all(np.sort(e,1)==np.sort(ed),axis=1))[0]
            if not idx.size:continue
            highlight.update(lf[le==idx[0]].tolist())
    for ii in list(highlight):
        vs=l[f[ii]:f[ii]+deg[ii]]
        for a in vs:
            if a not in border and v[a,2]<4.45:highlight.update(lf[l==a].tolist())
    for i in highlight:
        col=[]
        for vx in l[f[i]:f[i]+deg[i]]:
            X,Y,Z=v[vx]
            w=smooth(3.08,3.58,Z)*smooth(4.58,4.46,Z)
            t0=float(np.interp(Z,center[:,2],center[:,0]))
            t1=float(np.interp(Z,other[:,2],other[:,0]))
            frac=sat((X-t1)/max(.015,t0-t1))
            c=mix([44,34,122],[169,89,244],w*(.06+.94*max(0,1-abs(frac-.53)*2.05)))
            col.append(c)
        relabel(obj,i,col)
    # Replace the floating, intersecting lining by an attached continuation.
    seam=outer(shell==1)[0][44:74]
    ori=[obj.idx[i] for i in seam]
    def contactcolor(j):
        cs=sample(uv[(l==j)&(shell[lf]==1)])
        return np.median(cs,0)
    oldc=[contactcolor(i) for i in seam]
    coords=[[np.arctan2(v[j,0],v[j,1]+.55)*1.4,v[j,2]] for j in seam]
    def append(ang,h):
        r=1.4+.12*sm(-ang)-.075*sm(h-4.22)
        ori.append(obj.add((r*sin(ang),r*cos(ang)-.55,h)))
        oldc.append(mix([38,25,94],[20,18,62],sm(h-4)))
        coords.append([ang*1.4,h])
    for ang in np.linspace(.56,-1.29,19):append(ang,5.17-.2*ang**2)
    count=len(ori)
    for zz in np.arange(3.94,5.13,.127):
        for ang in np.arange(-1.18,.53,.107):
            if zz<5.09-.23*ang**2 and zz>3.99+.85*max(0,-ang-.52)+.96*max(0,ang):
                append(ang,zz)
    dd=triangle.triangulate(dict(vertices=coords,segments=np.stack([np.arange(count),np.roll(np.arange(count),-1)],1)),'pQ')
    for tri in dd['triangles']:
        obj.poly([ori[i] for i in tri],[oldc[i] for i in tri])
    for i,(X,Y,Z) in enumerate(obj.v):
        lower=smooth(5.12,2.78,Z)*smooth(.45,1.7,abs(X))
        forelock=smooth(-.94,-1.69,Y)*smooth(5.98,4.36,Z)*smooth(.28,.98,abs(X))
        obj.shape('Sway',i,(.086*lower+.034*forelock,.025*lower*np.sign(X)-.020*forelock,.018*X*lower))
    for k,ids in list(obj.blend.items()):
        obj.blend[k]={i:d for i,d in ids.items() if np.linalg.norm(d)>1e-6}
    return obj
def fixnose(obj):
    xs=v.copy();xs[:,0]*=-1
    d,mir=cKDTree(v).query(xs)
    dictf={tuple(sorted(l[f[i]:f[i]+deg[i]])):i for i in np.where(shell==4)[0]}
    for ii in np.where(np.isin(uf,[297,300,296,298]))[0]:
        sl=slice(f[ii],f[ii]+deg[ii]);mv=mir[l[sl]]
        jj=dictf[tuple(sorted(mv))];slj=slice(f[jj],f[jj]+deg[jj])
        mapped={i:uu for i,uu in zip(l[slj],uv[slj])}
        obj.uv[obj.back[ii]]=np.array([mapped[j] for j in mv])
def ensemble():
    return [hair_make(), Mesh('Anna.Tenue','Chest').orig(shell==0),Mesh('Anna.Implants','Head').orig(np.isin(shell,[6,7,9,12,13,14]))]
if __name__=='__main__':
 obj=Mesh('Anna.Visage','Head').orig(shell==4);fixnose(obj)
 dump(ensemble()+[obj],'stage1')

