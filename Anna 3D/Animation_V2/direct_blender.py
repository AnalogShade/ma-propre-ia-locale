"""Panneau Anna. Exécution volontaire avec 04b_Contacts, par le lanceur PowerShell."""
import bpy,sys,time,subprocess,uuid,shutil,atexit
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from liaison import channel,cancel,read,heartbeat
from mouvement import EMOTIONS,mix,pose,smooth
from scene import Actor

class Direct:
    def __init__(self):
        self.actor=Actor()
        self.start=self.last=time.monotonic()
        self.mood={}
        self.box=self.proc=None
        self.retired=[]
        self.mouth=({},0)
        self.status='Prête'
    def speak(self,text,simulate=False):
        self.stop()
        exe=shutil.which('python')
        if not exe:raise RuntimeError('Python externe introuvable')
        name='Anna_'+uuid.uuid4().hex
        self.box=channel(name)
        heartbeat(self.box)
        args=[exe,'-E',str(HERE/'lecteur.py'),name]
        if simulate:args.append('--simulate')
        self.proc=subprocess.Popen(args,stdin=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW,cwd=HERE)
        self.proc.stdin.write(text.encode('utf8'))
        self.proc.stdin.close()
        self.status='Synthèse…'
    def stop(self):
        if self.box:
            cancel(self.box)
            if self.proc:self.retired.append((self.proc,self.box))
            else:self.box.close()
            self.box=None
        self.proc=None
        self.mouth=({},0)
        self.status='Prête'
    def sample(self,index):
        return self.mouth
    def tick(self):
        now=time.monotonic()
        sc=bpy.context.scene
        if not sc or self.actor.rig.name not in sc.objects:
            self.stop()
            return None
        for proc,box in self.retired[:]:
            if proc.poll() is not None:
                box.close()
                self.retired.remove((proc,box))
        old=self.status
        if self.box:
            heartbeat(self.box)
            finished=self.proc.poll()
            msg=read(self.box)
            if msg:
                self.status,data=msg
                self.mouth=data or ({},0)
            if finished is not None:
                status=self.status
                self.stop()
                if finished:self.status=status if status.startswith('Erreur') else 'Erreur de synthèse'
        self.mood=mix(self.mood,EMOTIONS[sc.anna_emotion],1-2**(-(now-self.last)/.086))
        self.last=now
        self.actor.apply(pose(now-self.start,self.mood,track=self))
        if old!=self.status and bpy.context.screen:
            for area in bpy.context.screen.areas:
                if area.type=='VIEW_3D':area.tag_redraw()
        return 1/30

class ANNA_OT_parler(bpy.types.Operator):
    bl_idname='anna.parler'
    bl_label='Parler'
    def execute(self,context):
        text=context.scene.anna_texte.strip()
        if text:live.speak(text)
        return {'FINISHED'}

class ANNA_OT_stop(bpy.types.Operator):
    bl_idname='anna.stop'
    bl_label='Arrêter'
    def execute(self,context):
        live.stop()
        return {'FINISHED'}

class ANNA_PT_direct(bpy.types.Panel):
    bl_label='Anna en direct'
    bl_idname='ANNA_PT_direct'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='Anna'
    def draw(self,context):
        layout=self.layout
        layout.prop(context.scene,'anna_emotion',text='')
        layout.prop(context.scene,'anna_texte',text='')
        row=layout.row(align=True)
        row.operator('anna.parler',icon='PLAY')
        row.operator('anna.stop',icon='PAUSE')
        layout.label(text=live.status)

def cleanup(*args):
    live.stop()
    if bpy.app.timers.is_registered(tick):bpy.app.timers.unregister(tick)
    for cls in reversed(classes):bpy.utils.unregister_class(cls)
    del bpy.types.Scene.anna_emotion,bpy.types.Scene.anna_texte

assert Path(bpy.data.filepath).name=='07_Direct.blend'
live=Direct()
atexit.register(live.stop)
tick=live.tick
classes=(ANNA_OT_parler,ANNA_OT_stop,ANNA_PT_direct)
for cls in classes:bpy.utils.register_class(cls)
labels=['Neutre','Joyeuse','Amusée','Surprise','Songeuse','Triste','Inquiète']
bpy.types.Scene.anna_emotion=bpy.props.EnumProperty(items=[(k,label,'') for k,label in zip(EMOTIONS,labels)])
bpy.types.Scene.anna_texte=bpy.props.StringProperty(default='Bonjour, je suis Anna.',maxlen=450)
if bpy.app.background:
    assert '--test' in sys.argv
    bpy.context.scene.anna_emotion='amused'
    live.speak('Bonjour, je suis Anna. Je peux enfin te parler et te sourire.',simulate=True)
    jaw=[]
    status=set()
    while time.monotonic()-live.start<25 and live.proc:
        live.tick()
        bpy.context.view_layer.update()
        status.add(live.status)
        jaw.append(live.actor.bones['Jaw'].rotation_euler.x)
        if max(jaw)>.12 and len(jaw)>5:break
        time.sleep(.031)
    print('Silencieux',status,len(jaw),max(jaw))
    assert 'Lecture' in status and max(jaw)>.12
    live.stop()
    live.tick()
    assert live.actor.bones['Jaw'].rotation_euler.x==0
    for p,box in live.retired:
        assert p.wait(timeout=10)==0
        box.close()
    cleanup()
    print('Interruption OK')
else:
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':area.spaces.active.show_region_ui=True
    bpy.app.timers.register(tick)
    bpy.app.handlers.load_pre.append(cleanup)

