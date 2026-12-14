# 🎬 Actucast

**L'actu du jour en vidéo, automatiquement.** Choisis un thème : Actucast trouve les vraies nouvelles des dernières
heures, écrit le script avec ses sources, et fabrique la vidéo prête à poster.

- Actu automatique : flux RSS de vrais sites → script écrit par l'IA de ton choix (Gemini, Claude, Codex, OpenRouter,
  Ollama…) uniquement avec les faits trouvés → sources dans la description
- Voix (ElevenLabs, MeloTTS, Piper), dialogue à deux voix, traduction, sous-titres karaoké, musique originale
- Rendu rapide (ffmpeg) ou « motion design » avec [HyperFrames](https://github.com/heygen-com/hyperframes) (Apache 2.0)
- Formats YouTube / TikTok / Instagram, miniature, chapitres, aperçu rapide, publication YouTube
- Ou simplement : tes images + tes textes → vidéo

Tout tourne **en local** dans le dossier du projet (environnements virtuels `.venv/` et `.venv-melo/`).
Seul ffmpeg est un outil système.

---

## 🚀 Démarrage

```bash
sudo apt install ffmpeg     # si pas déjà installé
./setup.sh                  # installe tout (une seule fois) — ./setup.sh --no-melo pour une version légère
./web.sh                    # ouvre l'interface dans le navigateur  ← le plus simple
```

## 🖥 L'interface web (`./web.sh`)

- **Créer** : glisse tes images/vidéos, écris le texte sous chacune, réordonne en glissant les cartes,
  choisis le mode, la voix, les formats, le thème… puis **Générer**. Le brouillon est gardé même si tu fermes la page.
  - *📥 script.json du jour* : charge le `script.json` du projet avec ses images
  - *📋 Coller un texte* : colle un JSON ou du texte simple (un paragraphe = un slide)
- **📰 Actu auto** : choisis un thème (ou écris un sujet libre), puis *Chercher et écrire le script* (tu relis dans Créer)
  ou *Tout faire automatiquement* (script + vidéo, et publication YouTube si tu veux).
- **Créer** → *Rendu* : ⚡ Rapide (ffmpeg) ou ✨ Motion design (HyperFrames). *👀 Aperçu rapide* : 360p en ~20 s.
- **Historique** : revoir, télécharger, **Modifier** (recharge le projet dans l'éditeur), **Refaire** (autre voix/format/thème,
  même musique), **📤 YouTube**, supprimer.
- **Réglages** : logo en filigrane, tes musiques, clé ElevenLabs, connexion YouTube, écouter les voix.

L'interface n'est accessible que depuis ta machine (127.0.0.1).

## ⌨️ En ligne de commande (`./run.sh`)

```bash
./run.sh                                  # script.json -> vidéo
./run.sh mon_dossier/                     # un dossier d'images + texte.txt
./run.sh mon_dossier/ --mode read         # SANS VOIX : texte à lire + musique
./run.sh --format all                     # 16:9 + 9:16 + 1:1 d'un coup
./run.sh --format 9:16 --progress-bar     # spécial TikTok/Reels/Shorts
./run.sh --theme neon --res 1080          # thème + qualité HD
./run.sh --history                        # liste des vidéos
./run.sh --redo 1 --voice Tom             # refaire la dernière avec une autre voix
./run.sh --watch                          # génère automatiquement tout ce qui arrive dans inbox/
./run.sh --news tech_ia                   # actu du jour -> script -> vidéo
./run.sh --subject "Formule 1" --script-only   # sujet libre, s'arrête au script pour le relire
./run.sh --renderer hyperframes           # rendu motion design
./run.sh --preview                        # aperçu rapide (360p, pas d'historique)
./run.sh --voice-mode alternate           # dialogue : deux voix en alternance
./run.sh --lang en                        # traduit le projet et le lit avec une voix anglaise
./run.sh --publish-only 1                 # publie la dernière vidéo sur YouTube (non répertoriée)
./daily.sh                                # la vidéo d'actu quotidienne (pour cron)
./run.sh --help                           # toutes les options
```

Chaque vidéo a son dossier `output/<date>_<nom>/` :

| Fichier | Contenu |
|---|---|
| `video_16x9.mp4`, `video_9x16.mp4`, `video_1x1.mp4` | les vidéos (son normalisé à -14 LUFS, le standard des plateformes) |
| `miniature_16x9.png` (+ autres formats) | miniature YouTube / couverture |
| `sous-titres.srt` | sous-titres à importer sur YouTube |
| `description.txt` | titre, date, **chapitres** horodatés, hashtags |
| `sources/` | copie du projet (pour « Refaire ») |

`output/video_finale.mp4` est toujours une copie de la dernière vidéo.

## 📂 Les 3 façons de donner un projet

**1. Un dossier** (le plus rapide) : des images/vidéos + un `texte.txt` :
```
# Titre de la vidéo            ← optionnel
## Titre du slide 1            ← optionnel (bandeau animé)
Texte du slide 1...

Texte du slide 2...
```
Les images sont prises dans l'ordre des noms (`1.png`, `2.png`, … `10.png`). Paragraphes en trop → slides texte
(fond du thème) ; images en trop → slides sans texte. Sans `texte.txt` → diaporama en musique.

**2. `script.json` simple** (celui de ta tâche de 8h) :
```json
[{"text": "Bonjour...", "image": "images/slide1.png"}]
```

**3. `script.json` complet** :
```json
{
  "title": "Résumé Tech & IA",
  "hashtags": ["#tech", "#IA"],
  "options": {"mode": "voice", "formats": ["16:9", "9:16"], "theme": "tech"},
  "slides": [
    {"title": "Sujet 1", "text": "[excited] Gros sujet aujourd'hui !", "image": "images/slide1.png"},
    {"text": "Un slide vidéo", "image": "clips/demo.mp4"},
    {"text": "Un slide sans image", "duration": 5},
    {"text": "Image générée par IA", "image_prompt": "robot futuriste, style néon"}
  ]
}
```
Champs d'un slide : `text`, `title`, `image` (image **ou vidéo** : mp4, mov, webm, gif), `duration` (secondes),
`image_prompt` (image IA si pas d'image et option `ai_images` activée), `highlight` (chiffre clé animé, ex. `"67,3 %"`),
`voice` (voix imposée), `image_credit` (affiché à l'écran).
Champs du projet en plus : `hook` (accroche 9:16), `youtube_title`, `sources` (`[{"title", "url", "source"}]`), `lang`.

## 📰 Actu automatique

```
thème (topics/*.json)  →  flux RSS de vrais sites (articles < 48 h)  →  tri : mots-clés + récence + « repris par plusieurs sites »
   →  lecture des meilleurs articles (texte + image)  →  [recherche web en plus, si disponible]
   →  script écrit par une IA, UNIQUEMENT avec les faits des articles, sources citées  →  vidéo
```

- **Thèmes fournis** : `tech_ia` (11 sites FR/EN), `science`, `jeux_video`. Pour en créer un : copie un fichier de
  `topics/` et change le nom, la description, les mots-clés et les flux RSS. Sujet libre : `--subject "..."`
  (Google Actualités + Bing Actualités).
- **La recherche des articles n'utilise aucune IA** (flux RSS) : elle marche toujours, gratuitement.
- **Qui écrit le script** : les « IA rédactrices » (*Réglages → IA rédactrices*, ou `config.json` → `writers`),
  essayées dans l'ordre ; si une ne répond pas (saturée, plus de quota, pas de clé…), la suivante prend le relais :

  | Fournisseur | Comment | Recherche web |
  |---|---|---|
  | Gemini | CLI `gemini-api` (offre gratuite possible) | ✅ (selon quota) |
  | Claude | Claude Code (ton abonnement) | ✅ |
  | Codex | CLI `codex` (ton compte ChatGPT) | ✅ |
  | OpenRouter | clé `OPENROUTER_API_KEY` : des centaines de modèles (Claude, GPT, Gemini, Llama, Mistral…) | ✅ (payant à l'usage) |
  | OpenAI, Mistral, DeepSeek, Groq | clé API dans `.env` | — |
  | Ollama, LM Studio | local, gratuit, sans internet (lent sans carte graphique) | — |

  N'importe quel autre service « compatible OpenAI » s'ajoute dans `config.json` → `llm_providers`.
  Sans aucune IA : script simple fait avec les résumés des articles.
- **Recherche web** en plus des flux : faite par la 1re IA de la liste qui sait chercher. Désactivable : `--no-search`.
- **Images** : celles des articles, avec le crédit affiché à l'écran et dans la description (`--images source`),
  ou générées par IA (`--images ai`), ou le fond du thème (`--images none`).
- Le projet est rangé dans `news/<date>_<thème>/` (script.json + images) : tu peux le relire, le modifier, le refaire.
- La description contient le titre YouTube, le résumé, les chapitres, **les sources avec liens** et les crédits photo.

> ⚠️ Les images des articles appartiennent à leurs auteurs. Pour une chaîne monétisée, préfère `--images ai` ou tes images.

## ✨ Rendu motion design (HyperFrames)

`--renderer hyperframes` (ou *Rendu → ✨ Motion design* dans l'interface ; c'est le défaut dans `config.json`).
Chaque format devient une page HTML animée (GSAP) que [HyperFrames](https://github.com/heygen-com/hyperframes)
transforme en MP4 : titres qui montent mot à mot, bandeaux, **chiffres clés** animés (champ `highlight` d'un slide),
karaoké animé, transitions (glissé, zoom, rideau, cercle…), barre de progression, et en 9:16 une **accroche** (champ `hook`)
dès la première seconde. Le son reste celui du pipeline (voix + musique mixées à -14 LUFS).

- Installé par `./setup.sh` dans `.hyperframes/` (Node.js 22.19+). Chrome est téléchargé au premier rendu.
- Télémétrie HyperFrames désactivée.
- Plus lent que ffmpeg (~1 min de calcul par minute de vidéo et par format) ; en cas de problème → repli automatique sur ffmpeg.
- La page générée reste lisible : `output/<vidéo>/.tmp/hf_16x9/index.html` pendant le rendu.

## 📤 Publication YouTube

1. console.cloud.google.com → projet → activer **YouTube Data API v3**
2. Écran de consentement OAuth : Externe, ajoute ton adresse dans « Utilisateurs test »
3. Identifiants → ID client OAuth → **Application de bureau** → télécharger le JSON
4. Réglages → *Fichier d'identifiants* puis *Se connecter* (ou `.secrets/youtube_client.json` + `./run.sh --youtube-login`)

Ensuite : bouton **📤 YouTube** dans l'historique, `--publish` après un rendu, ou `--publish-only <n°>`.
Le 16:9 part en vidéo normale (miniature + sous-titres), le 9:16 en Short s'il fait 3 min max.
**Non répertorié par défaut** (`config.json` → `publish.privacy`), et la case « contenu synthétique » est cochée (voix IA).
Les jetons restent dans `.secrets/` (lisible par toi seul). TikTok et Instagram demandent une app validée par leur équipe :
pour l'instant, télécharge le 9:16 et poste-le à la main.

## ⏰ Tous les jours automatiquement

`./daily.sh` = `./run.sh --news tech_ia --format 16:9,9:16`. Pour 8h chaque matin : `crontab -e` puis
`0 8 * * * /chemin/vers/video-auto/daily.sh >> /chemin/vers/video-auto/output/daily.log 2>&1`
(ajoute `--publish` à la fin de la ligne pour publier aussi).

> **Et GitHub Pages ?** Non : Pages n'héberge que des pages statiques, sans serveur ni ffmpeg/voix. En revanche
> **GitHub Actions** pourrait faire tourner `daily.sh` chaque jour sur les serveurs de GitHub (gratuit dans une limite
> mensuelle) et publier sur YouTube, et Pages pourrait afficher une galerie des vidéos. À prévoir dans un dépôt **privé**,
> avec les clés dans les « secrets » du dépôt.

## 🎙 Voix

| Moteur | Où | Prix | Points forts |
|---|---|---|---|
| **ElevenLabs v3** | en ligne | payant (offre gratuite limitée, non commerciale) | rires, émotions, très naturel |
| **MeloTTS** | local | gratuit | naturel |
| **Piper** | local | gratuit | très rapide, 4 voix |

Ordre d'essai dans `config.json` → `engines`, avec repli automatique (pas de clé, plus de crédits, pas d'internet…).
Une voix est tirée au hasard à chaque vidéo (jamais la même deux fois de suite).
`voice_mode` : `per_video` (une voix), `alternate` (dialogue : deux voix, si possible homme + femme, un slide sur deux),
`per_slide`. Un slide peut imposer sa voix avec `"voice": "Tom"`. Chaque voix a une langue (`lang` dans `voices.json`) :
`--lang en` traduit le projet (Gemini/Claude) et prend une voix anglaise (Piper Lessac / Ryan, ou ElevenLabs).

**ElevenLabs** : mets ta clé dans *Réglages* (ou dans `.env`), choisis des voix françaises dans la Voice Library,
puis `./run.sh --list-elevenlabs-voices` et copie leurs `voice_id` dans `voices.json`.
Balises d'émotion dans le texte : `[laughs]` `[sighs]` `[excited]` `[whispers]` `[curious]` `[surprised]`…
(1 ou 2 par slide). Elles sont retirées automatiquement des sous-titres et des voix locales.
L'audio ElevenLabs est mis en cache : refaire une vidéo ne recoûte rien.

## 🎨 Personnalisation

- **Thèmes** : `themes/*.json` (tech, minimal, neon). Copie-en un pour créer le tien (police, couleurs).
- **Logo** : `assets/logo.png` (ou via l'interface) → filigrane en haut à droite.
- **Musiques** : `music/` (libres de droits !) → l'une est tirée au hasard. Vide = musique composée automatiquement.
- **Réglages par défaut** : `config.json` (mode, formats, karaoké, transitions, volume, vitesse de lecture…).

## 🖼 Images IA (optionnel, payant)

Si un slide n'a pas d'image mais un `image_prompt`, et que l'option *Images IA* est activée, l'image est générée
avec le CLI `gemini-api` (déjà installé sur ta machine). Images en cache. Sinon : slide texte sur fond du thème.

## 📥 Automatisation (`inbox/`)

`./run.sh --watch` surveille `inbox/` : dépose-y un dossier (images + `texte.txt` ou `script.json`) ou un fichier
`.json`/`.txt`, la vidéo est générée puis le projet est rangé dans `inbox/done/` (ou `inbox/failed/` avec l'erreur).

## 💡 Astuces

- Écris « 30 pour cent » plutôt que « 30% » pour une bonne prononciation.
- Mode lecture : textes courts (≤ 140 caractères) affichés en grand au centre, textes longs en sous-titres.
  Vitesse réglable (`reading_speed` dans `config.json`).
- `--seed <n>` refait exactement les mêmes choix aléatoires (musique, couleurs, transitions).
- 720p est ~2× plus rapide que 1080p.

## 📣 Publier sur les réseaux

Dans **Mes vidéos**, le bouton **Publier** ouvre le kit de publication : un texte adapté à chaque réseau,
écrit par l'IA à partir du script (ou par un modèle simple sans IA), modifiable et enregistré.

| Réseau | Vidéo conseillée | Ce qui change |
|---|---|---|
| YouTube | 16:9 | titre optimisé, description avec chapitres et sources |
| YouTube Shorts | 9:16 (≤ 3 min) | titre court et intrigant |
| Instagram Reels | 9:16 | 1re ligne accrocheuse, 5 hashtags max, « sources en bio » |
| TikTok | 9:16 | légende très courte, ton oral |
| Facebook | 16:9 | ton conversationnel, sources en 1er commentaire |
| LinkedIn | 1:1 | ton pro, paragraphes courts, liens en commentaire |
| X | 16:9 | 280 caractères, hashtags compris |

Compteurs de caractères, boutons « Copier » et téléchargement de la bonne vidéo pour chaque réseau.
Un format manque ? **+ 9:16** sur la carte de la vidéo le fabrique seul, avec la même voix et la même musique,
sans refaire les autres formats.

## 📄 Licence

[MIT](LICENSE) — libre d'utiliser, modifier et partager, en gardant la mention de copyright.
Le rendu motion design utilise [HyperFrames](https://github.com/heygen-com/hyperframes) (Apache 2.0) et
[GSAP](https://gsap.com) (licence GSAP, gratuite), installés à part par `./setup.sh`.
Les voix Piper / MeloTTS et les images des articles gardent leurs propres licences.

