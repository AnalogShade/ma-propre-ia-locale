"""Animation commune à Blender et au lecteur GLB. Temps en secondes, angles en radians."""
from math import sin,cos,pi
from bisect import bisect_right

def smooth(x):
    x=min(1,max(0,x))
    return x*x*(3-2*x)

def mix(a,b,t):
    return {k:a.get(k,0)*(1-t)+b.get(k,0)*t for k in a.keys()|b.keys()}

def both(**values):
    return {k+'.'+s:v for k,val in values.items() for s,v in zip('LR',val if isinstance(val,tuple) else (val,val))}

EMOTIONS={
 'neutral':{},
 'happy':dict(both(Smile=(.96,.9),Squint=.27,BrowUp=(.26,.2)),Part=.32,UpperLift=.52,jaw=.047,roll=.032),
 'amused':dict(both(Smile=(.95,.62),Squint=(.56,.4),BrowUp=(.08,.54)),roll=-.059,yaw=.052,pitch=.022),
 'surprised':dict(both(Wide=1,BrowUp=1),Part=.68,Round=.56,jaw=.122,pitch=-.042),
 'thoughtful':dict(both(BrowDown=(.85,.57),BrowIn=(.02,.19),Squint=(.34,.14)),Press=.32,yaw=-.067,roll=.032,gx=.134,gy=-.085),
 'sad':dict(both(BrowIn=1,BrowDown=.21,Frown=.93,Squint=.26),pitch=.082,roll=.055,gy=.06),
 'worried':dict(both(BrowIn=(.96,.87),BrowDown=.54,Wide=.54,Frown=.76),Part=.17,jaw=.035,pitch=.018,roll=-.037,gx=-.065),
}
VISEMES={
 'rest':{}, 'MBP':dict(Press=.84),
 'FV':dict(Bite=1,ContactFV=1,jaw=.016),
 'A':dict(Part=.92,jaw=.158,LowerDrop=.06),
 'I':dict(Stretch=.87,Part=.41,UpperLift=.23,jaw=.031),
 'E':dict(Stretch=.38,Part=.52,jaw=.074),
 'O':dict(Round=.97,Part=.48,jaw=.099,Cover=.81),
 'OU':dict(Purse=.91,Round=.08,Part=.15,jaw=.033,Cover=.26),
 'U':dict(Purse=.61,Round=.22,Part=.34,jaw=.033,Cover=.19),
 'EU':dict(Purse=.28,Round=.38,Part=.36,jaw=.05),
 'L':dict(Part=.55,TipUp=1,TipFront=.16,jaw=.057),
 'T':dict(Part=.22,TipUp=.82,jaw=.031),
 'S':dict(Stretch=.36,Part=.22,UpperLift=.19,jaw=.016),
 'CH':dict(Round=.25,Purse=.09,Part=.23,jaw=.027),
 'R':dict(Part=.29,jaw=.048)}
PHONES={c:v for v,s in {'MBP':'mbp','FV':'fv','A':'aɑ','I':'ij','E':'eɛæ','O':'oɔ','OU':'uw','U':'yɥ','EU':'œøə','L':'l','T':'tdnɲ','S':'sz','CH':'ʃʒ','R':'ʁrʀkɡgŋ'}.items() for c in s}

class Track:
    def __init__(self,rate,spans):
        self.rate=rate
        self.ends=[]
        self.names=[]
        self.total=0
        onset=0
        for ph,n in spans:
            self.total+=n
            if ph in ('ˈ','ˌ'):
                onset+=n
                continue
            if ph in ('̃','ː','-',' ') and self.ends and (ph!=' ' or n<rate*.085):
                self.ends[-1]=self.total
                continue
            if n+onset:
                self.ends.append(self.total)
                self.names.append(PHONES.get(ph,'rest'))
            onset=0
        if self.ends:self.ends[-1]=self.total

    def sample(self,index):
        if index is None or not 0<=index<self.total:return {},0
        i=bisect_right(self.ends,index)
        def target(j):
            k=self.names[j] if 0<=j<len(self.names) else 'rest'
            return dict(VISEMES[k],speech=float(k!='rest'))
        def margin(j):
            length=self.ends[j]-(self.ends[j-1] if j else 0)
            return min(self.rate*.037,length*(.27 if self.names[j] in ('MBP','FV') else .48))
        start=self.ends[i-1] if i else 0
        end=self.ends[i]
        pose=target(i)
        if index<start+margin(i) and i:
            prev=margin(i-1)
            pose=mix(target(i-1),pose,smooth((index-start+prev)/(prev+margin(i))))
        elif index>end-margin(i) and i+1<len(self.ends):
            pose=mix(pose,target(i+1),smooth((index-end+margin(i))/(margin(i)+margin(i+1))))
        return pose,pose.pop('speech')

def pulse(t,at,duration):
    return smooth((t-at)/.073)*(1-smooth((t-at-.103)/(duration-.103)))

def idle(t):
    # Petites saccades, puis fixation. Les cycles indépendants évitent une boucle courte.
    u=t%13.6
    x=y=0
    for a,b,dx,dy in [(.86,1.48,-.105,-.031),(2.52,2.93,.078,.023),(4.84,6.03,.146,-.047),
          (7.65,8.17,-.087,.082),(9.38,9.65,.06,.01),(11.63,12.52,-.127,-.038)]:
        w=smooth((u-a)/.085)*(1-smooth((u-b)/.108))
        x+=dx*w
        y+=dy*w
    blink=max(pulse(t%15.4,a,d) for a,d in [(1.44,.242),(4.37,.215),(8.13,.254),(8.47,.19),(12.36,.23)])
    phase=t*2*pi/4.36+.21*sin(1.34*t)
    breath=(1-cos(phase))*.5
    return dict(gx=x+.006*sin(5*t),gy=y+.004*sin(3*t),blink=blink,
                pitch=.012*sin(2.31*t)-.009*breath,yaw=.024*sin(1.26*t)+.011*sin(2.16*t),
                roll=.014*sin(1.64*t),Breath=breath,Sway=.21*sin(1.26*t-.58)+.12*sin(2.16*t-.46))

def pose(t,emotion='neutral',strength=1,track=None,index=None,live=True,override=None):
    d=idle(t) if live else {}
    mood=EMOTIONS[emotion] if isinstance(emotion,str) else emotion
    for k,v in mood.items():d[k]=d.get(k,0)+v*strength
    if track is not None:
        mouth,activity=track.sample(index)
        for k in ('Part','Round','UpperLift','Press','jaw'):
            if k in d:d[k]*=1-activity
        for side in 'LR':
            for prefix in ('Smile','Frown'):
                k=prefix+'.'+side
                if k in d:d[k]*=1-.75*activity
        for k,v in mouth.items():d[k]=d.get(k,0)+v
        d['pitch']=d.get('pitch',0)+.012*sin(7*t)*activity
    if override:d.update(override)
    pitch,yaw,roll=[d.pop(k,0) for k in ('pitch','yaw','roll')]
    d['Neck']=(pitch*.21,yaw*.28,roll*.24)
    d['Head']=(pitch*.79,yaw*.72,roll*.76)
    d['Jaw']=(d.pop('jaw',0),0,0)
    blink=d.pop('blink',0)
    gx=d.pop('gx',0)-.84*yaw
    gy=d.pop('gy',0)-.71*pitch
    for side in 'LR':
        d['Eye.'+side]=(gy,gx,0)
        d['Blink.'+side]=blink
        for k in ['Squint.'+side,'Wide.'+side]:
            d[k]=d.get(k,0)*(1-blink)
    return d

def showcase(t):
    # 2 s par état, fondu à l'entrée et à la sortie. Retour au neutre.
    names=list(EMOTIONS)
    u=t%14
    j=int(u/2)
    amount=smooth((u%2)/.38)*(1-smooth(((u%2)-1.63)/.37))
    return pose(t,names[j],amount)

def speaking(t,track):
    strength=smooth((t-.42)/.54)*.28+.7*smooth((t-3.55)/.8)
    return pose(t,'happy',strength,track,int((t-.3)*track.rate))

