# 🌸 Anna - Votre Assistante IA Personnelle et Locale

Bienvenue dans le projet **Anna** ! 🚀

Anna est une assistante virtuelle intelligente conçue pour fonctionner **directement sur votre ordinateur**, de manière 100% locale. Que vous souhaitiez discuter, générer des images, analyser des documents visuels, piloter votre environnement vocalement ou même déléguer des tâches de création et d'édition de fichiers, Anna est là pour vous accompagner au quotidien.

---

## 🚀 Démarrage rapide (Moins de 2 minutes)

Pour essayer Anna immédiatement :

1. **Installez Python** (version 3.10 ou supérieure) — *pensez à cocher "Add Python to PATH" lors de l'installation sous Windows*.
2. **Installez Git** sur votre ordinateur.
3. **Clonez le dépôt** dans un terminal :
   ```bash
   git clone https://github.com/AnalogShade/ma-propre-ia-locale.git
   cd ma-propre-ia-locale
   ```
4. **Ouvrez le dossier du projet** et lancez l'application :
   * **Sous Windows** : Double-cliquez sur le fichier `lancer_ia.bat` ou lancez `python main.py` dans votre terminal.
   * **Sous macOS / Linux** : Lancez `python main.py` dans votre terminal.
5. **Laissez faire le vérificateur automatique** : Au premier démarrage, s'il manque des modules Python nécessaires, cliquez simplement sur le bouton **Installer dépendances Python** dans la fenêtre qui s'affiche.
6. **Démarrez Anna** !

*Pour aller plus loin et débloquer toutes les fonctionnalités (IA de discussion, voix, génération d'images), consultez les sections détaillées ci-dessous.*

---

## Avatar 3D animé

![Les sept expressions d’Anna](Anna%203D/Apercus_V2/05_Emotions.png)

Le modèle 3D est inclus dans le dépôt et dans le ZIP GitHub. Pour installer les dépendances depuis la racine du projet, lancez `python -m pip install -r requirements.txt`. Cette commande met aussi à niveau Piper sur les installations existantes.

Anna affiche le buste animé directement dans Tkinter, sans Blender. Le bouton **3D** à côté de **Voix** permet de revenir aux portraits 2D. Le rendu nécessite OpenGL 3.3. Si le lecteur ne démarre pas, Anna affiche automatiquement les PNG.

Dans **Voix**, choisissez une voix française et acceptez son téléchargement au premier usage. La synchronisation labiale fonctionne en lecture et en conversation vocale. Les modèles de voix et de conversation se téléchargent séparément.

[Démo vidéo](Anna%203D/Apercus_V2/Anna_Demo.mp4) · [Guide Tkinter](ANNA_3D_TKINTER.md) · [Sources Blender et animation](Anna%203D/MODE_EMPLOI_V2.md)

## 1. Présentation du projet

### 🤔 Qu'est-ce qu'Anna ?
Anna est un compagnon virtuel intelligent sous forme d'application de bureau. Elle allie la puissance des grands modèles de langage (LLM), de la vision par ordinateur, de la reconnaissance vocale et de la génération d'images pour vous offrir une interface d'interaction complète et autonome. 

### 🎯 Les objectifs d'Anna
L'objectif principal d'Anna est de rendre l'IA avancée accessible à tous, sans dépendance à des abonnements payants ou à des connexions internet permanentes. Anna est conçue pour être :
* **Pratique** : Elle s'intègre à votre espace de travail et peut manipuler des fichiers sur demande.
* **Humaine** : Elle possède un avatar et une personnalité chaleureuse avec laquelle vous pouvez interagir à l'écrit comme à l'oral.
* **Modulaire** : Elle s'adapte à vos ressources matérielles en activant ou désactivant ses modules selon ce qui est installé sur votre PC.

### 🛡️ Nos principes fondamentaux
* **Traitement local**. Les modèles installés, les images, les fichiers et l'historique sont traités sur votre machine. Quand l'accès au Web est activé, les moteurs et les sites consultés reçoivent les requêtes nécessaires à la recherche.
* **Accès Web configurable**. Vous contrôlez la recherche et la consultation de sites depuis les réglages de conversation.
* **Open Source** : Le code est transparent, auditable et ouvert aux contributions pour grandir grâce à la communauté.
* **Résilience** : Pas de plantage si un composant externe (comme un micro ou un GPU puissant) est absent. Anna s'adapte !

---

## 2. Fonctionnalités actuelles

Voici ce qu'Anna est capable de faire aujourd'hui :

* **💬 Conversation naturelle et intelligente** : Dialogue fluide et contextuel avec des modèles d'IA locaux.
* **🌐 Recherche Web et lecture de pages**. Anna décide quand chercher une information actuelle ou incertaine, peut ouvrir une URL publique et joint les liens des sources dans ses réponses écrites.
* **🎙️ Reconnaissance vocale (STT - Speech-to-Text)** : Parlez à Anna avec votre micro (propulsé localement par Whisper).
* **🗣️ Synthèse vocale (TTS - Text-to-Speech)** : Anna lit ses réponses à haute voix avec une intonation naturelle (propulsé localement par Piper TTS).
* Le bouton **Conversation vocale** lance un échange bidirectionnel avec Whisper Small, Ollama et la voix Piper sélectionnée. Anna continue d’écouter pendant qu’elle parle. Reprenez la parole pour couper sa réponse. WebRTC filtre l’écho de sa voix localement. Le bouton **Interrompre** permet aussi de couper une réponse, et **Terminer le direct** ferme le micro.
  Les entrées `[DIRECT AUDIO]` de `diagnostic.log`, dans le dossier de données d’Anna, indiquent quand la parole est confirmée, quand une coupure survient et si Whisper a accepté la transcription. Elles contiennent des mesures et des décisions de détection.
* Dans le menu **Réglages → Conversation**, la préférence de dialogue permet de personnaliser le ton et la longueur des réponses. Le rythme adaptatif peut ajuster le débit et les pauses entre les phrases en conversation vocale. Ces choix sont facultatifs et enregistrés localement.
* **📂 Gestion et édition de fichiers** : Anna peut analyser, modifier ou créer des fichiers de code ou de texte dans son dossier de travail, sous votre validation.
* **👁️ Support multimodal (Vision)** : Capacité d'analyser des images et d'en décrire le contenu (avec des modèles compatibles).
* **🎨 Génération d'images** : Création d'illustrations à partir de vos descriptions textuelles (via Stable Diffusion).
* **⚙️ Vérification automatique des dépendances** : Un outil intelligent s'occupe de valider votre environnement au démarrage.
* **📉 Mode dégradé adaptatif** : L'application désactive proprement les fonctionnalités associées aux composants matériels ou logiciels manquants sans bloquer le lancement global.

### Rechercher sur le Web et consulter l’heure locale

La recherche est activée par défaut dans la conversation écrite et vocale avec un modèle Ollama installé sur votre PC. Vous pouvez la désactiver dans **Réglages de l’application → Conversation… → Autoriser la recherche et la lecture de pages Web**.

Le modèle interprète votre demande dans la langue que vous utilisez. Il décide s’il a besoin d’une source et lance aussi la recherche quand vous la demandez explicitement, même s’il connaît la réponse. Essayez « Quelle est la dernière version stable de Firefox ? », « Look up the capital of Canada online » ou « Résume https://www.python.org/about/ ». Pour la date et l’heure locales, Anna utilise l’horloge et le fuseau du système.

Le modèle choisit les mots-clés et la langue de la requête sur le PC. Anna envoie la requête au formulaire HTML public de DuckDuckGo et essaie la page de recherche Bing quand DuckDuckGo ne fournit aucun résultat exploitable. Elle extrait ensuite le texte des pages avec Beautiful Soup, sur votre machine et sans clé d’API. Les pages publiques en HTML ou en texte brut sont prises en charge. Les sites dont le contenu dépend de JavaScript, d’un compte ou d’un abonnement peuvent fournir un texte incomplet. [DuckDuckGo HTML](https://duckduckgo.com/duckduckgo-help-pages/features/non-javascript) · [Beautiful Soup](https://www.crummy.com/software/BeautifulSoup/)

En vocal et en dictée, Whisper détecte la langue parlée à chaque prise de parole. Dans **Réglages de l’application**, **Langue préférée en cas de doute** propose le choix **Automatique** par défaut. Vous pouvez chercher une langue par son nom pour la privilégier lorsque les scores sont proches. Une détection nette prime sur la préférence. La prononciation de la réponse dépend de la voix Piper sélectionnée. [faster-whisper](https://github.com/SYSTRAN/faster-whisper/blob/master/faster_whisper/transcribe.py)

Les index de recherche sont ceux des moteurs publics. Pour un autre mode de déploiement, SearXNG permet d’héberger un métamoteur sur votre machine et YaCy peut constituer votre propre index des sites explorés. [SearXNG](https://docs.searxng.org/) · [YaCy](https://yacy.net/)

### Déplacer les données personnelles d’Anna

Anna regroupe l’historique, les profils, les souvenirs, les réglages, les pièces jointes et les images générées dans un dossier distinct du code. Sous Windows, une nouvelle installation utilise par défaut `%LOCALAPPDATA%\Projet Anna\data`.

Chaque ouverture commence une nouvelle conversation. La mémoire SQLite archive les messages et Anna charge une fenêtre récente pour dialoguer. Elle peut terminer en arrière-plan l’examen des tours en attente et rappeler les souvenirs durables pertinents. La compression résume les échanges plus anciens de la conversation en cours lorsqu’elle est activée. La commande `/clear` efface l’historique actif et son résumé. Les profils et les souvenirs durables sont conservés.

Au premier lancement après une mise à jour, Anna propose de migrer les anciens fichiers de mémoire JSON. Elle conserve une sauvegarde et vérifie que les données présentes dans les fichiers sont importées avant d’activer SQLite. Une confirmation s’affiche après la réussite. La section **Données personnelles** des réglages indique ensuite la base utilisée par Anna.

Pour changer d’emplacement, ouvrez **Réglages de l’application → Déplacer mes données…** et choisissez un dossier dédié vide. Anna inclut la mémoire et les images générées, vérifie les copies et active ensuite le nouveau dossier. En cas d’interruption, revenez dans les réglages pour reprendre le déplacement ou terminer le nettoyage. Anna garde sa base de travail sur le disque local. Une copie portable de la base est publiée dans le dossier choisi lors de la migration, avant un déplacement et à la fermeture.

Si d’anciennes données ont déjà été commitées, elles restent dans l’historique Git après le déplacement.

---

## 3. Prérequis

Pour qu'Anna fonctionne au maximum de ses capacités, vous aurez besoin de quelques éléments installés sur votre ordinateur.

### 🛠️ Obligatoire
Ces deux outils sont indispensables pour lancer le projet de base :
1. **Python (version 3.10 ou supérieure)** : Le langage de programmation dans lequel est écrit Anna.
   * *⚠️ Très important sous Windows :* Lors de l'installation de Python, pensez à cocher la case **"Add Python to PATH"** (Ajouter Python au PATH) sur le premier écran de l'installateur.
2. **Git** : Permet de récupérer le projet et de le mettre à jour facilement.

### 🌟 Optionnel mais recommandé
Ces composants permettent de débloquer tout le potentiel d'Anna :
1. **Ollama** : Le logiciel qui permet de faire tourner le modèle de langage localement.
   * Téléchargeable gratuitement sur [ollama.com](https://ollama.com).
2. **Le modèle gemma4:latest** :
   * Une fois Ollama installé et lancé, ouvrez un terminal et tapez `ollama pull gemma4:latest` pour télécharger le modèle recommandé.
3. **AUTOMATIC1111 Stable Diffusion WebUI** :
   * Nécessaire pour la génération d'images. Stable Diffusion doit être configuré pour accepter les requêtes externes (voir la section [Dépannage](#6-dépannage)).

> [!NOTE]
> Si Ollama ou Stable Diffusion ne sont pas détectés au démarrage, Anna désactivera simplement la discussion par IA ou la génération d'images, mais démarrera tout de même. Vous pourrez utiliser les autres outils disponibles.

---

## 4. Installation

Suivez ces étapes simples pour installer Anna sur votre machine :

### Étape 1 : Cloner le dépôt
Ouvrez un terminal (ou une invite de commande sous Windows) et exécutez la commande suivante pour télécharger les fichiers du projet :
```bash
git clone https://github.com/AnalogShade/ma-propre-ia-locale.git
cd ma-propre-ia-locale
```

### Étape 2 : Lancement automatique et installation des modules Python
Vous n'avez pas besoin d'installer manuellement toutes les dépendances Python via de longues lignes de commande. Anna intègre un vérificateur de dépendances automatique.

* **Sous Windows** : Double-cliquez simplement sur le fichier `lancer_ia.bat`.
* **Sous macOS / Linux (ou via Terminal)** : Exécutez la commande suivante :
  ```bash
  python main.py
  ```

### 🤖 Comment fonctionne l'installation automatique ?
Au premier démarrage, Anna va analyser votre système. S'il manque des bibliothèques Python requises (comme `ollama` ou `Pillow`), une fenêtre intuitive va s'ouvrir :
1. Elle listera les éléments manquants.
2. Il vous suffira de cliquer sur le bouton **📥 Installer dépendances Python**.
3. Anna téléchargera et configurera tout à votre place en arrière-plan. Une fois l'opération terminée, le bouton **🚀 Démarrer Anna** deviendra cliquable !

---

## 5. Premier lancement

Lorsque vous lancez Anna pour la première fois, voici ce à quoi vous devez vous attendre :

1. **Vérification d'environnement** : Une petite fenêtre de diagnostic apparaît pour inspecter votre installation (bibliothèques Python obligatoires, modules audio optionnels, connexion à Ollama et Stable Diffusion).
2. **Détection des services locaux** :
   * **Ollama** : Si Ollama est ouvert en arrière-plan, Anna s'y connecte instantanément.
   * **Modèle recommandé** : Anna vérifie si le modèle d'IA conseillé (`gemma4:latest`) est présent.
   * **Stable Diffusion** : Anna vérifie s'il est en ligne et prêt à recevoir des demandes de génération de visuels.
3. **Messages d'avertissement non bloquants** :
   Si certains services ou dépendances optionnelles (comme le microphone) ne sont pas détectés, des messages d'information avec un symbole ⚠️ s'afficheront. Pas d'inquiétude ! L'application vous laissera cliquer sur **Démarrer Anna** pour lancer l'assistant dans un **mode dégradé** (les boutons d'enregistrement micro ou de génération d'images seront simplement indisponibles).

---

## 6. Dépannage (FAQ)

### ❌ Anna ne démarre pas du tout (erreur de commande Python)
* **Cause** : Python n'est pas installé ou n'a pas été ajouté au PATH de votre système d'exploitation lors de son installation.
* **Solution** : Téléchargez à nouveau Python depuis le site officiel. Lancez l'installateur, choisissez "Modifier" ou réinstallez, et veillez à cocher la case **"Add Python to PATH"**.

### ⚠️ Le service Ollama n'est pas détecté
* **Cause** : Le logiciel Ollama n'est pas actif en arrière-plan sur votre PC.
* **Solution** : Lancez Ollama depuis vos applications installées. Vous devez voir l'icône de la tête d'Ollama apparaître dans votre barre des tâches (en bas à droite sous Windows). Une fois l'icône visible, relancez Anna.

### 💡 Le modèle gemma4:latest est marqué absent
* **Cause** : Ollama tourne correctement, mais vous n'avez pas encore téléchargé le modèle recommandé.
* **Solution** : Ouvrez un terminal (invite de commande) et tapez la commande suivante :
  ```bash
  ollama pull gemma4:latest
  ```
  *(Note : Vous pouvez utiliser d'autres modèles en les téléchargeant via Ollama et en les sélectionnant ensuite dans les réglages d'Anna)*.

### 🎙️ Le micro ne fonctionne pas / La synthèse vocale est désactivée
* **Cause** : Les bibliothèques audio nécessaires n'ont pas pu s'installer (généralement en raison de l'absence d'outils de compilation C++ sous Windows pour les modules lourds comme `sounddevice` ou `piper-tts`).
* **Solution** : Anna désactive l'audio pour éviter tout plantage. Vous pouvez continuer à l'utiliser en mode texte. Pour résoudre ce problème, assurez-vous d'avoir installé les [Build Tools pour Visual Studio](https://visualstudio.microsoft.com/fr/visual-cpp-build-tools/) avec l'option de développement en C++, puis cliquez sur réinstaller les dépendances.

### 🎨 Stable Diffusion est marqué hors ligne
* **Cause** : AUTOMATIC1111 n'est pas lancé, ou l'option API n'a pas été activée dans ses paramètres de lancement.
* **Solution** : Pour qu'Anna puisse communiquer avec Stable Diffusion, vous devez ajouter l'option `--api` lors du lancement de votre WebUI. Modifiez votre fichier `webui-user.bat` (sous Windows) pour y inclure cette option :
  ```batch
  set COMMANDLINE_ARGS=--api
  ```
  Lancez ensuite Stable Diffusion, attendez qu'il soit accessible dans votre navigateur, puis relancez Anna.

---

## 7. Structure du projet

Pour vous aider à naviguer dans le code, voici une description simplifiée des fichiers clés :

* 📄 **[main.py](main.py)** : Le point d'entrée central du programme. C'est lui qui orchestre la vérification préliminaire des dépendances, puis décide de lancer l'interface graphique ou le mode console.
* 📄 **[dependency_checker.py](dependency_checker.py)** : Le gardien de votre environnement. Il s'assure que tout est prêt à tourner et gère le téléchargement automatique des modules Python manquants via une interface simple.
* 📄 **[gui.py](gui.py)** : Gère toute l'interface visuelle (fenêtres, chat, boutons, animations de l'avatar et gestion de vos préférences).
* 📄 **[ai_engine.py](ai_engine.py)** : Le cerveau conversationnel. Il gère l'envoi des messages, des fichiers et des images à Ollama pour obtenir des réponses cohérentes.
* 📄 **[stt_manager.py](stt_manager.py)** : Le module d'écoute. Il s'occupe d'enregistrer votre voix et de la traduire instantanément en texte.
* 📄 **[tts_manager.py](tts_manager.py)** : La voix d'Anna. Il convertit le texte produit par l'IA en une voix fluide et parlée.

---

## 8. Contribution

Vous souhaitez contribuer à l'amélioration d'Anna ? Votre aide est la bienvenue ! 💖

* **Signaler un bug** : Si vous rencontrez un dysfonctionnement, vous pouvez ouvrir une *Issue* sur GitHub. Si vous partagez un extrait de `diagnostic.log` depuis le dossier de données d’Anna, vérifiez qu’il ne contient aucun détail personnel.
* **Proposer une amélioration** : Si vous souhaitez proposer des modifications de code ou ajouter une fonctionnalité, vous pouvez soumettre vos modifications en ouvrant une *Pull Request*.

---

## 9. Licence

Ce projet est distribué sous la **Licence MIT**. 

Cela signifie que vous êtes entièrement libre de copier, modifier, distribuer et utiliser ce logiciel, que ce soit à des fins personnelles ou professionnelles, à la seule condition de conserver la mention de la licence d'origine.

---
*Fait avec ❤️ pour rendre l'IA locale simple et accessible à tous.*
