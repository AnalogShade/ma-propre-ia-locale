"""Lecteur léger du GLB Anna V2. Créer et utiliser le contexte dans un seul thread."""
from pathlib import Path
import io, json, struct
import numpy as np
from PIL import Image
import moderngl as gl
from math import cos,sin,radians

BASE=Path(__file__).resolve().parent.parent
OUT=BASE/'Apercus_V2'

def rotation(angles):
    x,y,z=angles
    a,b,c,d,e,f=cos(x),sin(x),cos(y),sin(y),cos(z),sin(z)
    return [[c*e,b*d*e-a*f,a*d*e+b*f],[c*f,b*d*f+a*e,a*d*f-b*e],[-d,b*c,a*c]]

class Portrait:
    def __init__(self,path=BASE/'Anna_V2.glb'):
        with path.open('rb') as stream:
            assert stream.read(4)==b'glTF'
            stream.seek(12)
            size,kind=struct.unpack('<I4s',stream.read(8))
            assert kind==b'JSON'
            g=json.loads(stream.read(size))
            stream.read(8)
            binary=stream.read()
        def view(i):
            v=g['bufferViews'][i]
            assert 'byteStride' not in v
            off=v.get('byteOffset',0)
            return memoryview(binary)[off:off+v['byteLength']]
        def read(i):
            a=g['accessors'][i]
            assert not a.get('normalized')
            if 'bufferView' not in a:
                assert a['type']=='VEC3'
                out=np.zeros((a['count'],3),'f4')
                if s:=a.get('sparse'):
                    idx=s['indices']
                    ids=np.frombuffer(view(idx['bufferView']),{5121:'u1',5123:'<u2',5125:'<u4'}[idx['componentType']])
                    out[ids]=np.frombuffer(view(s['values']['bufferView']),'f4').reshape(-1,3)
                return out
            dtype={5121:'u1',5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
            return np.frombuffer(view(a['bufferView']),dtype,offset=a.get('byteOffset',0)).reshape(a['count'],-1)
        skin,=g['skins']
        self.inv=read(skin['inverseBindMatrices']).reshape(-1,4,4).transpose(0,2,1)
        self.nodes=[g['nodes'][n] for n in skin['joints']]
        self.parents=[next((j for j,n in enumerate(self.nodes) if id_ in n.get('children',[])),None) for id_ in skin['joints']]
        assert len(self.nodes)==9 and all(j is None or j<i for i,j in enumerate(self.parents))
        ctx=self.ctx=gl.create_standalone_context()
        ctx.enable(gl.DEPTH_TEST)
        texid=g['materials'][0]['pbrMetallicRoughness']['baseColorTexture']['index']
        with Image.open(io.BytesIO(view(g['images'][g['textures'][texid]['source']]['bufferView']))) as im:
            im=im.convert('RGB')
            self.tex=ctx.texture(im.size,3,im.tobytes())
        self.tex.build_mipmaps()
        self.tex.anisotropy=4
        self.tex.use()
        self.prog=ctx.program(vertex_shader="""#version 330
        uniform mat4 bones[9]; uniform mat3 view; uniform vec3 center;
        in vec3 position,normal,color; in vec2 uv; in vec4 joints,weights;
        out vec3 C,N; out vec2 T;
        void main(){
          mat4 m=bones[int(joints.x)]*weights.x+bones[int(joints.y)]*weights.y+
                 bones[int(joints.z)]*weights.z+bones[int(joints.w)]*weights.w;
          gl_Position=vec4(view*((m*vec4(position,1.)).xyz-center),1.);
          N=mat3(m)*normal; C=color; T=uv;
        }""",fragment_shader="""#version 330
        uniform sampler2D tex; uniform vec3 forward; uniform int painted;
        in vec3 C,N; in vec2 T; out vec4 fragment;
        void main(){
          vec3 n=normalize(N);
          if(dot(n,forward)<0.)n=-n;
          vec3 c=painted==1?texture(tex,T).rgb:max(1.055*pow(max(C,vec3(0.)),vec3(1./2.4))-.055,0.);
          float key=max(dot(n,normalize(forward+vec3(-.36,.6,0))),0.);
          float edge=pow(1.-clamp(dot(n,forward),0.,1.),3.);
          float rim=max(0.,dot(n,normalize(vec3(.75,.45,-.24))));
          c=c*(.808+.226*key)+vec3(.09,.38,.57)*edge*rim*rim;
          fragment=vec4(c,1.);
        }""")
        self.parts=[]
        for mesh in g['meshes']:
            names=mesh.get('extras',{}).get('targetNames',[])
            for p in mesh['primitives']:
                a={k:read(i) for k,i in p['attributes'].items()}
                v=a['POSITION']
                assert np.allclose(a['WEIGHTS_0'].sum(1),1) and a['JOINTS_0'].max()<9
                textured=p['material']==0
                if not textured:assert 'COLOR_0' in a and a['COLOR_0'].std()>0
                elif 'COLOR_0' in a: assert np.allclose(a['COLOR_0'],1)
                buf=ctx.buffer(v)
                attrs=np.hstack((a['NORMAL'],a.get('COLOR_0',np.ones_like(v)),a.get('TEXCOORD_0',v[:,:2]),a['JOINTS_0'],a['WEIGHTS_0'])).astype('f4')
                vao=ctx.vertex_array(self.prog,[(buf,'3f','position'),(ctx.buffer(attrs),'3f 3f 2f 4f 4f','normal','color','uv','joints','weights')],ctx.buffer(read(p['indices']).astype('u4')))
                deltas={key:read(t['POSITION']) for key,t in zip(names,p.get('targets',[]))}
                self.parts.append((vao,buf,v,deltas,int(textured)))
        self.fbo=None

    def matrices(self,pose):
        world=np.tile(np.eye(4,dtype='f4'),(len(self.nodes),1,1))
        for i,n in enumerate(self.nodes):
            m=world[i]
            m[:3,3]=n.get('translation',[0,0,0])
            key=n['name']
            if key=='Neck':m[1,3]+=.018*pose.get('Breath',0)
            m[:3,:3]=rotation(pose.get(key,(0,0,0)))
            if self.parents[i] is not None:world[i]=world[self.parents[i]]@m
        return world@self.inv

    def draw(self,pose,w=512,h=None,center=(0,3.7,0),span=7.86,angle=0,ss=1):
        h=h or w
        size=(w*ss,h*ss)
        if self.fbo is None or self.fbo.size!=size:
            if self.fbo:self.fbo.release()
            self.fbo=self.ctx.simple_framebuffer(size)
        self.fbo.use()
        self.fbo.clear(.046,.075,.141,1,depth=1)
        theta=radians(angle)
        mat=np.array(rotation((0,-theta,0)),dtype='f4')
        prog=self.prog
        prog['forward'].value=tuple(mat[2])
        prog['center'].value=center
        prog['view'].write((mat.T*[2/span,2*w/(span*h),-.08]).astype('f4').tobytes())
        prog['bones'].write(self.matrices(pose).transpose(0,2,1).tobytes())
        for vao,buf,v,deltas,painted in self.parts:
            if deltas:
                pos=v.copy()
                for k,d in deltas.items():
                    if pose.get(k):pos+=d*float(pose[k])
                buf.write(pos)
            prog['painted'].value=painted
            vao.render()
        image=Image.frombytes('RGB',size,self.fbo.read(components=3,alignment=1),'raw','RGB',0,-1)
        return image.reduce(ss) if ss>1 else image

    def close(self):
        self.ctx.release()

if __name__=='__main__':
    p=Portrait()
    assert np.allclose(p.matrices({}),np.eye(4),atol=2e-6)
    p.draw({},720,ss=2).save(OUT/'04_Neutre.png')
    blink={'Blink.L':1,'Blink.R':1}
    smile={'Smile.L':1,'Smile.R':1,'UpperLift':.51,'Jaw':(.059,0,0),'Part':.36,'Eye.L':(-.04,.16,0),'Eye.R':(-.04,.16,0)}
    sheet=Image.new('RGB',(1200,460))
    for i,pose in enumerate([{},blink,smile]):
        sheet.paste(p.draw(pose,400,460,(0,4.57,1.65),2.92,angle=24 if i==2 else 0,ss=2),(400*i,0))
    sheet.save(OUT/'04_Controle.png')
    p.close()
