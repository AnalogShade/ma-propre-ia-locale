from meshlib import *
import moderngl as mg
ctx=mg.create_standalone_context()
ctx.enable(mg.DEPTH_TEST)
prog=ctx.program(vertex_shader="""#version 330
uniform mat3 A;uniform vec3 center;
in vec3 p;in vec3 n;in vec2 tex;in vec4 col;
out vec3 N;out vec2 uv;out vec4 C;
void main(){gl_Position=vec4(A*(p-center),1.);N=n;uv=tex;C=col;}
""",fragment_shader="""#version 330
uniform sampler2D img;
uniform vec3 sun;
uniform int mode;
in vec3 N;in vec2 uv;in vec4 C;out vec4 outc;
void main(){
 vec3 color=C.rgb;
 if(C.a<0.5)color=texture(img,vec2(uv.x,1.-uv.y)).rgb;
 float light=max(0.,dot(normalize(N)*(gl_FrontFacing?1.:-1.),sun));
 if(mode==1)color*=.79+.25*light;
 if(mode==2)color=(.43+.57*light)*vec3(.84,.91,1.);
 if(mode==3)color=(.43+.57*light)*(gl_FrontFacing?vec3(.44,.78,1.):vec3(1.,.4,.05));
 outc=vec4(color,1.);
}
""")
tex=ctx.texture((4096,4096),3,origc.tobytes())
tex.build_mipmaps();tex.anisotropy=8;tex.use()
def build(meshes,blend={}):
 dts=[]
 for m in meshes:
    vs=m['V'].copy()
    for k,w in blend.items():
        for i,d in m['K'].get(k,{}).items():vs[i]+=d*w
    ns=np.array([len(p) for p in m['F']])
    loops=np.array(sumlist(m['F']))
    st=np.cumsum(ns)-ns
    tri=np.concatenate([st[ns>j,None]+[0,j-1,j] for j in range(2,ns.max())])
    ids=loops[tri]
    nat=vs[ids]
    vec=np.cross(nat[:,1]-nat[:,0],nat[:,2]-nat[:,0])
    vec/=np.maximum(1e-10,np.linalg.norm(vec,axis=1)[:,None])
    nrm=np.zeros_like(vs)
    for i in range(3):np.add.at(nrm,ids[:,i],vec)
    nrm/=np.maximum(1e-10,np.linalg.norm(nrm,axis=1)[:,None])
    if 'N' in m:nrm=m['N']
    feat=np.repeat(np.array([int(name!='Anna') for name in m['M']]),ns)
    dts.append(np.c_[vs[loops],nrm[loops],m['UV'],m['C']/255,feat][tri.ravel()])
 return np.vstack(dts).astype('f4')
def sumlist(rows):
 return [j for row in rows for j in row]
def frame(dt,filename,w=900,h=900,cen=(0,0,3.72),width=7.62,az=0,el=0,mode=1,cull=False,bg=(.048,.076,.13),ss=2):
    az,el=np.radians([az,el])
    x=np.array([np.cos(az),np.sin(az),0]);z=np.array([np.sin(az)*np.cos(el),-np.cos(az)*np.cos(el),np.sin(el)])
    y=np.cross(z,x)
    prog['A'].write(np.stack([x*2/width,y*2*w/h/width,-z/14]).T.astype('f4').tobytes());prog['center'].value=cen
    sun=.8*z+.62*y-.34*x;prog['sun'].value=tuple(sun/np.linalg.norm(sun));prog['mode'].value=mode
    buf=ctx.buffer(dt.tobytes());va=ctx.vertex_array(prog,[(buf,'3f 3f 2f 4f','p','n','tex','col')])
    fbo=ctx.simple_framebuffer((w*ss,h*ss),components=4);fbo.use();fbo.clear(*bg,1.,depth=1.)
    if cull:ctx.enable(mg.CULL_FACE)
    va.render(mg.TRIANGLES)
    if cull:ctx.disable(mg.CULL_FACE)
    pix=Image.frombytes("RGB",(w*ss,h*ss),fbo.read(components=3,alignment=1),"raw","RGB",0,-1)
    if ss>1:pix=pix.reduce(ss)
    if filename:pix.save(filename,quality=94,subsampling=0)
    va.release();buf.release();fbo.release()
    return pix
def get(file):return pickle.load(open(file+'.pkl','rb'))
if __name__=='__main__':
 pre=sys.argv[1];ms=get(pre);dt=build(ms)
 frame(dt,pre+'front.jpg')
 frame(dt,pre+'face.jpg',1130,920,(0,-1.65,4.5),2.7)
 frame(dt,pre+'side.jpg',820,780,(0,-1.4,4.52),3.54,az=54)
 if pre=='stage1':
    frame(dt,'gap.jpg',860,548,(-.40,.225,4.43),4.73,az=-30,el=-20,cull=True,bg=(.73,.8,.84))
    frame(dt,'gap2.jpg',860,548,(-.40,.225,4.43),4.73,az=-30,el=-20,bg=(.73,.8,.84))
    frame(dt,'nose.jpg',650,360,(0,-1.98,4.245),.845,0,-37)
    frame(dt,'back.jpg',650,450,(.12,2.10,4.17),2.14,180)
    frame(dt,'top.jpg',650,450,(.5,-.7,6.8),2.3,77,40)

