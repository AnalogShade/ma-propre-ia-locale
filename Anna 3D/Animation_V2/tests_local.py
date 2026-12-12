"""Tests sans haut-parleur. Le temps de rendu comprend la lecture du framebuffer."""
from types import SimpleNamespace
import wave,time,json
import numpy as np
from mouvement import Track,pose,EMOTIONS,VISEMES
from parole import Playback
from portrait import Portrait,OUT

def test_pcm():
    meta=json.loads((OUT/'Anna_FR.json').read_text('utf8'))
    track=Track(meta['rate'],meta['spans'])
    with wave.open(str(OUT/'Anna_FR.wav'),'rb') as wav:
        assert track.rate==wav.getframerate() and track.total==wav.getnframes()
        pcm=np.frombuffer(wav.readframes(wav.getnframes()),'<i2')
    assert track.sample(None)==({},0)
    assert track.sample(track.total)==({},0)
    player=Playback(track.rate)
    player.put(pcm[:800],track.rate)
    def pull(at,n):
        out=np.full((n,1),-1,'i2')
        player.callback(out,n,SimpleNamespace(outputBufferDacTime=at),None)
        return out[:,0]
    assert np.array_equal(pull(1,512),pcm[:512])
    s=pull(1+512/track.rate,512)
    assert np.array_equal(s[:288],pcm[512:800]) and not s[288:].any()
    assert player.position(.995) is None
    assert player.position(1+700/track.rate)==700
    assert player.position(1.05) is None
    player.put(pcm[800:],track.rate)
    assert np.array_equal(pull(2,1024),pcm[800:1824])
    assert player.position(2)==800
    player.stop()
    player.put(pcm,track.rate)
    assert player.position(2.01) is None and not pull(2.1,256).any()
    for ph,key in zip('mbpfvaiouyl',['MBP']*3+['FV']*2+['A','I','O','OU','U','L']):
        tr=Track(22050,[(ph,1500)])
        values,active=tr.sample(750)
        assert values==VISEMES[key] and active==1
        for name in EMOTIONS:
            d=pose(1.53,name,track=tr,index=750)
            assert d['Blink.L']==1 and d['Squint.R']==d['Wide.L']==0
            if key=='MBP':assert d['Jaw'][0]==0 and not d.get('Part')
    print('PCM, silence, reprise, arrêt, 11 phonèmes x 7 expressions OK')
    return track

def bench(track):
    renderer=Portrait()
    print(renderer.ctx.info['GL_RENDERER'])
    for size in [232,320]:
        times=[]
        for i in range(95):
            start=time.perf_counter()
            t=i/30
            d=pose(t,'happy',.45,track,int(track.rate*t))
            renderer.draw(d,size)
            if i>=5:times.append((time.perf_counter()-start)*1000)
            time.sleep(.025)
        print(size,'px médiane/p95 ms',np.percentile(times,[50,95]).round(3))
    renderer.close()

if __name__=='__main__':bench(test_pcm())
