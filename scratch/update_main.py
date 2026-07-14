import sys

with open('main.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Lignes 1 à 36 sont conservées, on enlève 37 à 249 (index 36 à 249)
# Puis on conserve le reste
new_lines = lines[:36] + lines[249:]

with open('main.py', 'w', encoding='utf-8') as f:
    f.writelines(new_lines)
