import os
import sys
sys.stdout.reconfigure(encoding='utf-8')

brain_dir = r"C:\Users\Utilisateur\.gemini\antigravity\brain"
cids_to_check = [
    "8065c2fe-6912-494e-898b-383c051ee9fb",
    "1397dcb7-eefb-432e-9a89-9134c89787ce",
    "e0566cc1-91de-4aba-8c02-a2a4f3f77d4e",
    "c8665289-3f36-496d-a9a2-653a405c6163",
    "ea50a657-8aaf-4e77-bb21-1ab1be3920dc",
    "f938b99e-2652-40bf-a2fe-955febc0e1a6",
    "b91bf9ab-cca8-4b67-adb2-e930e7853e32",
    "b408eeab-8f64-4c3c-a4c2-c54070b07e0c",
    "cdd3fb38-a1a3-4105-8047-23b49b82ddde",
    "f14d6dcb-9742-4f33-9424-f691fe74131b"
]

for cid in cids_to_check:
    c_path = os.path.join(brain_dir, cid)
    plan_file = os.path.join(c_path, 'implementation_plan.md')
    walk_file = os.path.join(c_path, 'walkthrough.md')
    
    print("="*80)
    print(f"CONVERSATION: {cid}")
    if os.path.exists(plan_file):
        with open(plan_file, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
        print("PLAN TITLE / HEADER:")
        for l in lines[:10]:
            print("  ", l.strip())
    else:
        print("NO PLAN FILE")
        
    if os.path.exists(walk_file):
        with open(walk_file, 'r', encoding='utf-8', errors='ignore') as f:
            w_lines = f.readlines()
        print(f"WALKTHROUGH: {len(w_lines)} lines")
        for l in w_lines[:5]:
            print("   W:", l.strip())
    else:
        print("WALKTHROUGH: NONE (NOT IMPLEMENTED OR NO WALKTHROUGH)")
