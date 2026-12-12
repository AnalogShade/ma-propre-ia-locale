import os
import sys
import json
import datetime

sys.stdout.reconfigure(encoding='utf-8')

brain_dir = r"C:\Users\Utilisateur\.gemini\antigravity\brain"

orphans = []

for cid in os.listdir(brain_dir):
    c_path = os.path.join(brain_dir, cid)
    if not os.path.isdir(c_path):
        continue
        
    plan_path = os.path.join(c_path, 'implementation_plan.md')
    walk_path = os.path.join(c_path, 'walkthrough.md')
    trans_path = os.path.join(c_path, '.system_generated', 'logs', 'transcript.jsonl')
    
    if not os.path.exists(plan_path):
        continue
        
    try:
        with open(plan_path, 'r', encoding='utf-8', errors='ignore') as f:
            plan_content = f.read()
    except Exception:
        continue
        
    # Vérification si lié à ce projet
    is_anna = False
    keywords = [
        'ma propre ia', 'agent_controller', 'memory_manager', 'gui.py', 
        'ollama_manager', 'ai_engine', 'stt_manager', 'tts_manager', 
        'sd_manager', 'code_editor', 'command_runner', 'intent_router',
        'file_manager', 'planning_agent'
    ]
    if any(k in plan_content.lower() for k in keywords):
        is_anna = True
    elif os.path.exists(trans_path):
        try:
            with open(trans_path, 'r', encoding='utf-8', errors='ignore') as tf:
                line = tf.readline()
                if 'ma propre ia locale' in line:
                    is_anna = True
        except:
            pass
            
    if not is_anna:
        continue
        
    lines = [l.strip() for l in plan_content.splitlines() if l.strip()]
    title = lines[0] if lines else "Sans titre"
    
    has_walkthrough = os.path.exists(walk_path)
    walk_content = ""
    if has_walkthrough:
        try:
            with open(walk_path, 'r', encoding='utf-8', errors='ignore') as wf:
                walk_content = wf.read()
        except:
            pass
            
    mtime = os.path.getmtime(plan_path)
    dt = datetime.datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M')
    
    # Critères pour identifier un plan non complété ou partiellement complété:
    # 1. Pas de walkthrough
    # 2. Walkthrough très court (< 300 caractères)
    # 3. Mention de TODO ou "non implémenté" ou demande explicite de non exécution
    is_orphan = False
    status = "Implémenté"
    if not has_walkthrough:
        is_orphan = True
        status = "Orphelin (Aucun walkthrough généré)"
    elif len(walk_content.strip()) < 300:
        is_orphan = True
        status = f"Partiel / Suspect (Walkthrough court: {len(walk_content.strip())} car.)"
        
    orphans.append({
        "cid": cid,
        "date": dt,
        "title": title,
        "has_walkthrough": has_walkthrough,
        "walk_len": len(walk_content),
        "status": status,
        "is_orphan": is_orphan,
        "plan_snippet": "\n".join(lines[:12])
    })

print(f"Total plans analysés pour Anna : {len(orphans)}")
unimplemented = [p for p in orphans if p["is_orphan"]]
print(f"Total plans non implémentés ou orphelins : {len(unimplemented)}\n")

for p in sorted(unimplemented, key=lambda x: x["date"], reverse=True):
    print("=" * 80)
    print(f"Date   : {p['date']} | Conv ID : {p['cid']}")
    print(f"Titre  : {p['title']}")
    print(f"Statut : {p['status']}")
    print("Extrait du plan :")
    for l in p['plan_snippet'].splitlines()[:6]:
        print("   ", l)
