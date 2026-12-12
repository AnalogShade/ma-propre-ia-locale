from pathlib import Path
import bpy,sys,json,time
import numpy as np
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
from mouvement import *
from scene import Actor
assert bpy.app.background
sc=bpy.context.scene
assert sc.frame_end==600 and len(sc.timeline_markers)==9
assert len([i for i in bpy.data.images if i.packed_file])==4
assert bpy.data.sounds[0].packed_file and sc.sequence_editor.strips[0].frame_start==10
actor=Actor()
info=json.loads((here.parent/'Apercus_V2/Anna_FR.json').read_text('utf8'))
track=Track(info['rate'],info['spans'])
timings=[]
errors=[]
for frame in list(range(10,163))+list(range(192,583,3))+[1,601]:
    start=time.perf_counter()
    sc.frame_set(frame)
    t=(frame-1)/30
    d={} if frame in (1,601) else speaking(t,track) if frame<=180 else showcase(t-6)
    for k in actor.keys:errors.append(abs(k.value-d.get(k.name,0)))
    for b in actor.bones:
        errors.append(max(abs(x-y) for x,y in zip(b.rotation_euler,d.get(b.name,(0,0,0)))))
    for o in actor.rig.children:
        ev=o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        assert np.isfinite(ev.bound_box[:]).all()
    timings.append(time.perf_counter()-start)
print('ECART',max(errors),'temps (ms)',np.percentile(timings,[50,95])*1000)
assert max(errors)<1e-5
if '--render-preview' in sys.argv:
    sc.frame_set(272)
    sc.render.resolution_percentage=75
    sc.cycles.samples=4
    sc.render.filepath=str(here.parent/'Apercus_V2/Blender.png')
    sc.render.image_settings.file_format='PNG'
    bpy.ops.render.render(write_still=True)
