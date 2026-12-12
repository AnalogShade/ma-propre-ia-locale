"""Correctifs additifs, toutes les clés d'origine restent réglables et intactes."""
import bpy
from pathlib import Path
import numpy as np
here=Path(__file__).resolve().parent
assert bpy.app.background and Path(bpy.data.filepath).name=='04_Rig.blend'
dest=here.parent/'Etapes_V2/04b_Contacts.blend'
assert not dest.exists()
face=bpy.data.objects['Anna.Visage']
def coords(k):
    x=np.empty(len(face.data.vertices)*3,'f4')
    face.data.shape_keys.key_blocks[k].data.foreach_get('co',x)
    return x.reshape(-1,3)
v=coords('Basis')
bite=coords('Bite')-v
round_=coords('Round')-v
def key(name,delta):
    k=face.shape_key_add(name=name,from_mix=False)
    k.value=0
    k.data.foreach_set('co',(v+delta).astype('f4').ravel())
# Rentrer la surface de la lèvre inférieure au bord des incisives.
x,y,z=v.T
inside=np.clip((-y-1.64)/.35,0,1)
weight=np.clip(bite[:,1]/.071,0,1)*inside
weight[bite[:,2]>=0]=0
delta=np.zeros_like(v)
delta[:,1]=.129*weight
delta[:,2]=.016*weight
key('ContactFV',delta)
# Resserrement vertical pour les voyelles arrondies.
delta=np.zeros_like(v)
weight=np.maximum(0,1-(x/.372)**2)**1.45*np.clip(-round_[:,1]/.084,0,1)
delta[:,2]=np.where(bite[:,2]>0,-.042,.047)*weight
key('Cover',delta)
bpy.context.view_layer.update()
bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True,relative_remap=False)
