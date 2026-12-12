import os
import glob
import datetime

brain_dir = r"C:\Users\Utilisateur\.gemini\antigravity\brain"
anna_plans = []

for c in os.listdir(brain_dir):
    c_path = os.path.join(brain_dir, c)
    plan_path = os.path.join(c_path, 'implementation_plan.md')
    walk_path = os.path.join(c_path, 'walkthrough.md')
    trans_path = os.path.join(c_path, '.system_generated', 'logs', 'transcript.jsonl')
    
    if not os.path.exists(plan_path):
        continue
        
    try:
        with open(plan_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
    except Exception:
        continue
        
    is_anna = False
    keywords = ['ma propre ia', 'agent_controller', 'memory_manager', 'gui.py', 'ollama_manager', 'ai_engine', 'stt_manager', 'tts_manager', 'sd_manager']
    if any(k in content.lower() for k in keywords):
        is_anna = True
    elif os.path.exists(trans_path):
        try:
            with open(trans_path, 'r', encoding='utf-8', errors='ignore') as tf:
                line = tf.readline()
                if 'ma propre ia locale' in line:
                    is_anna = True
        except:
            pass
            
    if is_anna:
        lines = [l.strip() for l in content.splitlines() if l.strip()]
        title = lines[0] if lines else 'No Title'
        has_walk = os.path.exists(walk_path)
        walk_len = 0
        if has_walk:
            try:
                with open(walk_path, 'r', encoding='utf-8', errors='ignore') as wf:
                    walk_len = len(wf.read())
            except:
                pass
        anna_plans.append({
            'cid': c,
            'title': title,
            'has_walk': has_walk,
            'walk_len': walk_len,
            'mtime': os.path.getmtime(plan_path),
            'plan_path': plan_path,
            'walk_path': walk_path
        })

anna_plans.sort(key=lambda x: x['mtime'], reverse=True)
print(f"Total Anna-related plans: {len(anna_plans)}")
for p in anna_plans:
    dt = datetime.datetime.fromtimestamp(p['mtime']).strftime('%Y-%m-%d %H:%M')
    print(f"{dt} | {p['cid']} | walk:{p['has_walk']} (len:{p['walk_len']}) | {p['title'][:70]}")
