# ActuCast — suivi de réalisation

Relire ce fichier et `git status --short` avant chaque reprise. Les images slide1 à slide5 et script.json étaient déjà modifiés. Préserver les travaux en cours et les brouillons. Utiliser des profils temporaires et des signaux de test, sans publication ni dépense.

## Fonctionnalités intégrées

- [x] Projets sur disque dans .studio, sauvegarde automatique, 30 versions, restauration, copie, recherche par dossier, ZIP et médiathèque partagée par empreinte.
- [x] Chronologie estimée, écoute et aperçu d’un slide, réorganisation, durée et transition, annuler/rétablir, réemploi des clips FFmpeg inchangés.
- [x] Ma voix par slide. Enregistrement au micro et import, écoute, remplacement, retrait et stockage dans les versions, ZIP et historique. Une traduction laisse la prise dans sa langue source.
- [x] Traduction par ligne, section ou script, choix du moteur, Ollama, lexique, aide à la détection, suivi des changements, lecture, versions multiples préservant les textes déjà enregistrés.
- [x] Rédaction. Sélection et comparaison des extraits de presse, signalement des liens déjà traités, réécriture, durée cible et styles IA. Madagascar, Afrique, océan Indien.
- [x] Modèles par reprise des réglages, titres de fin, bandeau, repère sur carte fournie, barres animées, jusqu’à six médias. Les miniatures, sous-titres et le mixage automatique existaient déjà.
- [x] Audio. Prononciation, débit, pauses, comparaison, cache local. Normalisation et baisse de la musique pendant la parole conservées.
- [x] Planification quotidienne du serveur web, file, suspension, reprise, nouvelle tentative manuelle, notifications facultatives. Publication manuelle pour les programmes.
- [x] Accueil, état des productions, disque, volume à synthétiser, coût au tarif saisi et moteurs disponibles.

## Accès aux huit ensembles de fonctions

| Fonction | Où la trouver | Limites et vérifications |
|---|---|---|
| [Montage](docs/images/montage.png) | Montage ou Créer → Montage · Timeline | Lecture avec voix locale, prise personnelle et musique, puis aperçu du mixage final. Les bandes audio suivent les slides. Déplacement, durée, animation, annulation, rétablissement et rendu de 10 s vérifiés dans Chrome. |
| Langues | Outils → Traductions | Téléchargement Ollama testé avec réponse simulée. Deux traductions en parallèle au maximum, une si le premier moteur est local. |
| Rédaction | Actu auto → Voir et comparer les articles | 20 sujets simulés. Écarts de chiffres et analyse IA sur demande, à relire. |
| Habillage | Outils → Identité visuelle, Créer → Transition et infographie | Carte fournie par l’utilisateur. Utiliser FFmpeg pour les repères, les barres et les médias multiples. |
| Audio | Outils → Voix et audio, Montage → Ma voix | Micro simulé et rendu audio vérifiés. |
| Projets | Accueil · Projets, Outils → Médiathèque | Versionnement et export ZIP testés. |
| Programmes | Outils → Automatisation | Serveur actif requis. Validation humaine avant publication. |
| Suivi | Accueil · Projets, Outils → Budget et crédits | Coût estimé et solde ElevenLabs distincts. Réponse du compte simulée. |

## Point de reprise

- [x] Choix du logo et de la musique par projet, conservation ZIP, hauteur de voix et vérifications mobiles à 390 px.
- [x] 36 tests Python réussis. Vérifications JS, contrôle Git et essais Chrome terminés. Guide ajouté au README.
- [ ] Valider la qualité de traduction avec un meilleur modèle malgache et un locuteur avant de recommander un modèle. Llama 3.2 installé a répété ou mal traduit les exemples. Le navigateur de test a renvoyé `unavailable` pour fr → mg.
- [ ] Essai facultatif sur le matériel de l’utilisateur. Les tests Chrome emploient un micro simulé.

## Reprendre ici

Redémarrer le serveur web pour charger les nouvelles routes et actualiser le navigateur. Les essais ont utilisé un port et une bibliothèque temporaires. Aucune publication, programmation réelle ou commande de traduction payante n’a été lancée.
Pour la suite, comparer les traductions sur des phrases validées en français et en malgache avant de choisir un modèle par défaut. Les services externes et les flux réels restent à tester avec les comptes de l’utilisateur. La comparaison des sources présente les extraits. Elle ne vérifie pas automatiquement les faits. Le coût estimé couvre la synthèse source au tarif saisi, avec consultation séparée du solde ElevenLabs sur demande.

## Vérification

`.venv/bin/python -m unittest discover -s tests` puis `cat web/static/{app,studio,record,montage,typography,tools}.js | node --check` et `git diff --check`.
Le test facultatif `.venv/bin/python -m tests.check_montage` utilise Chrome, Puppeteer de .hyperframes, un port libre et un dossier temporaire.
Les tests Python couvrent le signal de 440 Hz dans le MP4, l’absence d’appel TTS sur une prise personnelle, l’archive, la concurrence des versions, la programmation, les réglages et le cache de clips. Le test Chrome a validé le micro simulé, le rendu, les brouillons, les traductions simulées et le diagnostic réel de disponibilité.

## Actu auto — sélection étendue

- [x] Sélection manuelle de tous les sujets affichés (20 actuellement), compteur, sélection globale et retour au mode automatique. Le nombre automatique et les programmes utilisent la même limite.
- [x] Test de 20 sujets en mode simple et avec réponse IA incomplète. Chrome a vérifié les changements de sélection sur une liste simulée. Les cinq extraits par sujet et les cinq titres de la couverture restent des limites de présentation indépendantes.


## Montage — confort de lecture

- [x] Lecteur élargi, timeline sur toute la largeur, zoom Ctrl + molette, Espace pour lire et suspendre, M pour couper le son, double-clic pour le plein écran.
- [x] Commandes Avec voix et Musique dans le montage. Lecture rapide sans voix payante. La musique automatique sans fichier utilise une boucle locale de 24 s pour le brouillon.
- [x] Chrome avec une image importée et une voix Piper française. Contrôle des positions de lecture de la narration et de la musique, pause, affichage à 1920 et 390 px. La sortie physique des haut-parleurs reste à vérifier sur la machine.

## Contrôle des effets et des réglages

- [x] 13 transitions FFmpeg assemblées sur deux clips de couleur. Durée obtenue de 1,6 s pour chacune. Fondu et coupe sèche contrôlés par lecture des pixels. Transition sortante visible sur la timeline et commande de simulation dans Montage.
- [x] Mise en avant disponible sur FFmpeg et HyperFrames, y compris sur les scènes courtes. Quatre styles, opacité, fond, contour, texte, position et animation dans [Style](docs/images/typographie.png).
- [x] Choix local de police, taille et couleur par type de texte. Validation des valeurs avant rendu, sauvegarde et relecture. Karaoké en bas et au centre. Couleurs vérifiées sur les MP4 de test FFmpeg et HyperFrames.
- [x] Voix par slide prioritaire, erreur explicite si indisponible, alternance sans répétition immédiate lorsque plusieurs voix automatiques sont disponibles.
- [x] 36 tests Python et scénario Chrome sur projet temporaire. Les vérifications portent sur des cas représentatifs. Les combinaisons de toutes les polices, thématiques, longueurs de texte et formats ne sont pas exhaustivement testées.
- [ ] Après redémarrage du serveur, valider le projet de production avec Aperçu avec son. La lecture rapide est une simulation, notamment pour les transitions et le minutage des mots. Les styles sont communs au projet. Les pistes multilingues sélectionnables ne contiennent pas les effets incrustés.
