"""Synthèse alignée sur CPU et horloge PortAudio, sans dépendance à Tkinter."""
from pathlib import Path
import json, wave
from collections import deque
from threading import Lock

HERE=Path(__file__).resolve().parent
VOICE=HERE.parents[1]/'voices/fr_FR-siwis-medium.onnx'
DEMO="Bonjour, je suis Anna. Je peux enfin te parler et te sourire."

def load_voice(path=VOICE):
    import sys
    deps=HERE.parents[1]/'.anna'/'animation_v2'/f'py{sys.version_info.major}{sys.version_info.minor}'
    if deps.is_dir() and str(deps) not in sys.path:sys.path.append(str(deps))
    import onnx, onnxruntime as ort
    from piper import PiperVoice
    from piper.config import PiperConfig
    config=PiperConfig.from_dict(json.loads(Path(str(path)+'.json').read_text('utf8')))
    model=onnx.load(str(path))
    if len(model.graph.output)==1:
        out='/Ceil_output_0'
        if not any(n.op_type=='Ceil' and out in n.output for n in model.graph.node):
            raise ValueError('Pas de durées compatibles pour cette voix')
        model.graph.output.append(onnx.helper.make_tensor_value_info(out,onnx.TensorProto.FLOAT,[1,1,None]))
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    opts.inter_op_num_threads=1
    opts.add_session_config_entry("session.intra_op.allow_spinning","0")
    session=ort.InferenceSession(model.SerializeToString(),sess_options=opts,providers=['CPUExecutionProvider'])
    return PiperVoice(session=session,config=config)

def chunks(voice,text,config=None):
    for chunk in voice.synthesize(text,syn_config=config,include_alignments=True):
        pcm=chunk.audio_int16_array
        spans=[(a.phoneme,int(a.num_samples)) for a in chunk.phoneme_alignments or []]
        if not spans or any(n<0 for _,n in spans) or sum(n for _,n in spans)!=len(pcm):
            raise ValueError('Durées incompatibles avec le PCM')
        yield pcm,chunk.sample_rate,spans

class Playback:
    """Un objet par flux. Le thread producteur fournit les blocs en avance.
    Passer callback à OutputStream (mono int16). Lire position(stream.time)
    sur le thread de rendu. stop() avant stream.abort() invalide la session.
    """
    def __init__(self,rate):
        self.rate=rate
        self.lock=Lock()
        self.queue=deque()
        self.windows=deque()
        self.offset=self.sent=0
        self.stopped=False

    def put(self,pcm,rate):
        if rate!=self.rate:raise ValueError('Fréquence modifiée')
        with self.lock:
            if not self.stopped and len(pcm):self.queue.append(pcm)

    def callback(self,outdata,frames,time_info,status):
        outdata.fill(0)
        with self.lock:
            filled=0
            while self.queue and filled<frames:
                pcm=self.queue[0]
                n=min(frames-filled,len(pcm)-self.offset)
                outdata[filled:filled+n,0]=pcm[self.offset:self.offset+n]
                self.offset+=n
                filled+=n
                if self.offset==len(pcm):
                    self.queue.popleft()
                    self.offset=0
            if filled:
                self.windows.append((time_info.outputBufferDacTime,self.sent,filled))
                self.sent+=filled

    def position(self,stream_time):
        with self.lock:
            while self.windows:
                start,index,count=self.windows[0]
                n=(stream_time-start)*self.rate
                if n<0:return None
                if n<count:return index+min(count-1,int(n+1e-7))
                self.windows.popleft()
            return None

    def stop(self):
        with self.lock:
            self.stopped=True
            self.queue.clear()
            self.windows.clear()

def demo():
    path=HERE.parent/'Apercus_V2/Anna_FR'
    voice=load_voice()
    spans=[]
    with wave.open(str(path.with_suffix('.wav')),'wb') as wav:
        wav.setparams((1,2,voice.config.sample_rate,0,'NONE',''))
        for pcm,rate,seq in chunks(voice,DEMO):
            print(rate,len(pcm),seq)
            wav.writeframes(pcm.tobytes())
            spans+=seq
    path.with_suffix('.json').write_text(json.dumps(dict(text=DEMO,rate=rate,spans=spans),ensure_ascii=False,indent=1),'utf8')
if __name__=='__main__':demo()
