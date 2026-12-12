from base import *
import pickle,sys,os
sys.path.insert(0,'deps')
import triangle
from scipy.interpolate import PchipInterpolator as interp
from math import sin,cos,pi,exp,sqrt
bk=Path(r'C:/Users/Utilisateur/Documents/Dev/ma propre ia locale/Anna 3D/Etapes_V2')
folder=Path(r'C:/Users/Utilisateur/Documents/Dev/ma propre ia locale/Anna 3D')
def mix(a,b,w):return np.array(a)*(1-w)+np.array(b)*w
def sat(x):return min(1,max(0,x))
def sm(x):x=sat(x);return x*x*(3-2*x)
def smooth(a,b,x):return sm((x-a)/(b-a))
def proj(points,cam=(0,0,0),az=0,el=0):
 az,el=np.radians([az,el])
 u=np.array([np.cos(az),np.sin(az),0])
 w=np.array([np.sin(az)*np.cos(el),-np.cos(az)*np.cos(el),np.sin(el)])
 return (points-cam)@np.stack([u,np.cross(w,u),w]).T
class Sample:
 def __init__(self,mask,cam=(0,0,0),az=0,el=0):
    self.j=np.where(mask[tf])[0]
    self.q=proj(v[t3[self.j]],cam,az,el)
    self.mn=self.q[:,:,:2].min(1)
    self.mx=self.q[:,:,:2].max(1)
 def __call__(self,x,z):
    ids=np.where((x>=self.mn[:,0])&(z>=self.mn[:,1])&(x<=self.mx[:,0])&(z<=self.mx[:,1]))[0]
    if not len(ids):return None
    a,b,c=(self.q[ids,:,:2]-[x,z]).transpose(1,0,2)
    cross=lambda p,q:p[:,0]*q[:,1]-p[:,1]*q[:,0]
    weights=np.stack([cross(b,c),cross(c,a),cross(a,b)],1)
    with np.errstate(invalid='ignore',divide='ignore'):weights/=weights.sum(1)[:,None]
    good=(weights>=-1e-6).all(1)
    if not good.any():return None
    ids,weights=ids[good],weights[good]
    depth=(self.q[ids,:,2]*weights).sum(1)
    ii=depth.argmax();j=self.j[ids[ii]];uu=weights[ii]@uv[t[j]]
    return int(tf[j]),sample(uu[None])[0].astype(float),float(depth[ii]),uu
class Mesh:
 def __init__(self,name,basebone):
    self.name=name;self.v=[];self.fs=[];self.uv=[];self.mat=[];self.color=[];self.bone=basebone;self.idx={};self.blend={};self.groups={}
 def add(self,p,keys=None,group=None):
    ii=len(self.v);self.v.append(np.array(p,dtype=float))
    if keys:
        for k,d in keys.items():self.shape(k,ii,d)
    if group:self.groups[ii]=group
    return ii
 def shape(self,k,i,d):
    self.blend.setdefault(k,{})[i]=np.array(d,dtype=float)
 def poly(self,ids,color=(255,255,255),mat='Satin',uvs=None,flip=False):
    ids=list(ids);count=len(ids)
    if len(set(ids))<count:raise ValueError(ids)
    if uvs is None:uvs=np.zeros((count,2))
    color=np.broadcast_to(color,(count,3))
    if flip:ids=ids[::-1];color=color[::-1];uvs=uvs[::-1]
    self.fs.append(ids);self.mat.append(mat);self.color.append(color);self.uv.append(uvs)
 def orig(self,mask):
    self.source=[]
    for i in np.where(mask)[0]:
        ls=np.arange(f[i],f[i]+deg[i])
        ids=[]
        for j in l[ls]:
            if j not in self.idx:self.idx[j]=self.add(v[j])
            ids.append(self.idx[j])
        self.poly(ids,mat='Anna',uvs=uv[ls])
        self.source.append(i)
    self.source=np.array(self.source)
    self.back={idx:i for i,idx in enumerate(self.source)}
    return self
 def join(self,p1,p2,c1,c2,mat='Satin',flip=False,loop=True):
    for j in range(len(p1) if loop else len(p1)-1):
        h=(j+1)%len(p1)
        ids=[p1[j],p2[j],p2[h],p1[h]]
        col=[c1[j],c2[j],c2[h],c1[h]]
        ks=[i for i,a in enumerate(ids) if a not in ids[:i]]
        if len(ks)>=3:self.poly([ids[i] for i in ks],[col[i] for i in ks],mat,flip=flip)
 def pack(self):
    return dict(name=self.name,V=np.array(self.v),F=self.fs,UV=np.concatenate(self.uv),C=np.clip(np.concatenate(self.color),0,255),M=self.mat,B=self.bone,K=self.blend,W=self.groups)
def dump(objects,name):
 with open(name+'.pkl','wb') as out:pickle.dump([ob.pack() for ob in objects],out,protocol=4)
if __name__=='__main__':
 for center,az,el,w,coords in [((.5,-.7,6.8),77,40,2.3,[(406,174),(414,201),(412,220),(385,175),(445,181)]),((.12,2.10,4.17),180,0,1.94,[(399,55),(386,161),(385,239),(389,315),(415,391)])]:
    pick=Sample(shell==1,center,az,el)
    for X,Y in coords:
        j,c,d,u=pick((X-442)*w/884,(237-Y)*w/884);print(j,uf[j],cp[j],c,u)
 for i in [0,1,5]:
    print('colors',i,np.median(sample(uv[shell[lf]==i]),axis=0))

