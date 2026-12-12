# Anna 3D — Passation du 12 décembre 2026

## Mise à jour après reprise • 12 décembre 2026

**La V2 animée est maintenant dans [Anna_3D_002.blend](<Anna 3D/Anna_3D_002.blend>).** Elle correspond à [06_Parole_FR.blend](<Anna 3D/Etapes_V2/06_Parole_FR.blend>). Les étapes 00 à 03 et les sources de Reprise_V2 sont intactes. La copie de sécurité de 03 est 03_Bouche_Securite.blend. L’ancien fichier principal est conservé sous 00_Avant_Rig_002.blend dans Etapes_V2.

Lire le [mode d’emploi](<Anna 3D/MODE_EMPLOI_V2.md>) pour la suite. Le lanceur Anna_Direct.cmd ouvre 07_Direct.blend avec le panneau Anna et la synthèse Siwis. Les scripts sont dans Animation_V2 et les résultats dans Apercus_V2. Le fichier Anna_V2.glb contient le rig pilotable au repos. Les empreintes de livraison figurent dans Anna 3D/SHA256_V2.txt.

Le prochain contrôle concerne le panneau interactif et la synchronisation sur la sortie audio physique. L’essai automatisé sans son a vérifié la synthèse, le mouvement dans Blender et l’interruption avec une horloge simulée. L’intégration Tkinter reste ultérieure. Ne pas relancer les étapes de reconstruction pour poursuivre ce travail.

## Historique du point de reprise avant rig

**La dernière étape enregistrée est [03_Bouche.blend](<Anna 3D/Etapes_V2/03_Bouche.blend>).** Commencer par la rouvrir en lecture seule dans Blender 5.1.1 en arrière-plan. Vérifier les neuf maillages, les matériaux, les quatre images intégrées et la pose neutre. Puis travailler dans un nouveau fichier `Anna 3D/Etapes_V2/04_Rig.blend`. Préserver les étapes 00 à 03.

**Les 27 déformations préparées sont dans [stage3.pkl](<Anna 3D/Reprise_V2/stage3.pkl>).** Le fichier Blender 03 contient la géométrie au repos. Son absence de clés de forme, de groupes de sommets et d’armature est prévue. Ne pas refaire les yeux ou la bouche pour cette raison.

L’utilisateur a approuvé le plan et autorisé le travail dans la V2. Conserver la V1 intacte. Le fichier principal `Anna 3D/Anna_3D_002.blend` est encore identique à 00. À la fin, reporter le résultat validé dans la V2 après avoir vérifié qu’elle n’a pas été modifiée entre-temps, y compris dans une session Blender ouverte. Garder une copie avant remplacement.

## Conditions de travail

- Projet Windows, PowerShell, branche existante `main`. Le dépôt contient déjà des modifications de l’utilisateur. Ne pas les annuler. Pas de nouvelle branche demandée.
- L’utilisateur travaille dans une autre application. Privilégier Blender en arrière-plan, sans prise de focus, sans lecture sonore et sans déplacement de souris. Le PC a redémarré brutalement pendant une utilisation simultanée de la VR. La cause est inconnue. Lancer un seul travail lourd à la fois, limiter les fils CPU, privilégier les contrôles légers et éviter les rendus GPU en série pendant la VR.
- Blender installé dans `C:\Program Files\Blender Foundation\Blender 5.1\blender.exe`. Vérifier le fichier actif avant toute opération par MCP. L’ancienne session ne peut pas être présumée ouverte après le redémarrage.
- Sauvegarde distincte à chaque jalon. Montrer les résultats importants en images directement dans la conversation. L’utilisateur n’a pas pu ouvrir le [diagnostic HTML](<Anna 3D/Diagnostic_Anna_002.html>) initial. Ce rapport facultatif décrit le modèle avant intervention.

## Origine et sauvegardes

Portrait de référence [avatars/neutral.png](avatars/neutral.png), converti en buste avec Meshy T3 Preview. Garder le carré bleu-violet et ses espaces entre mèches, les iris cyan, le contour des lèvres, les circuits des joues et le col avec le A. Éviter tout remaillage ou dépliage UV global.

| Fichier dans Anna 3D/Etapes_V2 | État enregistré |
|---|---|
| 00_Original.blend | Copie de la V2 avant intervention. Un objet model, 13 993 sommets, 14 527 faces, 26 801 triangles, un matériau, quatre textures intégrées. |
| 01_Cheveux_Nez.blend | Séparation des principaux éléments, reprise de la paroi derrière l’oreille droite, raccord violet arrière, tache bleue du sommet et transfert UV local entre les narines. |
| 02_Regard.blend | Globes indépendants, iris recréés à partir des couleurs du modèle, paupières et cils reconstruits. Contrôles visuels de clignement en prévisualisation externe. |
| 03_Bouche.blend | Lèvres reconstruites localement, cavité, deux arcades de 12 dents stylisées chacune avec gencives et langue. Total de 26 728 faces avant triangulation. |

Blender avait confirmé l’enregistrement de 03 avant la panne. Après redémarrage, les fichiers sont présents et leurs empreintes ont été relevées. **La réouverture de 03 dans Blender reste à faire.** Empreintes SHA-256 relevées après redémarrage, à utiliser pour détecter les changements ultérieurs.

```text
00  5BF59534D42E7C2FFB79C0AE71177DC26549A2E7005979BB298C2982381B22F5
01  E68A8622CDA16205CF301147F39CAE3071CB63A838979E51DEC57FB6AD769032
02  9DACFF885149DE018DBE55AE01379B73F5BB79AE45E19D61F6B14F34F9768FDD
03  21242687F9F9DFE6A586F1167B6B297186A95060EB9D8EA565E0C909413D3AA6
```

## Données techniques récupérées

[Anna 3D/Reprise_V2](<Anna 3D/Reprise_V2>) contient 11 scripts, les trois fichiers de construction, `anna.npz`, la texture de couleur originale et `SHA256.txt`. Copies vérifiées par empreinte depuis le répertoire temporaire. Les scripts passent l’analyse syntaxique et la lecture de stage3 a confirmé les neuf enregistrements. Conserver ce dossier comme source et travailler sur une copie. Les fichiers pickle sont des données Python locales de cette session. Ne pas charger une version de provenance inconnue.

| Objet | Sommets | Os de base prévu | Déformations préparées |
|---|---:|---|---|
| Anna.Chevelure | 5 861 | Head | Sway |
| Anna.Tenue | 2 459 | Chest | Respiration à construire |
| Anna.Implants | 1 130 | Head | Suivi de tête |
| Anna.Visage | 7 084 | Head | 24 clés et 2 855 affectations de poids explicites |
| Anna.Oeil.L et Anna.Oeil.R | 3 386 chacun | Eye.L et Eye.R | Rotation autour du centre de chaque globe |
| Anna.Dents.Haut | 1 092 | UpperTeeth | Solidaire de Head |
| Anna.Dents.Bas | 1 092 | Jaw | Solidaire de Jaw |
| Anna.Langue | 610 | Tongue | TipUp et TipFront |

Les champs de chaque enregistrement sont `name`, `V` (positions), `F` (faces), `UV`, `C` (couleurs sRGB par coin), `M` (matériaux), `B` (os par défaut), `K` (déplacements par clé et indice de sommet) et `W` (poids par sommet, par défaut 100 % sur B). Le matériau original utilise les textures intégrées. Les ajouts utilisent notamment l’attribut de couleur `Couleur`. Contrôler sa conservation à l’export.

### Chemin recommandé pour le rig

1. Comparer `V` avec les coordonnées locales des sommets de chaque objet de 03, dans le même ordre, avec une petite tolérance numérique. Si elles concordent, appliquer à 03 la logique de `author.py` pour créer Basis, les clés par addition des déplacements et les groupes de sommets. Garder les poids explicites de la mâchoire et du cou. Ne pas réordonner les sommets.
2. Créer une armature avec racine, Chest, Neck, Head, Jaw, Eye.L, Eye.R, UpperTeeth et Tongue. Ajouter les modificateurs Armature. Les axes du modèle sont Z vers le haut et −Y vers l’avant. La gauche d’Anna est +X. Centres des yeux (±0,578, −1,327, 4,970), rayon 0,398. Pivot expérimental de mâchoire (0, −0,41, 4,31), rotation autour de X positive, environ 0,168 radian pour un A ouvert. Tenir compte des axes locaux des os.
3. Les clés bilatérales avec suffixes .L et .R sont Blink, Wide, Squint, Smile, Frown, BrowUp, BrowIn et BrowDown. Les autres sont Part, Stretch, Round, Purse, Press, Bite, UpperLift et LowerDrop. Sway accepte les valeurs négatives. Contrôler les interférences entre clignement, sourire, regard et parole.
4. Les essais dans `poses.py` simulent les déformations hors Blender. Le fichier n’est pas une animation finale. Vérifier de nouveau les lèvres jointes, les commissures, les angles de trois quarts, les contacts F/V, les dents sur O/U et la langue sur L. Le dernier contrôle des données reconstruites ne trouvait plus d’arête à plus de deux faces. Il reste des bords ouverts dont certains sont volontaires.

**Attention à author.py**. Ce script repart exclusivement de `00_Original.blend` dans un processus Blender en arrière-plan et remplace le maillage en mémoire. Il écrit au chemin fourni, avec sauvegarde automatique des versions désactivée. Le mode `stage4` exige `stage4.pkl` et `rig.py`, qui n’existent pas encore. Pour reconstruire 03 si nécessaire, lancer ce script avec `stage3` et une destination inédite. Il lit le pickle à côté du script. Exemple depuis la racine du projet en PowerShell.

```powershell
$blender = 'C:\Program Files\Blender Foundation\Blender 5.1\blender.exe'
$destination = Join-Path $PWD 'Anna 3D/Etapes_V2/03_Recuperation.blend'
if (Test-Path -LiteralPath $destination) { throw 'Choisir une destination libre.' }
& $blender --background --factory-startup --disable-autoexec -t 4 'Anna 3D/Etapes_V2/00_Original.blend' --python-exit-code 1 -P 'Anna 3D/Reprise_V2/author.py' -- stage3 $destination
```

Les scripts de construction externes utilisaient Python 3.13, NumPy, SciPy, NetworkX, Pillow et triangle 20250106. `look.py` et `poses.py` utilisent aussi ModernGL et sollicitent le GPU. Les scripts s’attendent à trouver leurs données dans le répertoire courant. Certains chemins de `meshlib.py` sont absolus. Les dépendances temporaires ne sont pas archivées. Pour exploiter le pickle directement dans Blender, NumPy intégré suffit.

## Suite du plan approuvé

1. Rig et contrôles de déformation. Vérifier la position neutre, la rotation du regard, le clignement complet et la stabilité du col.
2. Reprendre les sept états des fichiers PNG et de `emotion_manager.py` — neutral, happy, amused, surprised, thoughtful, sad et worried. Ajouter respiration, petites rotations, pauses du regard et mouvement discret des pointes.
3. Synchronisation française. Tester M/B/P, F/V, A, I, O, OU, U et L. Synchroniser les poses avec la lecture effective, y compris l’interruption du flux. `tts_manager.py` fournit les blocs PCM de Piper et la fréquence. Les modèles Siwis et UPMC installés n’ont pas fourni les alignements directement.
4. Un essai réussi avec `voices/fr_FR-siwis-medium.onnx` a exposé dans une copie en mémoire la sortie intermédiaire `/Ceil_output_0` de type FLOAT et forme [1, 1, dynamique]. Utiliser ONNX et ONNX Runtime CPU, puis `PiperVoice.synthesize(..., include_alignments=True)` et `phoneme_alignments[].num_samples`. Vérifier que les durées correspondent au PCM de la même synthèse. Ce nom de sortie est spécifique au modèle testé. Aucune voix installée modifiée, aucun audio de démo sauvegardé, aucune liaison terminée. Réplique testée — « Bonjour, je suis Anna. Je peux enfin te parler et te sourire. »
5. Export GLB sur copie, réimportation de contrôle des os, clés, couleurs et textures, mesure des performances à la taille du panneau. L’intégration Tkinter est prévue ultérieurement. Garder le repli PNG et éviter de bloquer la boucle graphique. Aucun fichier de l’application n’a été modifié par cette intervention.
