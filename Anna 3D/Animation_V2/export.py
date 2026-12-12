import bpy
from pathlib import Path
here=Path(__file__).resolve().parent
assert bpy.app.background and Path(bpy.data.filepath).name=='04b_Contacts.blend'
sc=bpy.context.scene
assert all(k.value==0 for keys in bpy.data.shape_keys for k in list(keys.key_blocks)[1:])
assert len(bpy.data.armatures['Anna'].bones)==9
target=here.parent/'Anna_V2.glb'
bpy.ops.export_scene.gltf(filepath=str(target),export_format='GLB',export_animations=False,
    export_morph=True,export_morph_normal=False,export_skins=True,export_materials='EXPORT',
    export_vertex_color='MATERIAL',export_yup=True,export_image_format='AUTO')
print(target,target.stat().st_size)

