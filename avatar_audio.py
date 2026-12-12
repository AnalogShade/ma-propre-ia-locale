"""Pont entre Piper et le rig V2. Aucun accès à Tk depuis PortAudio."""
from collections import deque
from importlib import import_module
from inspect import signature
from pathlib import Path
import sys
from threading import Lock
from time import monotonic


def aligned_session(path):
    """Adaptation de parole.py aux deux noms de sortie des voix installées."""
    deps = Path(__file__).parent / ".anna/animation_v2" / f"py{sys.version_info.major}{sys.version_info.minor}"
    if deps.is_dir() and str(deps) not in sys.path:
        sys.path.append(str(deps))
    import onnx
    import onnxruntime as ort
    from piper import PiperVoice
    if "include_alignments" not in signature(PiperVoice.synthesize).parameters:
        raise ValueError("Version de Piper sans alignements")

    model = onnx.load(str(path))
    if len(model.graph.output) == 1:
        outputs = [out for node in model.graph.node if node.op_type == "Ceil"
                   for out in node.output if out in ("/Ceil_output_0", "w_ceil")]
        if len(outputs) != 1:
            raise ValueError("Sortie de durées Piper non reconnue")
        name = outputs[0]
        model.graph.output.append(onnx.helper.make_tensor_value_info(
            name, onnx.TensorProto.FLOAT, [1, 1, None]))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(model.SerializeToString(), sess_options=opts,
                                providers=["CPUExecutionProvider"])


def make_track(chunk, pcm, rate):
    motion = import_module("Anna 3D.Animation_V2.mouvement")
    spans = [(a.phoneme, int(a.num_samples)) for a in chunk.phoneme_alignments or ()]
    if not spans or any(n < 0 for _, n in spans) or sum(n for _, n in spans) != len(pcm):
        raise ValueError("Durées incompatibles avec le PCM")
    return motion.Track(rate, spans)


class MouthClock:
    """Fenêtres de sortie courtes, datées à partir de l'horloge du périphérique."""
    def __init__(self):
        self.windows = deque(maxlen=256)
        self.lock = Lock()

    def publish(self, timing, track, offset, duration, cancelled, lead=0):
        delay = timing.outputBufferDacTime - timing.currentTime if timing else 0
        start = monotonic() + max(0, delay) + lead
        with self.lock:
            self.windows.append((start, start + duration, track, offset, cancelled))

    def position(self):
        now = monotonic()
        with self.lock:
            while self.windows:
                start, end, track, offset, cancelled = self.windows[0]
                if cancelled.is_set() or now >= end:
                    self.windows.popleft()
                elif now < start:
                    break
                else:
                    return track, int(offset + (now - start) * track.rate)
        return None, None


class Output:
    """Un flux par lecture. Le producteur attend pendant que la file est pleine."""
    def __init__(self, clock, cancelled, volume):
        self.clock = clock
        self.cancelled = cancelled
        self.volume = volume
        self.queue = deque()
        self.offset = 0

    def put(self, stream, pcm, rate, track):
        while len(self.queue) >= 2:
            if self.cancelled.wait(.01):
                return
            if not stream.active:
                raise RuntimeError("Sortie audio interrompue")
        self.queue.append((pcm, rate, track))

    def callback(self, outdata, frames, timing, status):
        outdata.fill(0)
        filled = 0
        while self.queue and filled < frames and not self.cancelled.is_set():
            pcm, rate, track = self.queue[0]
            count = min(frames - filled, len(pcm) - self.offset)
            outdata[filled:filled + count, 0] = pcm[self.offset:self.offset + count] * self.volume()
            if track is not None:
                self.clock.publish(timing, track, self.offset, count / rate, self.cancelled,
                                   filled / rate)
            filled += count
            self.offset += count
            if self.offset == len(pcm):
                self.offset = 0
                self.queue.popleft()

    def drain(self, stream):
        while self.queue and not self.cancelled.wait(.005):
            if not stream.active:
                raise RuntimeError("Sortie audio interrompue")
