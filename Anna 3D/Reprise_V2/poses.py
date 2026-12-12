from look import *
import copy
from scipy.spatial.transform import Rotation
def evaluate(meshes,blend,jaw=0):
    ms=copy.deepcopy(meshes)
    for m in ms:
        vv=m['V']
        for k,w in blend.items():
            for i,d in m['K'].get(k,{}).items():vv[i]+=w*d
        pivot=np.array([0,-.41,4.31])
        djaw=Rotation.from_euler('x',jaw).apply(vv-pivot)+pivot-vv
        for i in range(len(vv)):
            w=m['W'].get(i,{m['B']:1.})
            vv[i]+=djaw[i]*(w.get('Jaw',0.)+w.get('Tongue',0.))
    return build(ms)
if __name__=='__main__':
 ms=get('stage3')
 for b,j,lab in [({},0,'base'),({'Part':1},.168,'a'),({'Part':.36,'Smile.L':1,'Smile.R':1,'UpperLift':.51},.059,'smile'),({'Purse':1},.034,'u'),({'Round':.97,'Part':.68},.1,'o'),({'Stretch':.94,'Part':.54},.035,'e'),({'Bite':1},.044,'f'),({'Part':.75,'TipUp':1},.081,'l')]:
    dt=evaluate(ms,b,j)
    frame(dt,lab+'a.jpg',560,348,(0,-1.87,3.738),1.35,0)
    if lab in ('u','a','smile'):frame(dt,lab+'s.jpg',600,430,(0,-1.87,3.738),1.55,53)
 frame(build(ms[6:]),'chic.jpg',740,390,(0,-1.54,3.794),.9,25,16,mode=3)

