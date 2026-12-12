from pathlib import Path
import runpy, bpy, numpy as np
here=Path(__file__).resolve().parent
assert Path(bpy.data.filepath).resolve()==here/'03_Travail.blend'
raw=runpy.run_path(str(here/'controle.py'))['raw']
sc=bpy.context.scene
dest=here.parent/'Etapes_V2/04_Rig.blend'
assert not dest.exists()
bpy.ops.object.select_all(action='DESELECT')
arm=bpy.data.armatures.new('Anna')
rig=bpy.data.objects.new('Anna.Rig',arm)
sc.collection.objects.link(rig)
bpy.context.view_layer.objects.active=rig
rig.select_set(True)
arm.display_type='STICK'
bpy.ops.object.mode_set(mode='EDIT')
def bone(name,parent,xyz,length):
    b=arm.edit_bones.new(name)
    b.head=xyz
    b.tail=(*xyz[:2],xyz[2]+length)
    if parent: b.parent=arm.edit_bones[parent]
bone('Root',None,(0,0,0),.36)
bone('Chest','Root',(0,0,.5),1.68)
bone('Neck','Chest',(0,0,2.18),1.12)
bone('Head','Neck',(0,-.09,3.30),2.53)
bone('Jaw','Head',(0,-.41,4.31),.34)
bone('UpperTeeth','Head',(0,-1.69,3.82),.19)
bone('Tongue','Jaw',(0,-1.33,3.68),.16)
for s,x in [('L',.578),('R',-.578)]:bone('Eye.'+s,'Head',(x,-1.327,4.970),.28)
bpy.ops.object.mode_set(mode='OBJECT')
for pb in rig.pose.bones:pb.rotation_mode='XYZ'
for r in raw:
    o=sc.objects[r['name']]
    v=r['V']
    shapes=r['K'].copy()
    if o.name=='Anna.Tenue':
        # Thorax et épaules, base fixe, col presque rigide.
        x,y,z=v.T
        w=np.clip((z-.42)/1.55,0,1)
        w=w*w*(3-2*w)
        dv=np.column_stack((.004*x*w,-.019*w*np.clip(-y,0,1),w*(.019+.016*np.clip(abs(x)-1,0,1))))
        shapes['Breath']=dict(enumerate(dv))
    if shapes:
        o.shape_key_add(name='Basis',from_mix=False)
        for name,d in shapes.items():
            key=o.shape_key_add(name=name,from_mix=False)
            if name=='Sway':key.slider_min=-1
            key.value=0.0
            vv=v.copy()
            for i,delta in d.items():vv[i]+=delta
            key.data.foreach_set('co',vv.astype('f4').ravel())
    groups={}
    for i in range(len(v)):
        for b,w in r['W'].get(i,{r['B']:1}).items():
            assert b in arm.bones
            if w>0:groups.setdefault(b,{}).setdefault(float(w),[]).append(i)
    for b,weights in groups.items():
        g=o.vertex_groups.new(name=b)
        for w,ids in weights.items():g.add(ids,w,'REPLACE')
    o.parent=rig
    o.modifiers.new('Anna','ARMATURE').object=rig
bpy.context.view_layer.update()
dg=bpy.context.evaluated_depsgraph_get()
for r in raw:
    o=sc.objects[r['name']]
    ev=o.evaluated_get(dg)
    a=np.empty(len(r['V'])*3,'f4')
    ev.data.vertices.foreach_get('co',a)
    assert np.abs(a.reshape(-1,3)-r['V']).max()<2e-6
    assert all(abs(sum(g.weight for g in v.groups)-1)<1e-6 for v in o.data.vertices)
rig.select_set(False)
sc.render.fps=30
sc.render.fps_base=1
sc.render.resolution_x=sc.render.resolution_y=512
sc.render.resolution_percentage=100
sc.sync_mode='FRAME_DROP'
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D' and screen.name=='Layout':
            sp=area.spaces.active
            sp.region_3d.view_distance=10.6
            sp.region_3d.view_location=(0,0,3.97)
            sp.overlay.show_overlays=False
bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True,relative_remap=False)


