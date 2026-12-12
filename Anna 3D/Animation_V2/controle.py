import bpy, pickle, hashlib
from pathlib import Path
import numpy as np
src=Path(bpy.data.filepath)
assert bpy.app.background and src.name in ('03_Bouche.blend','03_Travail.blend')
sc=bpy.context.scene
sc.render.threads_mode='FIXED'
sc.render.threads=2
data=(src.parent.parent/'Animation_V2/stage3.pkl').read_bytes()
assert hashlib.sha256(data).hexdigest()=='75cf4644af62cb6ed969da224fc06ae6afa7e1688d541fc43ca67feab68629c3'
raw=pickle.loads(data)
assert len(sc.objects)==len(raw)==9
result=dict(version=bpy.app.version_string,source=str(src),obj={},images={},materials=[m.name for m in bpy.data.materials])
for im in bpy.data.images:
    if im.packed_file:
        assert min(im.size)>0 and im.packed_file.size>0
        result['images'][im.name]=list(im.size)
assert len(result['images'])==4
assert sum(len(o.data.polygons) for o in sc.objects)==26728
for r in raw:
    o=sc.objects[r['name']]
    me=o.data
    assert o.type=='MESH' and not (o.modifiers or o.vertex_groups or me.shape_keys or o.parent)
    assert np.allclose(o.matrix_world,np.eye(4))
    v=np.empty(len(me.vertices)*3,'f4')
    me.vertices.foreach_get('co',v)
    err=np.abs(v.reshape(-1,3)-r['V']).max()
    assert err<1e-6 and len(me.polygons)==len(r['F'])
    assert all(tuple(f.vertices)==tuple(ids) for f,ids in zip(me.polygons,r['F']))
    assert all(me.materials[f.material_index] and (name=='Anna' or me.materials[f.material_index].name=='Anna | '+name) for f,name in zip(me.polygons,r['M']))
    if 'Anna' in r['M']:
        uv=np.empty(len(me.loops)*2,'f4')
        me.uv_layers.active.data.foreach_get('uv',uv)
        assert np.allclose(uv.reshape(-1,2),r['UV'],atol=1e-6)
    if set(r['M'])!={'Anna'}:
        c=np.empty(len(me.loops)*4,'f4')
        me.color_attributes['Couleur'].data.foreach_get('color_srgb',c)
        assert np.abs(c.reshape(-1,4)[:,:3]*255-r['C']).max()<1.01
    for k,d in r['K'].items():
        assert min(d)>=0 and max(d)<len(me.vertices) and np.isfinite(list(d.values())).all()
    for i,w in r['W'].items():
        assert 0<=i<len(me.vertices) and abs(sum(w.values())-1)<.00001 and min(w.values())>=0
    result['obj'][o.name]=[len(me.vertices),len(r['K']),len(r['W']),float(err)]
assert sum(len(r['K']) for r in raw)==27
print(result)

