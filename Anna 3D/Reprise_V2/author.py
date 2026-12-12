import bpy,sys,pickle,os,math
from pathlib import Path
import numpy as np
from mathutils import Vector,Quaternion,Matrix
path=Path(__file__).parent
arg=sys.argv[sys.argv.index('--')+1:]
stage=arg[0];dest=Path(arg[1]);rigged=stage=='stage4'
assert bpy.app.background and Path(bpy.data.filepath).name=='00_Original.blend'
scene=bpy.context.scene
main=bpy.data.objects['model']
mats={'Anna':main.data.materials[0]}
src=main.data
bpy.data.objects.remove(main,do_unlink=True)
bpy.data.meshes.remove(src)
bpy.context.preferences.filepaths.save_version=0
def collection(name):
 c=bpy.data.collections.new(name);scene.collection.children.link(c);return c
surface=collection('01 | Anna');inner=collection('02 | Bouche');support=collection('03 | Regard')
def material(name):
 if name in mats:return mats[name]
 a=bpy.data.materials.new('Anna | '+name);mats[name]=a;a.use_nodes=True
 nodes=a.node_tree.nodes
 shader=next(no for no in nodes if no.type=='BSDF_PRINCIPLED')
 color=nodes.new('ShaderNodeVertexColor');color.layer_name='Couleur';color.location=(-420,270)
 a.node_tree.links.new(color.outputs['Color'],shader.inputs['Base Color'])
 shader.inputs['Roughness'].default_value={'Iris':.39,'Levres':.46,'Cils':.77,'Email':.42,'Muqueuse':.69}.get(name,.59)
 shader.inputs['Specular IOR Level'].default_value=.16 if name not in ['Iris','Email'] else .24
 return a
def make(r):
 mesh=bpy.data.meshes.new(r['name'])
 mesh.from_pydata(r['V'].tolist(),[],r['F']);mesh.update()
 assert len(mesh.loops)==len(r['UV'])
 slot=list(dict.fromkeys(r['M']))
 for ma in slot:mesh.materials.append(material(ma))
 mesh.polygons.foreach_set('material_index',np.array([slot.index(x) for x in r['M']],np.int32))
 mesh.polygons.foreach_set('use_smooth',np.ones(len(r['F']),bool))
 if 'Anna' in slot:
    layer=mesh.uv_layers.new(name='UVMap');layer.data.foreach_set('uv',np.array(r['UV'],np.float32).flatten())
 if slot!=['Anna']:
    attr=mesh.color_attributes.new(name='Couleur',type='BYTE_COLOR',domain='CORNER')
    rgba=np.column_stack([r['C']/255,np.ones(len(r['C']))]).astype('f4')
    attr.data.foreach_set('color_srgb',rgba.ravel())
    mesh.color_attributes.active_color=attr
 assert not mesh.validate(verbose=True,clean_customdata=False),r['name']
 obj=bpy.data.objects.new(r['name'],mesh)
 coll=inner if r['B'] in ('Jaw','Tongue','UpperTeeth') else support if 'Eye' in r['B'] else surface
 coll.objects.link(obj)
 if rigged:
    if r['K']:
        obj.shape_key_add(name='Basis',from_mix=False)
        for k,d in r['K'].items():
            key=obj.shape_key_add(name=k,from_mix=False)
            if k in ('Sway',):key.slider_min=-1
            vv=r['V'].copy()
            for idx,offset in d.items():vv[idx]+=offset
            key.data.foreach_set('co',vv.astype('f4').ravel())
    weights={}
    for i in range(len(r['V'])):
        wi=r['W'].get(i,{r['B']:1.})
        assert abs(sum(wi.values())-1.)<.0001
        for bone,w in wi.items():
            if w>0:weights.setdefault(bone,{}).setdefault(round(w,5),[]).append(i)
    for bone,values in weights.items():
        g=obj.vertex_groups.new(name=bone)
        for w,idx in values.items():g.add(idx,w,'REPLACE')
 return obj
raw=pickle.load(open(path/(stage+'.pkl'),'rb'))
obs={r['name']:make(r) for r in raw}
bpy.context.view_layer.update()
if rigged:exec(compile((path/'rig.py').read_text(encoding='utf8'),str(path/'rig.py'),'exec'))
bpy.context.view_layer.objects.active=obs['Anna.Visage']
for ob in bpy.context.view_layer.objects:ob.select_set(False)
for screen in bpy.data.screens:
 for area in screen.areas:
    if area.type=='VIEW_3D':
        sp=area.spaces.active
        if screen.name=='Layout':
            sp.overlay.show_overlays=False
            sp.region_3d.view_perspective='ORTHO'
            sp.region_3d.view_rotation=Quaternion((.70710678,.70710678,0,0))
            sp.region_3d.view_distance=11.8;sp.region_3d.view_location=(0,0,3.72)
            sp.shading.type='MATERIAL'
            sp.show_region_ui=False
bpy.context.view_layer.update()
print('ANNA',stage,len(obs),sum(len(o.data.polygons) for o in obs.values()),'faces')
bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True,relative_remap=False)

