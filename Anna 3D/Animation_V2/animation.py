import bpy,sys,json,wave
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
from mouvement import *
from scene import Actor,lighting
assert bpy.app.background and Path(bpy.data.filepath).name=='04b_Contacts.blend'
stage=sys.argv[-1]
assert stage in ('05','06')
dest=here.parent/'Etapes_V2'/('05_Expressions.blend' if stage=='05' else '06_Parole_FR.blend')
assert not dest.exists()
sc=bpy.context.scene
lighting(sc)
actor=Actor()
offset=0
if stage=='06':
    path=here.parent/'Apercus_V2/Anna_FR.wav'
    info=json.loads(path.with_suffix('.json').read_text('utf8'))
    track=Track(info['rate'],info['spans'])
    with wave.open(str(path),'rb') as wav:
        assert wav.getnframes()==track.total and wav.getframerate()==track.rate
    strip=sc.sequence_editor_create().strips.new_sound('Anna | Français',str(path),1,10)
    strip.volume=.82
    sc.sync_mode='AUDIO_SYNC'
    bpy.ops.file.pack_all()
    assert strip.sound.packed_file
    offset=180
    sc.timeline_markers.new("Bonjour, je suis Anna",frame=10)
    count=next(sum(n for _,n in info['spans'][:i+1]) for i,(ph,n) in enumerate(info['spans']) if ph=='$')
    sc.timeline_markers.new("Je peux enfin te parler et te sourire",frame=10+round(count*30/track.rate))
for i,name in enumerate(EMOTIONS):
    sc.timeline_markers.new(name,frame=offset+1+i*60)
sc.frame_start=1
sc.frame_end=420+offset
for frame in range(1,sc.frame_end+2):
    if frame<=offset:
        t=(frame-1)/30
        d=speaking(t,track)
        fade=smooth((6-t)/.62)
    else:
        t=(frame-1-offset)/30
        d=showcase(t)
        fade=smooth((14-t)/.49)
    fade*=smooth(t/.25)
    for k,v in d.items():
        d[k]=tuple(a*fade for a in v) if isinstance(v,tuple) else v*fade
    actor.apply(d,frame)
for action in bpy.data.actions:
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in list(bag.fcurves):
                    values=[p.co.y for p in curve.keyframe_points]
                    if not any(values):bag.fcurves.remove(curve)
                    else:
                        for pt in curve.keyframe_points:pt.interpolation='LINEAR'
                        curve.update()
sc.frame_set(1)
sc.name='Anna | '+('Expressions' if stage=='05' else 'Parole FR')
bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True,relative_remap=False)
