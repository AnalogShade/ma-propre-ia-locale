from geo import *
cent=v[t3].mean(axis=1)
ce=v[e].mean(axis=1)
cp=np.add.reduceat(v[l],f,axis=0)/deg[:,None]
def zones(p):
 x,y,z=p.T
 return {'torse':(z<3.45)&(abs(x)>1.7),'bouche':(abs(x)<.5)&(z>3.6)&(z<4.1)&(y<-1.42),'oeil -':(x> -1.19)&(x<-.22)&(z>4.74)&(z<5.17)&(y<-1.3),'oeil +':(x<1.19)&(x>.22)&(z>4.74)&(z<5.17)&(y<-1.3),'nez':(abs(x)<.34)&(y<-1.7)&(z>4.12)&(z<4.53),'front':(abs(x)<.68)&(y<-1.55)&(z>5.25)&(z<5.96)}
if __name__=='__main__':
 for i,tot in Counter(shell).most_common(30):print('shell by edge',i,tot, bounds(v[l[shell[lf]==i]]),round(float(area[shell==i].sum()),3),'uv',Counter(uf[shell==i]).most_common(3))
 print('negative uv at',cent[ta<0])
 print('flipped',ce[dire])
 print('tiny',cent[ta3<1e-7])
 for (key,face),ed,tr in zip(zones(cp).items(),zones(ce).values(),zones(cent).values()):
    print(key,face.sum(), 'tri/quads',np.bincount(deg[face])[3:], 'edges',np.bincount(edges[ed]),'seam',ed[seams].sum(),'uv',np.unique(uf[face]).size,'dens',np.percentile(dens[tr],[5,50,95]),'neg',(ta[tr]<0).sum(),'shells',dict(zip(*[s.tolist() for s in np.unique(shell[face],return_counts=True)])))
 for i in np.r_[np.flatnonzero(edges>2),dire]:
    print('fault edge',i,edges[i],ce[i],'shells',shell[lf[le==i]],'uv',uf[lf[le==i]])
