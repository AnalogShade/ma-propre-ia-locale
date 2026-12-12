"""Appliquer les poses sur l'armature Blender, avec ou sans images clés."""
import bpy

class Actor:
    def __init__(self):
        self.rig=bpy.data.objects['Anna.Rig']
        self.bones=self.rig.pose.bones
        self.keys=[k for o in self.rig.children if o.data.shape_keys for k in list(o.data.shape_keys.key_blocks)[1:]]
        assert len(self.keys)==30
    def apply(self,d,frame=None):
        for k in self.keys:
            k.value=d.get(k.name,0.)
            if frame is not None:k.keyframe_insert('value',frame=frame,group=k.name.split('.')[0])
        for name in ('Head','Neck','Jaw','Eye.L','Eye.R'):
            b=self.bones[name]
            b.rotation_euler=d.get(name,(0,0,0))
            if frame is not None:b.keyframe_insert('rotation_euler',frame=frame,group=name)
        neck=self.bones['Neck']
        neck.location.y=.018*d.get('Breath',0)
        if frame is not None:neck.keyframe_insert('location',index=1,frame=frame,group='Neck')

def lighting(sc):
    from mathutils import Vector
    from math import pi
    coll=bpy.data.collections.new('04 | Studio')
    sc.collection.children.link(coll)
    cam=bpy.data.cameras.new('Portrait')
    obj=bpy.data.objects.new('Portrait',cam)
    coll.objects.link(obj)
    obj.location=(0,-16,3.63)
    obj.rotation_euler=(pi/2,0,0)
    cam.type='ORTHO'
    cam.ortho_scale=7.89
    sc.camera=obj
    for name,xyz,color,power,size in [('Doux',(-4,-7,9),(1,.92,.89),510,6),('Reflet',(4,-6,4),(.72,.85,1),240,5),('Liseré',(2,3,7),(.22,.62,1),680,4)]:
        l=bpy.data.lights.new(name,'AREA')
        l.energy=power
        l.color=color
        l.shape='DISK'
        l.size=size
        ob=bpy.data.objects.new(name,l)
        coll.objects.link(ob)
        ob.location=xyz
        ob.rotation_euler=(Vector((0,0,4.4))-ob.location).to_track_quat('-Z','Y').to_euler()
    sc.world=bpy.data.worlds.new('Bleu nuit')
    w=sc.world
    w.use_nodes=True
    nodes=w.node_tree.nodes
    light=nodes.new('ShaderNodeLightPath')
    bg=next(n for n in nodes if n.type=='BACKGROUND')
    mix=nodes.new('ShaderNodeMixRGB')
    mix.inputs[1].default_value=(.54,.57,.66,1)
    mix.inputs[2].default_value=(.004,.008,.023,1)
    w.node_tree.links.new(light.outputs['Is Camera Ray'],mix.inputs[0])
    w.node_tree.links.new(mix.outputs[0],bg.inputs[0])
    sc.render.engine='CYCLES'
    sc.cycles.device='CPU'
    sc.cycles.samples=12
    sc.cycles.max_bounces=2
    sc.cycles.use_denoising=True
    sc.render.threads_mode='FIXED'
    sc.render.threads=2
    sc.view_settings.view_transform='Standard'
    sc.view_settings.look='None'
    sc.render.film_transparent=False
    sc.render.use_sequencer=False
    sc.render.fps=30
    sc.render.resolution_x=sc.render.resolution_y=640

