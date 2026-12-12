import numpy as np
from collections import Counter,defaultdict
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
a=np.load("anna.npz")
globals().update(a)
np.set_printoptions(precision=4,suppress=True,linewidth=130)
deg=np.diff(np.r_[f,len(l)])
lf=np.repeat(np.arange(len(f)),deg)
ln=np.arange(len(l))+1
ln[f+deg-1]=f
t3=l[t]
edges=np.bincount(le,minlength=len(e))
order=np.argsort(le)
st=np.cumsum(edges)-edges
pair=order[st[edges==2,None]+np.arange(2)[None]]
orient=l[pair[:,0]]==l[pair[:,1]]
dire=np.where(edges==2)[0][orient]
def comps(n,ev):
    return connected_components(coo_matrix((np.ones(len(ev)),ev.T),shape=(n,n)),directed=False)
def bounds(pts):return np.array([np.min(pts,axis=0),np.max(pts,axis=0)]).ravel()
def edgecomps(ed):
    ids,ev=np.unique(e[ed],return_inverse=True)
    ev=ev.reshape(-1,2)
    g,part=comps(len(ids),ev)
    out=[]
    for i in range(g):
        vs=ids[part==i];es=ed[part[ev[:,0]]==i];out.append((len(es),len(vs),np.linalg.norm(v[e[es,0]]-v[e[es,1]],axis=1).sum(),vs,es))
    return sorted(out,reverse=True,key=lambda s:s[2])
borders=edgecomps(np.where(edges==1)[0])
fault=edgecomps(np.r_[np.where(edges>2)[0],dire])
k,vc=comps(len(v),e);fc=vc[l[f]]
un=np.where(l[le.argsort()] == e[le[le.argsort()],0],0,1)
uvpairs=np.where((l==e[le,0])[:,None],np.c_[uv,uv[ln]],np.c_[uv[ln],uv])
uvsep=np.linalg.norm(uvpairs[pair[:,0]]-uvpairs[pair[:,1]],axis=1)>1e-6
seams=np.flatnonzero(edges==2)[uvsep]
k2,uf=comps(len(f),lf[pair[~uvsep]])
k3,shell=comps(len(f),lf[order[np.arange(len(order)-1)[:,None]+[0,1]]][np.diff(le[order])==0])
def area2d(p): 
    x,y,z=p[:,0],p[:,1],p[:,2]
    return ((y-x)[:,0]*(z-x)[:,1]-(y-x)[:,1]*(z-x)[:,0])*0.5
ta=area2d(uv[t])
ta3=np.linalg.norm(np.cross(v[t3[:,1]]-v[t3[:,0]],v[t3[:,2]]-v[t3[:,0]]),axis=1)*0.5
dens=np.sqrt(abs(ta)/ta3)*4096
if __name__=='__main__':
    print('cc',k,'edge cc',k3,'uv cc',k2,'seams',len(seams), 'bad directions',dire)
    for i,nv in Counter(vc).most_common(28):
        print('c',i,nv,(fc==i).sum(),'edges per face',Counter(edges[vc[e[:,0]]==i]),bounds(v[vc==i]))
    print('boundary components',len(borders),Counter(np.bincount(e[edges==1].ravel())))
    for i,(ne,nv,length,vs,es) in enumerate(borders[:55]):print('b',i,ne,nv,round(float(length),4),bounds(v[vs]),'on',set(vc[vs].tolist()))
    print('not manifold or flipped')
    for i,(ne,nv,length,vs,es) in enumerate(fault):print('fault',i,ne,nv,round(float(length),4),bounds(v[vs]),'on',set(vc[vs].tolist()))
    print('nearest vertex distances',np.percentile(cKDTree(v).query(v,k=2)[0][:,1],[0,1,25,50,95,100]),'identical',len(v)-len(np.unique(v,axis=0)))
    print('UV area',ta.min(),ta.max(),abs(ta).sum(),'neg',np.sum(ta<0),'null',np.sum(abs(ta)<1.e-12),'density',np.percentile(dens,[0,5,25,50,75,95,100]),'3D min',ta3.min())
    print('by chart')
    for i,tot in Counter(uf).most_common(20):print(i,tot, bounds(v[l[uf[lf]==i]]), bounds(uv[uf[lf]==i]),round(float(area[uf==i].sum()),2))
    print('valences',Counter(np.bincount(e.flatten())))
    from PIL import Image
    from glob import glob
    for fn in glob("*.png"):
        im=Image.open(fn)
        print(fn,im.mode,im.getextrema())
