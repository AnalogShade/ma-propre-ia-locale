# Anna V2 dans Tkinter

Lancer Anna comme d’habitude. Le bouton **3D** ou **2D**, à droite de **Voix**, indique le mode actif et ouvre le choix. Le réglage `avatar_mode` est conservé dans les préférences. Par défaut, Anna charge d’abord le PNG puis affiche le buste animé dès que la première image est prête.

Le passage en 2D libère le contexte OpenGL. En cas d’erreur de rendu ou après dix secondes sans image lorsque le portrait est visible, le PNG de l’émotion courante reprend sa place. Le survol du bouton indique l’erreur. La préférence 3D reste enregistrée pour le prochain démarrage. Le menu permet aussi de réessayer immédiatement.

## Installation sur un autre poste

Conserver ensemble les quatre éléments suivants, avec leurs noms et emplacements actuels.

- `Anna 3D/Anna_V2.glb`
- `Anna 3D/Animation_V2/portrait.py`
- `Anna 3D/Animation_V2/mouvement.py`
- Le dossier `avatars` et ses sept PNG.

L’installation standard inclut la 3D. Pour compléter une installation existante, utiliser le Python de l’application.

```powershell
python -m pip install -r requirements-avatar.txt
```

Le pilote doit fournir OpenGL 3.3. Blender, le fichier .blend, les données de construction et la vidéo de démonstration ne sont pas utilisés pendant l’exécution. Sur le poste de développement, ONNX peut aussi provenir du dossier local `.anna/animation_v2/py313`.

## Fonctionnement

- `avatar_3d.py` réutilise le lecteur et les poses V2 sur un fil dédié. Une seule image attend Tkinter. Le dessin est suspendu lorsque le cadre est masqué. La cadence cible est de 18 images/s au repos et de 30 pendant la parole ou une transition. Le rendu interne est plafonné à 384 px.
- `avatar_audio.py` expose les durées de Siwis, UPMC et MLS dans une session ONNX en mémoire, limitée à deux fils de calcul CPU. Aucun modèle installé n’est réécrit. Si l’alignement est indisponible ou incohérent, le son reste prioritaire et l’expression continue sans articulation pour le bloc concerné.
- `tts_manager.py` utilise une seule synthèse par réplique pour obtenir les phonèmes et le PCM correspondant. Le rappel PortAudio date chaque portion de son à partir du temps de sortie annoncé par le périphérique.
- `live_voice.py` et `duplex_audio.py` associent les trames de 10 ms aux indices Piper avant rééchantillonnage. Une interruption invalide la piste de bouche avec le même événement que la parole. La référence envoyée à l’annulation d’écho reste le son réellement soumis au périphérique.

## Contrôles

`python -m pytest tests -q` lance les tests de l’application. `tests/test_avatar_3d.py` vérifie les alignements, les silences, la temporisation, la conversion des indices, l’interruption du direct et la libération du lecteur en cas d’erreur.

Pour un contrôle manuel, lire un message, l’interrompre puis relancer la lecture. En conversation vocale, interrompre une réponse et vérifier que les lèvres reviennent à la pose de l’émotion en cours. La latence acoustique peut varier selon le casque ou le pilote.
