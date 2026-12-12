from zones import *
from pathlib import Path
from PIL import Image
import networkx as nx
origc=np.asarray(Image.open('texture_0.png'))
def sample(uvs):
 x,y=(np.clip(uvs,0,.99999)*4096).astype(int).T
 return origc[4095-y,x]
def outer(mask):
    ec=np.bincount(le[mask[lf]],minlength=len(e))
    gr=nx.Graph()
    gr.add_edges_from(e[ec==1].tolist())
    return [z for z in sorted(nx.cycle_basis(gr),key=len,reverse=True)]
_,cut=comps(len(f),lf[pair])
x,y,z=cp.T
face=(shell==4)&(cut==4)
pre=face.copy()
def showcut(mm):
    cycles=outer(mm)
    print(len(cycles))
    for i,c in enumerate(cycles[:10]):print(i,len(c),bounds(v[c]))
    return cycles
eyeframe=(abs(abs(x)-.641)/.50)**2+((z-4.979-.13*(abs(x)-.64))/.276)**2<1
mframe=(x/.53)**2+((z-3.84)/.226)**2<1
outerface=face&~((eyeframe|mframe)&(y<-1.04))
def largest(mask):
    ok=mask[lf[pair]].all(axis=1)
    _,lab=comps(len(f),lf[pair[ok]])
    return lab==Counter(lab).most_common(1)[0][0]
clean=largest(outerface)
if __name__=='__main__':
    for j,cy in enumerate(showcut(clean)):
      if v[cy,1].max()<-1:
        print('CY',j)
        print(' '.join(str(i)+':'+','.join('%.3f'%p for p in v[i]) for i in cy))

