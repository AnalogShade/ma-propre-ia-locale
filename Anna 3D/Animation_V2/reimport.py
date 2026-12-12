import bpy
from pathlib import Path
assert bpy.app.background and not bpy.data.filepath
bpy.ops.wm.read_factory_settings(use_empty=True)
path=Path(__file__).resolve().parent.parent/'Anna_V2.glb'
bpy.ops.import_scene.gltf(filepath=str(path),import_pack_images=True,bone_shape_scale_factor=1.0,disable_bone_shape=True)
meshes=[o for o in bpy.context.scene.objects if o.type=='MESH']
arm,=bpy.data.armatures
assert set(arm.bones.keys())==set('Root Chest Neck Head Eye.L Eye.R UpperTeeth Jaw Tongue'.split())
assert len(meshes)==9 and sum(len(k.key_blocks)-1 for k in bpy.data.shape_keys)==30
print(len(meshes),[(k.name,k.key_blocks.keys()) for k in bpy.data.shape_keys])
for o in meshes:
    print(o.name,len(o.data.vertices),o.data.color_attributes.keys(),o.vertex_groups.keys())
    assert any(m.type=='ARMATURE' for m in o.modifiers)
    assert all(abs(sum(g.weight for g in v.groups)-1)<.0001 for v in o.data.vertices)
    if o.name not in ('Anna.Implants','Anna.Tenue'):assert o.data.color_attributes
print([(i.name,list(i.size),bool(i.packed_file)) for i in bpy.data.images])
assert len([i for i in bpy.data.images if i.packed_file])==3
print('OK',len(arm.bones),sum(len(k.key_blocks)-1 for k in bpy.data.shape_keys))
print('Sound',hasattr(bpy.types.Sound,'pack'),dir(bpy.context.scene.sequence_editor_create().strips))


