# Anna 3D • V2 animée

## Voir Anna

- [Démonstration vidéo de 20 s](Apercus_V2/Anna_Demo.mp4) avec la voix française Siwis et les sept expressions. Les images proviennent du lecteur GLB. [Rendu Cycles du même personnage](Apercus_V2/Blender.png).
- [Fichier Blender principal](Anna_3D_002.blend) avec son intégré. Dans la vue 3D, appuyer sur **Espace** pour jouer ou arrêter. Le début contient la parole. Les expressions commencent à l’image 181. La caméra est cadrée sur le buste.
- [Version sans parole](Etapes_V2/05_Expressions.blend) avec une boucle de 14 s. [Planche des sept expressions](Apercus_V2/05_Emotions.png) et [positions de la bouche](Apercus_V2/06_Visemes.png).

## Faire parler Anna en direct dans Blender

1. Ouvrir **Anna_Direct.cmd** sous Windows. Le lanceur ouvre une session distincte sur [07_Direct.blend](Etapes_V2/07_Direct.blend) avec le script local du panneau. L’ouverture du seul fichier .blend laisse le rig au repos. Éviter de cumuler cette session avec la VR.
2. Dans la vue 3D, choisir l’onglet **Anna** dans la barre latérale droite. La touche **N** affiche ou masque la barre. L’animation de repos démarre automatiquement. Laisser la lecture de la chronologie arrêtée.
3. Choisir une émotion et saisir un court texte en français. **Parler** lance la synthèse locale puis le son. **Arrêter** interrompt la voix et rend à la bouche la pose de l’émotion choisie. Les premières secondes sont consacrées au chargement de la voix et à la synthèse complète de la réplique.
4. Fermer cette session sans enregistrer pour garder le rig de départ. Pour conserver une pose manuelle, utiliser un fichier distinct.

Le lanceur utilise Blender 5.1 installé dans Program Files et le Python externe accessible par la commande `python`. Le calcul de la voix est séparé de l’interface Blender. Les deux processus communiquent par mémoire partagée locale. Aucun serveur ni installation d’extension Blender ne sont nécessaires.

## Fichiers de travail

| Fichier dans Etapes_V2 | Usage |
|---|---|
| 00_Avant_Rig_002.blend | Copie vérifiée du fichier principal avant remplacement |
| 03_Bouche_Securite.blend | Copie de sécurité de la géométrie avant rig |
| 04_Rig.blend | Neuf os, 27 déformations récupérées et Breath |
| 04b_Contacts.blend | Même rig avec les correctifs ContactFV et Cover |
| 05_Expressions.blend | Sept émotions avec respiration, mouvements du regard, clignements et balancement discret des pointes |
| 06_Parole_FR.blend | Version animée à 30 images/s avec réplique et piste sonore intégrée, identique à la V2 principale lors de la livraison |
| 07_Direct.blend | Copie de 04b réservée à la session interactive |

## Développement et contrôles

Les scripts de cette version sont dans [Animation_V2](Animation_V2/). Les scripts Blender de construction travaillent avec `--background --factory-startup --disable-autoexec -t 2`. Les étapes de construction refusent d’écraser leur destination. Conserver ensemble la démo WAV, son JSON et les animations associées. Une nouvelle synthèse peut changer les durées.

- `controle.py` vérifie les données de reprise. `rig.py`, `contacts.py`, puis `animation.py -- 05` et `animation.py -- 06` produisent les jalons. `validation.py` compare les poses lues après réouverture de la V2 avec les poses attendues.
- `export.py` exporte [Anna_V2.glb](Anna_V2.glb) depuis 04b avec squelette et 30 déformations pilotables. Les mouvements sont calculés en direct par `mouvement.py`. Le GLB seul s’ouvre au repos. La réimportation dans Blender par `reimport.py` a confirmé neuf os, neuf maillages et 30 déformations. La couleur par sommet est transmise dans COLOR_0. Le GLB regroupe métal et rugosité dans une même image, ce qui donne trois images pour quatre cartes originales.
- `scene.py` applique les poses dans Blender. `portrait.py` est le lecteur OpenGL léger propre à ce GLB. Il utilise les couleurs, la texture principale et un éclairage simplifié. Les images de la vidéo peuvent donc différer du rendu Cycles.
- `parole.py` expose les durées du modèle Siwis dans une copie en mémoire. `lecteur.py` associe les poses aux échantillons PCM à partir de l’horloge du périphérique de sortie PortAudio. Chaque réplique possède sa propre session. `direct_blender.py` lit le résultat à environ 30 Hz. `liaison.py` gère l’échange local et l’annulation.
- Les essais sans son couvrent l’alignement PCM, le retard initial, le silence, la reprise, l’interruption et les poses combinées. Le test en arrière-plan sur 07 utilise `-P direct_blender.py -- --test`. Le son réel et les commandes du panneau en fenêtre restent à essayer. La voix validée est `fr_FR-siwis-medium.onnx`.
- `python tests_local.py` mesure aussi le rendu GLB avec lecture de l’image en mémoire. Sur la RTX 2060, 90 images après préchauffage donnaient 1,04 ms en médiane et 1,47 ms au 95e centile à 232 px, puis 2,59 et 5,25 ms à 320 px. Ces mesures excluent Tkinter, le démarrage et la synthèse.
- Pour la future intégration, conserver le repli PNG. Créer le contexte de rendu sur un seul fil dédié, transmettre uniquement la dernière image disponible et créer ImageTk.PhotoImage dans la boucle Tkinter. Réutiliser les échantillons de la synthèse alignée, car deux synthèses du même texte peuvent produire des durées différentes. Les clés d’émotion sont celles de `emotion_manager.py`.

Environnement testé sous Windows avec Python 3.13, piper-tts 1.4.2, onnxruntime 1.26.0, onnx 1.23.2, ml_dtypes 0.7.0, numpy 2.3.3, sounddevice 0.5.5, moderngl 5.12.0 et Pillow 11.3.0. Les deux dépendances supplémentaires onnx et ml_dtypes sont conservées localement dans `.anna/animation_v2/py313` à la racine du projet, hors Git. Lors d’un transfert, les réinstaller dans le Python utilisé ou recréer ce dossier. Aucun modèle de voix installé n’a été réécrit.

