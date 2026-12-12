"""Processus Piper indépendant de Blender. Reçoit du texte UTF-8 par l'entrée standard."""
import time,sys
from parole import Playback,chunks,load_voice
from mouvement import Track
from liaison import channel,publish,stopped

def run(box,text,simulate=False):
    if stopped(box):return
    publish(box,'Synthèse…')
    voice=load_voice()
    if stopped(box):return
    rate=voice.config.sample_rate
    clock=Playback(rate)
    spans=[]
    for pcm,hz,labels in chunks(voice,text):
        if stopped(box):return
        clock.put(pcm,hz)
        spans+=labels
    if not spans:raise ValueError('Texte sans phonèmes')
    track=Track(rate,spans)
    def update(now):
        index=clock.position(now)
        publish(box,'Lecture',track.sample(index))
        with clock.lock:
            return clock.sent==track.total and index is None and not clock.windows
    # L'horloge simulée utilise les mêmes blocs et la même file sans périphérique.
    if simulate:
        from types import SimpleNamespace
        import numpy as np
        start=time.monotonic()
        i=0
        while not stopped(box):
            now=time.monotonic()-start
            while i/rate<now+.04:
                clock.callback(np.empty((512,1),'i2'),512,SimpleNamespace(outputBufferDacTime=i/rate+.02),None)
                i+=512
            if update(now):break
            time.sleep(.012)
        clock.stop()
    else:
        import sounddevice as sd
        with sd.OutputStream(channels=1,samplerate=rate,dtype='int16',callback=clock.callback,latency='low') as stream:
            try:
                while not stopped(box):
                    if update(stream.time):break
                    if not stream.active:raise RuntimeError('Périphérique audio arrêté')
                    time.sleep(.012)
            finally:
                clock.stop()
                if stopped(box):stream.abort()
    publish(box,'Prête')

if __name__=='__main__':
    with channel(sys.argv[1]) as box:
        try:run(box,sys.stdin.buffer.read().decode('utf8'),'--simulate' in sys.argv)
        except Exception as exc:
            publish(box,'Erreur : '+str(exc)[:200])
            sys.exit(1)
