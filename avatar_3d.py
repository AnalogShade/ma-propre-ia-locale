"""Lecteur Anna V2. OpenGL et les données du modèle restent sur le fil de rendu."""
from collections import deque
from importlib import import_module
from threading import Event, Thread
from time import monotonic
import avatar_gestures


class Avatar3D:
    def __init__(self):
        self.request = None
        self.gestures = True
        self.reaction = (None, 0.)
        self.images = deque(maxlen=1)
        self.error = None
        self.last_frame = None
        self.stop = Event()
        self.worker = Thread(target=self._run, name="Anna GLB", daemon=True)
        self.worker.start()

    def react(self, name):
        self.reaction = (name if self.gestures else None, monotonic())

    def _run(self):
        renderer = None
        try:
            while not self.request:
                if self.stop.wait(.08):
                    return
            motion = import_module("Anna 3D.Animation_V2.mouvement")
            renderer = import_module("Anna 3D.Animation_V2.portrait").Portrait()
            start = monotonic()
            source = target = {}
            changed = 0
            while not self.stop.is_set():
                request = self.request
                if not request:
                    self.stop.wait(.15)
                    continue
                size, emotion, mouth = request
                tick = monotonic()
                t = tick - start
                mood = motion.mix(source, target, motion.smooth((t - changed) / .26))
                desired = motion.EMOTIONS.get(emotion, {})
                if desired != target:
                    source, target, changed = mood, desired, t
                track, index = mouth.position() if mouth else (None, None)
                pose = motion.pose(t, mood, track=track, index=index)
                name, since = self.reaction
                active = self.gestures and tick - since < avatar_gestures.DURATION.get(name, 0)
                if self.gestures:
                    pose = avatar_gestures.animate(pose, t, name, tick - since, track is not None)
                frame = renderer.draw(pose, min(size * 2, 384), center=(0, 3.76, 0), span=7.87)
                self.images.append(frame if size == frame.width else frame.resize((size, size)))
                self.last_frame = monotonic()
                fps = 30 if track or active or t - changed < .3 else 18
                self.stop.wait(max(.002, 1 / fps - (monotonic() - tick)))
        except Exception as exc:
            self.error = f"{type(exc).__name__} : {exc}"
        finally:
            if renderer is not None:
                renderer.close()
