<div align="center">

<img src="docs/images/banner.png" alt="Actucast : la même vidéo en 16:9, 9:16 et 1:1" width="100%">

# Actucast

**L'actu du jour en vidéo, automatiquement.**<br>
Choisis un thème : Actucast trouve les vraies nouvelles des dernières heures, écrit le script avec ses sources,
fabrique la vidéo (voix, musique, sous-titres, motion design) et prépare le texte de chaque réseau social.

[![Licence MIT](https://img.shields.io/badge/licence-MIT-ffc53d?style=flat-square)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-1b2a42?style=flat-square&logo=python&logoColor=white)
![ffmpeg](https://img.shields.io/badge/ffmpeg-requis-1b2a42?style=flat-square&logo=ffmpeg&logoColor=white)
![Local](https://img.shields.io/badge/tourne-en%20local-47d4a0?style=flat-square)
![Linux](https://img.shields.io/badge/Linux-ok-1b2a42?style=flat-square&logo=linux&logoColor=white)

</div>

<table>
<tr>
<td width="34%" align="center"><img src="docs/images/demo-9x16.gif" alt="Extrait d'une vidéo 9:16 en motion design" width="260"></td>
<td>

### En une phrase

Tu choisis **« Tech & IA »** et tu cliques sur **Tout faire automatiquement**. Quelques minutes plus tard, tu as :

- une vidéo **16:9** pour YouTube, une **9:16** pour Reels, TikTok et Shorts, une **1:1** pour LinkedIn ;
- une voix naturelle, des sous-titres karaoké, une musique originale et des titres animés ;
- les **sources** de chaque information, citées dans la description ;
- un **texte prêt à coller** pour YouTube, Instagram, TikTok, Facebook, LinkedIn et X.

Tu peux aussi partir de **tes images et de tes textes** : un slide par image, et Actucast fait le montage.

</td>
</tr>
</table>

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Aperçu de l'interface](#aperçu-de-linterface)
- [Démarrage rapide](#démarrage-rapide)
- [Comment ça marche](#comment-ça-marche)
- [L'interface web](#linterface-web)
- [En ligne de commande](#en-ligne-de-commande)
- [Actu automatique](#actu-automatique)
- [Publier sur les réseaux](#publier-sur-les-réseaux)
- [Rendu motion design](#rendu-motion-design-hyperframes)
- [Voix](#voix)
- [Donner un projet](#donner-un-projet)
- [Personnalisation](#personnalisation)
- [Automatiser](#automatiser)
- [Structure du projet](#structure-du-projet)
- [Vie privée et données](#vie-privée-et-données)
- [Feuille de route](#feuille-de-route)
- [Contribuer](#contribuer)
- [Licence et crédits](#licence-et-crédits)

---

## Fonctionnalités

| | |
|---|---|
| 📰 **Actu automatique** | Flux RSS de vrais sites, tri des sujets les plus repris, lecture des articles, script écrit **uniquement avec les faits trouvés**, sources citées. Thèmes prêts à l'emploi ou sujet libre (« Formule 1 », « politique Madagascar »…). |
| ✍️ **L'IA de ton choix** | Gemini, Claude, Codex, OpenRouter, OpenAI, Mistral, DeepSeek, Grok, Groq, tout service compatible OpenAI, ou en local avec Ollama et LM Studio. Si une IA ne répond pas, la suivante prend le relais. Sans IA, un script simple est fait à partir des résumés. |
| 🎙 **Voix** | ElevenLabs, MeloTTS, Piper, MG-Voca et MMS-TTS. Une voix, un dialogue à deux voix, ou une voix par slide. Traduction automatique en anglais, espagnol et allemand. |
| 🎬 **Deux rendus** | **Rapide** avec ffmpeg, ou **motion design** avec [HyperFrames](https://github.com/heygen-com/hyperframes) : titres animés mot à mot, chiffres clés, karaoké, transitions. |
| 📐 **Tous les formats** | 16:9, 9:16 et 1:1 en un seul rendu. Il manque un format ? On l'ajoute plus tard, avec la même voix et la même musique, sans tout refaire. |
| 📣 **Kit de publication** | Un texte adapté à chaque réseau (longueur, ton, hashtags, liens), avec compteurs de caractères et boutons Copier. Envoi direct sur YouTube. |
| 🖼 **Images** | Photos des articles avec leur crédit, **recherche d'images libres de droits** par slide (Wikimedia Commons, Openverse), **génération par IA** (Pollinations gratuit, Gemini, OpenAI, Grok), images et vidéos à toi. Slide d'ouverture en **mosaïque** ou en **sommaire** des sujets. |
| 🧰 **Pratique** | Aperçu rapide en 20 s, historique, « Refaire » avec une autre voix, miniatures, sous-titres `.srt`, chapitres YouTube, son normalisé à -14 LUFS. |
| 🔒 **Local** | Tout tourne sur ta machine. Les clés restent dans `.env`. Seules les IA en ligne que tu choisis reçoivent le texte des articles. |

## Aperçu de l'interface

<table>
<tr>
<td width="50%"><img src="docs/images/actu.png" alt="Onglet Actu auto : choix du thème et lancement"><br><sub><b>Actu auto</b> : un thème ou ton sujet, puis un clic.</sub></td>
<td width="50%"><img src="docs/images/creer.png" alt="Onglet Créer : éditeur de slides et réglages de la vidéo"><br><sub><b>Créer</b> : relis le script, change une image, choisis la voix et les formats.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/kit.png" alt="Kit de publication : texte Instagram avec hashtags et vidéo 9:16"><br><sub><b>Publier</b> : un texte par réseau, prêt à copier, et la bonne vidéo à télécharger.</sub></td>
<td width="50%"><img src="docs/images/reglages.png" alt="Réglages : liste des IA rédactrices dans l'ordre d'essai"><br><sub><b>Réglages</b> : les IA rédactrices, dans l'ordre où elles sont essayées.</sub></td>
</tr>
</table>

<p align="center"><img src="docs/images/formats.png" alt="Une image de la même vidéo en 16:9, 9:16 et 1:1" width="100%"><br>
<sub>La même vidéo, rendue en 16:9, 9:16 et 1:1 (images de démonstration du dossier <code>images/</code>).</sub></p>

## Démarrage rapide

**Il te faut** : Linux (testé sur Linux Mint 22, base Ubuntu 24.04), Python 3.10 ou plus récent, ffmpeg.
En option : Node.js 22.19+ pour le rendu motion design, et une IA rédactrice pour l'actu automatique (voir plus bas).

```bash
git clone https://github.com/Brayan-Clark/actucast.git
cd actucast
sudo apt install ffmpeg      # si ce n'est pas déjà fait
./setup.sh                   # installe tout, une seule fois (./setup.sh --no-melo : version légère, ~2 Go de moins)
./web.sh                     # ouvre l'interface dans le navigateur
```

Pour une première vidéo, choisis une voix dans **Réglages → Voix**, puis passe à l’onglet **Créer**, bouton **Ouvrir script.json** (un projet de démo est fourni), puis **Générer la vidéo**.

`./setup.sh` crée tout **dans le dossier du projet** : `.venv/` (Python), `.venv-melo/` (MeloTTS), `voices/` (voix Piper),
`.hyperframes/` (motion design). Rien n'est installé ailleurs, à part ffmpeg.

Le dossier des voix se change dans *Réglages → Voix* (ou `local.json` : `{"voices_dir": "~/.local/share/voix-piper"}`) : un dossier commun à plusieurs programmes évite de garder une copie de chaque voix par projet.

## Comment ça marche

```mermaid
flowchart LR
    A[Thème ou sujet libre] --> B[Flux RSS<br>Google et Bing Actualités]
    B --> C[Tri des sujets<br>mots-clés, récence,<br>nombre de sites]
    C --> D[Lecture des articles<br>texte et photo]
    W[Recherche web<br>optionnelle] --> E
    D --> E[Script écrit par l'IA<br>faits uniquement,<br>sources citées]
    E --> F[Voix et timings<br>mot par mot]
    F --> G{Rendu}
    G -->|Rapide| H[ffmpeg]
    G -->|Motion design| I[HyperFrames<br>HTML + GSAP]
    H --> J[16:9, 9:16, 1:1<br>miniature, .srt,<br>description]
    I --> J
    J --> K[Kit de publication<br>un texte par réseau]
```

La recherche des articles **n'utilise aucune IA** : ce sont les flux RSS des sites, gratuits et toujours disponibles.
L'IA n'intervient que pour écrire : le script, les textes des réseaux et les traductions.

## L'interface web

`./web.sh` ouvre l'interface sur `http://127.0.0.1:7860`, accessible depuis ta machine uniquement.

- **Actu auto** : choisis un thème ou écris ton sujet en 2 ou 3 mots. *Chercher et écrire le script* te laisse relire
  dans Créer ; *Tout faire automatiquement* va jusqu'à la vidéo (et la publication YouTube si tu veux).
- **Créer** : glisse tes images ou vidéos, écris le texte sous chacune, réordonne en glissant les cartes. Choisis le mode
  (avec voix, ou à lire), le rendu, la voix, les formats et le thème. *Aperçu rapide* : 360p en 20 secondes environ.
  Le brouillon est gardé même si tu fermes la page.
- **Montage** ouvre le lecteur, la timeline et les réglages du slide sélectionné.
- **Outils** regroupe les accès aux traductions, voix, médias, identité visuelle, automatisation et budget.
  Dans **Budget et crédits**, saisis ton tarif pour estimer le coût ou consulte le solde ElevenLabs si une clé est configurée.
- **Mes vidéos** : revoir, télécharger, **Publier** (kit des réseaux), **Modifier** (recharge le projet), **Refaire**
  (autre voix, autre thème, même musique), **+ 9:16** pour ajouter un format manquant.
- **Réglages** : logo en filigrane, tes musiques, clé ElevenLabs, IA rédactrices, connexion YouTube, écoute des voix.

### Projets et sauvegardes

**Accueil · Projets** affiche les projets, les tâches de la session, les programmes quotidiens et l’espace libre.
Dans **Créer**, donne un titre au projet et, si tu le souhaites, un nom de chaîne ou de dossier pour le retrouver.
Le navigateur garde une copie de travail. Après environ deux secondes sans saisie, le serveur sauvegarde une version dans
`.studio/`. Attends **Sur disque** avant de fermer la page ou clique sur **Enregistrer**. Si deux onglets modifient le même projet,
le second doit enregistrer une copie pour conserver ses changements.

- **Versions** conserve les 30 dernières sauvegardes distinctes. Restaurer une version reprend son contenu dans le projet.
- **Utiliser les réglages** reprend les choix de rendu, de voix et de marque d’un autre projet.
- **Exporter ZIP** contient la dernière version, ses traductions, médias, prises personnelles, logo propre au projet et musique explicitement choisie.
  Les modèles vocaux, comptes, clés, autres versions et ressources globales choisies automatiquement restent sur la machine.
  **Importer une archive** ouvre un nouveau projet. Limites d’import de 1 Go par envoi et 500 slides par projet.
- L’estimation du coût vocal applique le tarif saisi aux caractères à synthétiser en langue source. Elle ne consulte aucun compte fournisseur.

### Enregistrer une narration

1. Dans **Créer**, écris le texte d’un slide et clique sur **Ma voix**.
2. Clique sur **Enregistrer**, autorise le micro, lis le texte puis clique sur **Arrêter**. Tu peux aussi importer un WAV, MP3, M4A, OGG, FLAC ou WebM.
3. Réécoute, recommence si nécessaire, puis clique sur **Utiliser cette prise**. Le mode avec voix s’active.
4. Vérifie avec **Aperçu du slide**. Le slide s’allonge si nécessaire. **Ma voix → Retirer du slide** réactive la synthèse.

Une prise dure de 0,25 seconde à 5 minutes, dans la limite de 50 Mo par envoi. La fermeture du dialogue coupe le micro.
Seule la validation envoie la prise au serveur local, qui la convertit en WAV mono. Aucun clonage vocal.
Les autres slides peuvent garder leur voix de synthèse. Les traductions utilisent la voix de la langue cible.
Le minutage des mots est estimé à partir du texte, sans transcription. Si tu modifies le texte, refais la prise si nécessaire.

### Montage et son

Ouvre **Montage** dans la barre du haut ou **Créer → Montage · Timeline**. Ajoute un slide ou importe des médias.
Clique sur la règle pour te déplacer. Glisse un clip pour changer son ordre et tire son bord droit pour ajuster la durée.
Sélectionne le clip pour modifier son texte, son animation, sa transition ou sa voix. **Ma voix** permet de lire toi-même le passage.
Les bandes de narration et de musique suivent les slides. Le montage reste organisé par scènes.

**Lire** joue la prise personnelle ou une voix locale compatible, avec la musique si elle est activée.
Une image seule ne produit aucune narration. Coche **Avec voix** et saisis un texte ou utilise **Ma voix**.
Les cases **Avec voix** et **Musique** modifient aussi l’export. **M** coupe uniquement le son du lecteur.
La lecture rapide utilise une boucle de démonstration pour la musique automatique sans fichier, et la voix locale peut différer de la voix finale.
Aucun crédit de synthèse en ligne n’est utilisé par **Lire**.

**Espace** lance ou suspend la lecture hors des champs de saisie. **Ctrl + molette** zoome sur la timeline autour du pointeur.
Double-clique sur l’image pour passer en plein écran.

**Aperçu avec son** calcule une vidéo en 360p avec les réglages audio du projet.
La timeline reprend alors les durées du rendu. Une modification ramène à la maquette. Une narration longue peut allonger le slide.

![Éditeur de montage avec lecteur, réglages du slide et timeline](docs/images/montage.png)

**Écouter** compare les voix
sur ce texte. **Aperçu du slide** produit le premier format en langue source, sans générique ni génération d’image.
Dans **Plus de réglages**, ajuste le débit et la hauteur des voix synthétiques, la pause après la narration, le lexique de prononciation
(`IA=intelligence artificielle`), la musique, le logo et les textes de fin. La musique baisse pendant la parole.

Sélectionne **+ Média suivant** pour enchaîner jusqu’à six médias de la bibliothèque à parts égales sur un slide.
**Transition sortante et infographie** permet de régler la transition sortante et de dessiner jusqu’à cinq barres
(une par ligne, par exemple `Nord=24` et `Sud=16`) ou un repère sur ta propre carte (`@50,45 Antananarivo` en pourcentage du cadre).
Le bandeau défilant, les infographies, les transitions individuelles et les médias multiples utilisent le rendu FFmpeg.
Les clips inchangés et les synthèses locales sont réutilisés quand les paramètres coïncident. Le montage final est réassemblé.

### Effets et typographie

Dans **Montage**, sélectionne le clip qui précède le changement de scène. Choisis une **Transition sortante**, puis clique sur **Voir la transition**.
Il faut un slide suivant ou une fin activée. Le menu **Créer → Plus de réglages → Transitions** règle le projet entier.
La coupe sèche suspend les transitions individuelles. Choisir un effet individuel réactive les transitions du projet.
La lecture rapide simule les effets et le minutage des mots. Utilise **Aperçu avec son** pour contrôler la vidéo calculée.

Saisis une valeur dans **Mise en avant**, puis clique sur **Style**. Le texte est propre au slide et le style s’applique au projet entier.
Le verre lumineux conserve un fond translucide et un contour coloré. Les autres choix sont la pilule, le rectangle et le texte seul.
L’opacité règle uniquement le fond. Tu peux modifier la couleur du texte, du fond et du contour, la position horizontale et l’animation.

Dans **Créer → Plus de réglages → Polices, tailles et couleurs** ou **Montage → Polices et couleurs**, règle séparément
les titres, les sous-titres, le texte centré et les mises en avant. Les tailles vont de 60 à 160 % de la taille du thème.
Le rendu peut réduire un texte long pour le faire tenir. Les familles disponibles dépendent des polices installées sur le serveur.
Les projets transférés sur une autre machine nécessitent les mêmes polices. Les fichiers de police restent sur la machine d’origine.

**Karaoké** active les sous-titres en mode voix. Le mot actif garde leur police et leur taille avec une couleur distincte.
Pour une prise personnelle, la synchronisation est estimée. Les pistes de sous-titres sélectionnables utilisent le style du lecteur.
Pour incruster les styles dans plusieurs langues, génère des vidéos séparées.

[Voir le panneau de personnalisation](docs/images/typographie.png) · [Exemple de mise en avant rendu avec FFmpeg](docs/images/mise-en-avant.png)

### Actualités et programmation

**Voir et comparer les articles** classe les sujets des flux par importance. Compare leurs extraits et coche autant de sujets que tu veux dans la liste des 20 premiers résultats.
**Tout sélectionner** retient toute la liste. **Tout décocher** rétablit le choix automatique.
Sans sélection manuelle, le nombre de sujets peut aller de 1 à 20, y compris pour les programmes quotidiens.
La sélection expire au bout de 30 minutes. Les articles déjà traités sont repérés par URL dans les 100 derniers rendus qui ont mémorisé leurs sources.
Les écarts de chiffres entre extraits sont signalés. **Analyser les écarts avec l’IA** compare les extraits sur demande et peut consommer des crédits.
Vérifie les faits auprès des sources. Le style et la durée cible guident la rédaction IA. **Réécrire** permet de relire la proposition avant remplacement.

**Programmer une vidéo quotidienne** mémorise les réglages et relance la recherche chaque jour à l’heure locale du serveur.
Le serveur web doit tourner. Une occurrence manquée peut être reprise le même jour. Les services configurés peuvent consommer des crédits.
Les programmes laissent la publication à l’utilisateur. Aucune programmation n’est créée à l’installation.
**Accueil · Projets** permet de suspendre, reprendre, retirer ou relancer après une erreur. Les notifications sont facultatives
et nécessitent que la page reste ouverte.

### Créer une vidéo multilingue

Dans **Créer**, indique la langue du script, choisis la langue principale, puis utilise **+ Ajouter une langue**.
Pour chaque langue cible, clique sur **Éditer**. Le texte original apparaît à côté de la traduction ou au-dessus sur mobile.
Choisis un moteur puis **Tout traduire**, **Traduire la section** (présentation, slide ou fin) ou **Traduire** à côté du texte source.
Pour un texte sur plusieurs lignes, chaque ligne a sa commande. Les autres champs restent intacts.
Une version enregistrée conserve aussi les passages non traduits.

Tu peux saisir la traduction toi-même, utiliser le traducteur gratuit du navigateur si la paire de langues est
disponible (un téléchargement peut être nécessaire), ou demander une traduction aux rédacteurs configurés.
Si Ollama tourne sur la machine, ses modèles locaux apparaissent aussi dans le sélecteur. Ce choix ne bascule pas vers un fournisseur payant.
Dans **Outils → Traductions**, entre le nom du modèle Ollama et clique sur **Télécharger** pour l’installer. Prévois de la place sur le disque.
Le résultat dépend du modèle. En particulier, fais relire les traductions malgaches.
**Détecter** suggère une langue à confirmer. **Préparer les langues manquantes** traite les versions absentes après confirmation, deux à la fois ou une à la fois si le premier moteur est local.
**Champs modifiés** cible les champs dont la source a changé depuis la sauvegarde. Le lexique applique des remplacements au texte traduit.
**Enregistrer cette version** conserve le texte dans le projet. Le rendu réutilise ce texte
sans redemander de traduction. Si tu modifies le script source, relis et enregistre de nouveau chaque version.

Dans **Mes vidéos → Traduire**, choisis les langues et les formats à partir du projet sauvegardé. Pour obtenir uniquement
une version anglaise, choisis l’anglais comme langue principale et laisse les langues supplémentaires vides.

| Sortie | Résultat par format |
| --- | --- |
| Une vidéo par langue | Un MP4 par langue, avec son rythme, son texte à l’écran et sa miniature. |
| Un MP4 · voix et sous-titres | Un MP4 avec une voix et des sous-titres sélectionnables par langue. Chaque scène attend la fin de la narration la plus longue. |
| Un MP4 · sous-titres multilingues | Seule la voix principale est synthétisée. En mode lecture, la vidéo reste sans narration. |

Le lecteur permet de sélectionner la voix et les sous-titres séparément. Clique sur une vidéo pour retrouver les versions
du même groupe. Les fichiers SRT sont disponibles par langue. Les exports multipistes utilisent FFmpeg et placent les titres
et le texte dans les sous-titres. Les inscriptions déjà présentes dans les images restent inchangées. Pour conserver le
karaoké et les animations HyperFrames, choisis des vidéos séparées.

L’aperçu rapide couvre la langue principale. **Actu auto** conserve la langue de son script. Pour traduire une actualité,
ouvre son script dans **Créer** ou sa vidéo dans **Mes vidéos**. La publication YouTube intégrée joint uniquement le SRT
principal au format 16:9. Vérifie la prise en charge des pistes supplémentaires sur chaque plateforme avant diffusion.

Les versions sans traduction enregistrée utilisent les rédacteurs configurés. La synthèse demande une voix compatible pour chaque langue parlée.
Ces services peuvent consommer des crédits. Les vidéos terminées restent dans l’historique si une autre version échoue.
Pour relancer les tests locaux avec FFmpeg et sans requête IA, utilise `.venv/bin/python -m unittest discover -s tests -v`.

## En ligne de commande

```bash
./run.sh                                  # script.json -> vidéo
./run.sh mon_dossier/                     # un dossier d'images + texte.txt
./run.sh mon_dossier/ --mode read         # sans voix : texte à lire + musique
./run.sh --format all                     # 16:9 + 9:16 + 1:1 d'un coup
./run.sh --theme neon --res 1080          # thème + qualité HD
./run.sh --renderer hyperframes           # rendu motion design
./run.sh --preview                        # aperçu rapide (360p, pas d'historique)
./run.sh --voice-mode alternate           # dialogue : deux voix en alternance
./run.sh --lang en                        # traduit le projet et le lit avec une voix anglaise
./run.sh --news tech_ia                   # actu du jour -> script -> vidéo
./run.sh --subject "Formule 1" --script-only   # sujet libre, s'arrête au script pour le relire
./run.sh --history                        # liste des vidéos
./run.sh --redo 1 --voice Tom             # refaire la dernière avec une autre voix
./run.sh --publish-only 1                 # publie la dernière vidéo sur YouTube (non répertoriée)
./run.sh --watch                          # génère tout ce qui arrive dans inbox/
./run.sh --help                           # toutes les options
```

Chaque vidéo a son dossier `output/<date>_<nom>/` :

| Fichier | Contenu |
|---|---|
| `video_16x9.mp4`, `video_9x16.mp4`, `video_1x1.mp4` | les vidéos, son normalisé à -14 LUFS (le standard des plateformes) |
| `miniature_16x9.png` (et autres formats) | miniature YouTube, couverture |
| `sous-titres.srt` | sous-titres à importer sur YouTube |
| `description.txt` | titre, date, **chapitres** horodatés, sources, crédits, hashtags |
| `social.json` | les textes du kit de publication |
| `sources/` | copie du projet, pour « Refaire » et « Modifier » |

## Actu automatique

Coche **Recherche et script sans IA** pour utiliser directement les flux RSS sans appeler de rédacteur.
Ce mode sert aussi de secours en cas de quota épuisé. Il ajoute une introduction et une conclusion en français
autour des sujets disponibles. Les extraits conservent la langue des articles. Si le nombre de sujets est
insuffisant, élargis la période. Si tu avais choisi une autre langue, ouvre la traduction dans **Créer** avant
le rendu. Les réglages des images et des voix restent indépendants.

- **Thèmes fournis** : `tech_ia` (11 sites FR et EN), `science`, `jeux_video`. Pour créer le tien, copie un fichier de
  `topics/` et change le nom, la description, les mots-clés et les flux RSS.
- **Sujet libre** (`--subject "..."` ou le champ de l'interface) : recherche sur Google Actualités et Bing Actualités.
  Les mots inutiles sont retirés (« les dernières nouvelles de… ») ; si rien n'est trouvé, l'IA reformule le sujet.
- **Images** : photos des articles avec leur crédit à l'écran (`--images source`), images IA (`--images ai`) ou fond du
  thème (`--images none`). Si l'article cité n'a pas de photo, Actucast en cherche une sur un autre site qui couvre la même nouvelle.
- **Le projet** est rangé dans `news/<date>_<thème>/` (script.json + images) : tu peux le relire, le modifier, le refaire.

**Qui écrit le script** : les « IA rédactrices » (*Réglages*, ou `config.json` → `writers`), essayées dans l'ordre.

| Fournisseur | Comment | Recherche web |
|---|---|---|
| Gemini | CLI `gemini-api` (offre gratuite possible) | ✅ selon quota |
| Claude | Claude Code (ton abonnement) | ✅ |
| Codex | CLI `codex` (ton compte ChatGPT) | ✅ |
| OpenRouter | clé `OPENROUTER_API_KEY` : des centaines de modèles | ✅ payant à l'usage |
| OpenAI, Mistral, DeepSeek, Grok (xAI), Groq | clé API dans `.env` | — |
| Ton propre fournisseur | tout service compatible OpenAI : nom, adresse, modèle, clé | — |
| Ollama, LM Studio | local, gratuit, sans internet (lent sans carte graphique) | — |

Tout autre service compatible avec l'API OpenAI (Together, Fireworks, un serveur vLLM chez toi…) s'ajoute dans
*Réglages → IA rédactrices → Ajouter un fournisseur compatible OpenAI*. Les clés se modifient et s'effacent au même endroit.

> ⚠️ Les photos des articles appartiennent à leurs auteurs. Pour une chaîne monétisée, préfère les images libres de droits
> (bouton « Chercher une image »), les images générées ou les tiennes.

### Images d'un slide

Chaque slide a deux boutons :

- **Chercher une image** : images libres de droits de [Wikimedia Commons](https://commons.wikimedia.org) et
  [Openverse](https://openverse.org) (licences qui permettent l'usage commercial), plus les images des articles cités.
  Aucune clé. L'auteur et la licence sont ajoutés au crédit. « Mots-clés par l'IA » demande à l'IA rédactrice active
  de choisir les mots-clés.
- **Générer** : une image faite par IA à partir de la description du slide, avec un aperçu avant de la garder.

| Fournisseur d'images | Accès | Coût |
|---|---|---|
| [Pollinations](https://pollinations.ai) | sans inscription | gratuit : 1 image / 45 s, petit filigrane (une clé gratuite `POLLINATIONS_API_KEY` l'enlève) |
| Gemini | CLI `gemini-api` | payant : l'offre gratuite de Google ne donne aucune image |
| OpenAI (gpt-image) | `OPENAI_API_KEY` | payant |
| Grok Imagine (xAI) | `XAI_API_KEY` | payant |

L'ordre se règle dans *Réglages → Images*. L'option « Générer les images manquantes » le fait pour tous les slides sans image.

> Pourquoi pas duck.ai ? DuckDuckGo n'a pas d'API publique, et ses conditions d'utilisation interdisent l'accès automatisé.

### Slide d'ouverture

Le premier slide de l'actu (« Au programme ») devient une **couverture**, dessinée pour chaque format.
Le style se choisit dans *Plus de réglages* (ou `--cover`) : mosaïque des sujets (défaut), sommaire numéroté,
image du 1er sujet, image générée par IA, ou fond du thème.

## Publier sur les réseaux

Dans **Mes vidéos**, le bouton **Publier** ouvre le kit de publication. L'IA écrit, à partir du script, un texte pour
chaque réseau. Tu peux tout modifier, c'est enregistré.

| Réseau | Vidéo conseillée | Ce qui change |
|---|---|---|
| YouTube | 16:9 | titre avec le mot-clé au début, description avec chapitres et sources |
| YouTube Shorts | 9:16 (3 min max) | titre court et intrigant |
| Instagram Reels | 9:16 | 1re ligne qui donne envie, 5 hashtags max, « sources en bio » (liens non cliquables) |
| TikTok | 9:16 | légende très courte, ton oral |
| Facebook | 16:9 | ton conversationnel, sources en premier commentaire |
| LinkedIn | 1:1 | ton pro, paragraphes d'une phrase, liens en commentaire |
| X | 16:9 | 280 caractères, hashtags compris |

Instagram, TikTok, Facebook et LinkedIn n'autorisent la publication automatique qu'aux applications validées par leurs
équipes : pour eux, tu copies le texte, tu télécharges la vidéo et tu postes. **YouTube** se publie directement :

1. console.cloud.google.com : crée un projet et active **YouTube Data API v3** ;
2. Écran de consentement OAuth : Externe, ajoute ton adresse dans « Utilisateurs test » ;
3. Identifiants : ID client OAuth, **Application de bureau**, télécharge le JSON ;
4. Réglages : *Fichier d'identifiants* puis *Se connecter* (ou `.secrets/youtube_client.json` + `./run.sh --youtube-login`).

Les vidéos partent en **non répertorié** par défaut (`config.json` → `publish.privacy`), avec la case « contenu
synthétique » cochée (voix IA). Le 9:16 part en Short s'il dure 3 minutes ou moins.

## Rendu motion design (HyperFrames)

*Rendu → Motion design* dans l'interface, ou `--renderer hyperframes`. Chaque format devient une page HTML animée
(GSAP) que [HyperFrames](https://github.com/heygen-com/hyperframes) transforme en MP4 : titres qui montent mot à mot,
bandeaux, **chiffres clés** animés (champ `highlight`), karaoké, transitions (glissé, zoom, rideau, cercle…),
barre de progression, et en 9:16 une **accroche** dès la première seconde (champ `hook`).

- Installé par `./setup.sh` dans `.hyperframes/` (Node.js 22.19+). Chrome est téléchargé au premier rendu.
- Télémétrie de HyperFrames désactivée.
- Compte environ 1 minute de calcul par minute de vidéo et par format. En cas de problème, repli automatique sur ffmpeg.

## Voix

| Moteur | Où | Prix | Points forts |
|---|---|---|---|
| **ElevenLabs v3** | en ligne | payant (offre gratuite limitée, non commerciale) | rires, émotions, très naturel |
| **MeloTTS** | local | gratuit | naturel |
| **Piper** | local | gratuit | catalogue officiel et modèles communautaires |
| **MG-Voca** | local | gratuit | deux voix malgaches expérimentales |
| **MMS-TTS ONNX** | local | non commercial | choix manuel uniquement |

- Ordre d'essai dans `config.json` → `engines`, avec repli automatique (pas de clé, plus de crédits, pas d'internet…).
- `voice_mode` : `per_video` (une voix), `alternate` (dialogue homme et femme, un slide sur deux), `per_slide`.
  Si le premier moteur n'a qu'une voix dans la langue (MeloTTS), le dialogue prend sa deuxième voix dans un autre moteur.
  Le genre de chaque voix est dans `voices.json` (`"gender": "f"` ou `"h"`).
  Un slide peut imposer sa voix : `"voice": "Tom"`.
- **ElevenLabs** : mets ta clé dans *Réglages*, puis `./run.sh --list-elevenlabs-voices` et copie les `voice_id` dans
  `voices.json`. Balises d'émotion : `[laughs]` `[sighs]` `[excited]` `[whispers]`… (retirées des sous-titres).
  L'audio est mis en cache : refaire une vidéo ne recoûte rien.

### Télécharger ou retirer des voix

**Réglages → Voix** interroge le catalogue Piper et plusieurs recherches publiques sur Hugging Face à l’ouverture,
au plus une fois par jour en cas de succès. **Actualiser** relance la détection. Hors connexion, les références
en cache et les modèles installés restent disponibles. Les requêtes de découverte contiennent les noms des familles
de modèles, jamais les scripts. La recherche couvre une sélection des dépôts récents et populaires.
Utilise **Ajouter un dépôt Hugging Face** avec un identifiant public comme `Xenova/mms-tts-spa` pour en vérifier un autre.

- Le catalogue reconnaît les paires Piper `langue_PAYS-nom.onnx` et `.onnx.json`, les modèles MG-Voca avec le même
  traitement du texte, et les variantes MMS-TTS ONNX avec vocabulaire compatible. Une nouvelle architecture nécessite
  un moteur dédié. Les références communautaires sont des candidates, validées lors du téléchargement.
- **Télécharger** récupère uniquement les fichiers de données choisis, contrôle leur taille et leurs empreintes,
  puis les installe. Un modèle à plusieurs voix se gère en bloc. Les voix communautaires se choisissent manuellement.
  Vérifie la fiche du dépôt avant diffusion. Le statut technique ne garantit ni la qualité ni les droits commerciaux.
- Le dossier Piper peut être partagé. **Désactiver** conserve les fichiers et modifie uniquement Actucast.
  **Supprimer** retire les fichiers du modèle choisi, y compris pour les autres applications qui les partagent.
  Les téléchargements communautaires et MG-Voca sont isolés dans `.models/` du projet.
- Les voix Piper sont facultatives à l’installation. `./setup.sh --with-piper` réinstalle la sélection historique FR/EN.
  Choisis la voix dans **Créer** ou **Mes vidéos → Traduire** après téléchargement.

[MG-Voca](https://huggingface.co/darioooooo0o/malagasy-tts-mgvoca) s’appuie sur tiny-voca (Apache 2.0).
Les enregistrements Afrivoice Malagasy de Digital Umuganda (CC BY 4.0) ont été rééchantillonnés, filtrés, alignés
et transcrits. Les volontaires n’ont pas signé d’autorisation spécifique pour une voix de produit.
Voir [les crédits](videoauto/vendor/mgvoca/NOTICE.md) et [la licence](videoauto/vendor/mgvoca/LICENSE).

## Donner un projet

**1. Un dossier** : des images ou vidéos, et un `texte.txt` (un paragraphe par slide) :
```
# Titre de la vidéo            ← optionnel
## Titre du slide 1            ← optionnel (bandeau animé)
Texte du slide 1...

Texte du slide 2...
```

**2. Un `script.json` simple** :
```json
[{"text": "Bonjour...", "image": "images/slide1.png"}]
```

**3. Un `script.json` complet** :
```json
{
  "title": "Résumé Tech & IA",
  "hook": "L'IA qui travaille 24 h sans pause ?",
  "hashtags": ["#tech", "#IA"],
  "options": {"mode": "voice", "formats": ["16:9", "9:16"], "theme": "tech"},
  "slides": [
    {"title": "Sujet 1", "text": "[excited] Gros sujet aujourd'hui !", "image": "images/slide1.png", "highlight": "67,3 %"},
    {"text": "Un slide vidéo", "image": "clips/demo.mp4"},
    {"text": "Un slide sans image", "duration": 5},
    {"text": "Image générée par IA", "image_prompt": "robot futuriste, style néon"}
  ]
}
```
Champs d'un slide : `text`, `title`, `image` (image ou vidéo : mp4, mov, webm, gif), `duration`, `image_prompt`,
`highlight`, `voice`, `image_credit`. Champs du projet : `title`, `hook`, `youtube_title`, `hashtags`, `sources`, `lang`, `options`.

## Personnalisation

- **Thèmes** : `themes/*.json` (tech, minimal, neon). Copie-en un pour créer le tien : police, couleurs.
- **Logo** : `assets/logo.png` (ou via l'interface), en filigrane en haut à droite.
- **Musiques** : `music/` (libres de droits !), l'une est tirée au hasard. Dossier vide : une musique est composée pour chaque vidéo.
- **Réglages par défaut** : `config.json` (mode, formats, karaoké, transitions, volume, vitesse de lecture…).

## Automatiser

- **Tous les jours** : `./daily.sh` = `./run.sh --news tech_ia --format 16:9,9:16`. Pour 8 h chaque matin, `crontab -e` puis :
  `0 8 * * * /chemin/vers/actucast/daily.sh >> /chemin/vers/actucast/output/daily.log 2>&1`
- **Dossier surveillé** : `./run.sh --watch` génère tout ce que tu déposes dans `inbox/` (dossier, `.json` ou `.txt`),
  puis range le projet dans `inbox/done/` ou `inbox/failed/`.

> **GitHub Pages ?** Non : Pages n'héberge que des pages statiques, sans serveur ni ffmpeg. **GitHub Actions** pourrait en
> revanche lancer `daily.sh` chaque jour sur les serveurs de GitHub, avec les clés dans les secrets du dépôt.

## Structure du projet

```
actucast/
├── web.sh, run.sh, daily.sh, setup.sh   lanceurs
├── main.py                              ligne de commande
├── config.json                          réglages par défaut
├── voices.json                          catalogue des voix
├── videoauto/                           le moteur
│   ├── news.py        recherche des articles, script d'actu
│   ├── llm.py         IA rédactrices (CLI, API, local)
│   ├── render.py      pipeline vidéo (voix, audio, formats)
│   ├── hyper.py       rendu motion design (HyperFrames)
│   ├── social.py      kit de publication par réseau
│   ├── publish.py     envoi YouTube (OAuth)
│   ├── voices.py, tts.py, captions.py, music.py, cards.py…
├── web/               serveur Flask + interface (HTML, CSS, JS sans framework)
├── topics/            thèmes d'actu (flux RSS, mots-clés)
├── themes/            thèmes visuels
├── images/            images de démonstration
└── output/            tes vidéos (non versionné)
```

## Vie privée et données

- L’interface écoute sur `127.0.0.1`. Les projets, programmes, médias et narrations sont stockés dans `.studio/`, exclu de Git.
  Retirer un média ou une prise d’un slide laisse les fichiers disponibles pour la restauration des anciennes versions.
  Les archives ZIP et les dossiers de rendu peuvent contenir les prises personnelles. Vérifie leur contenu avant partage.
- Les clés API sont dans `.env`, les jetons YouTube dans `.secrets/` (lisibles par toi seul). Ni l'un ni l'autre n'est versionné.
- Ce qui sort de ta machine : les requêtes vers les flux RSS et les sites d'articles, le texte envoyé à l'IA rédactrice que
  tu as choisie, le texte envoyé à ElevenLabs si tu l'utilises, les mots-clés des recherches d'images (Wikimedia,
  Openverse), la description des images générées (au fournisseur choisi), et les vidéos que tu publies sur YouTube.
- Avec Ollama ou LM Studio et les voix Piper ou MeloTTS, rien ne part vers une IA en ligne.

## Feuille de route

- [ ] Publication directe sur LinkedIn et Facebook (API officielles)
- [ ] Vidéo quotidienne lancée par GitHub Actions
- [ ] Galerie des vidéos sur GitHub Pages
- [ ] Plus de thèmes d'actu (sport, économie…) et de thèmes visuels
- [ ] Support de macOS et Windows (WSL)

Une idée ? Ouvre une [issue](https://github.com/Brayan-Clark/actucast/issues).

## Contribuer

Les contributions sont les bienvenues : nouveaux thèmes d'actu (`topics/*.json`), thèmes visuels, voix, corrections.

1. Fork, puis une branche : `git checkout -b mon-idee`
2. Vérifie le code : `.venv/bin/python -m pyflakes videoauto web main.py`
3. Teste une vidéo : `./run.sh --preview`
4. Ouvre une pull request en expliquant ce que ça change

## Licence et crédits

Actucast est sous **licence [MIT](LICENSE)** : tu peux l'utiliser, le modifier et le partager, y compris pour un usage
commercial, en gardant la mention de copyright.

Il s'appuie sur ces projets libres, qui gardent leurs propres licences :

| Projet | Rôle | Licence |
|---|---|---|
| [FFmpeg](https://ffmpeg.org) | montage et encodage vidéo | LGPL / GPL (outil système) |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | rendu motion design | Apache 2.0 |
| [GSAP](https://gsap.com) | animations du motion design | licence GSAP standard (gratuite) |
| [Piper](https://github.com/rhasspy/piper) | voix locales | MIT (chaque voix a sa licence) |
| [MeloTTS](https://github.com/myshell-ai/MeloTTS) | voix locales | MIT |
| [Flask](https://flask.palletsprojects.com) | serveur de l'interface | BSD-3 |
| [Pillow](https://python-pillow.org), [NumPy](https://numpy.org) | images et audio | HPND, BSD-3 |
| [Archivo](https://github.com/Omnibus-Type/Archivo) | police de l'interface | SIL OFL 1.1 |
| [Openverse](https://openverse.org), [Wikimedia Commons](https://commons.wikimedia.org) | recherche d'images libres | chaque image a sa licence, citée dans le crédit |

Les photos des articles appartiennent à leurs auteurs ; les vidéos que tu publies sont sous ta responsabilité.
Les voix et images générées par IA doivent être signalées comme telles sur les plateformes qui le demandent.
