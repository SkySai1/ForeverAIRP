# ForeverAIRP

[English](../README.md) · [Русский](README.ru.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md)

ForeverAIRP traduit les messages des joueurs et des PNJ dans WoW Forever. Le crayon au bout d’une ligne de chat permet de traduire le message ou de préparer une réponse dans la langue du personnage. L’assistant Windows traite la requête en arrière-plan.

## Installation

1. Copiez le dossier complet `addon\ForeverAIRP` dans `Interface\AddOns` du client Forever. Vérifiez la présence de `Interface\AddOns\ForeverAIRP\ForeverAIRP.toc` et activez l’addon à la sélection du personnage. La version d’interface déclarée est `16001`. Pour connaître celle du client, utilisez `/dump select(4, GetBuildInfo())`.
2. Lancez `dist\ForeverAIRP.exe` sous Windows. Cet exécutable est portable. Lors d’une mise à jour, remplacez le dossier complet de l’addon, puis redémarrez le jeu et l’assistant.

Pour exécuter les sources, installez Python 3.11 ou ultérieur avec Tk, puis lancez ces commandes dans PowerShell à la racine du projet.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m foreverairp
```

Avec Python 64 bits, `.\build-exe.ps1` télécharge les dépendances et crée `dist\ForeverAIRP.exe` avec son icône, les traductions, les sons et les bibliothèques vocales. Pour utiliser votre icône, lancez `.\build-exe.ps1 -IconPath '.\icone.png'` avec un PNG carré d’au moins 256 × 256 pixels ou un fichier ICO.

Sur le poste de compilation, activez **tcl/tk and IDLE** dans le programme d’installation de Python pour Windows. Avant de remplacer le fichier EXE dans `dist`, le script ouvre l’interface avec un profil temporaire et vérifie que Tcl/Tk provient de l’exécutable. Vous pouvez ensuite le copier sur un poste sans Python.

## Connexion et langues

L’addon utilise la langue du texte du client WoW. Par défaut, l’assistant utilise la langue d’affichage de Windows. Dans **Langues et saisie → Langue d’affichage (après redémarrage)**, choisissez l’anglais, le russe, l’allemand, le français ou l’espagnol. Enregistrez puis redémarrez l’assistant. L’anglais sert de langue de repli. La langue source (`auto` pour la détection), la langue des traductions reçues et celle des réponses se règlent séparément.

- **Serveur HTTP compatible.** Dans **Connexion**, renseignez l’URL de base, par exemple `http://127.0.0.1:1234/v1`, et la clé si nécessaire. Chargez la liste des modèles ou saisissez un identifiant. L’assistant utilise `GET /models` et `POST /chat/completions`. Un modèle multilingue local capable de répondre en JSON permet de traiter les traductions sur votre PC.
- **Forfait ChatGPT.** Connectez-vous via le navigateur, autorisez l’utilisation du forfait puis choisissez un modèle du compte. **Ajouter un compte** permet une autre inscription. Changer de compte actualise le catalogue. Un fournisseur distant reçoit le message choisi et son contexte. [Connexion](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [Modèles du compte](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
- **Proxy.** Les requêtes, la connexion au compte et le téléchargement de Whisper suivent les paramètres réseau de Windows, y compris les exceptions, PAC, WPAD et les redirections. Les adresses de bouclage sont jointes directement. Avant le lancement, `$env:FOREVERAIRP_PROXY_MODE = 'environment'` permet d’utiliser `HTTP_PROXY`, `HTTPS_PROXY` et `NO_PROXY`. Windows choisit la route des protocoles sans réglage explicite. [Proxy Windows](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpopen)

Les paramètres sont enregistrés dans `%LOCALAPPDATA%\ForeverAIRP\settings.json`. Chaque clé est associée à l’URL de son serveur. Windows DPAPI protège les clés et les identifiants ChatGPT dans des fichiers séparés.

## Traduire et répondre en jeu

1. Ouvrez la fenêtre par un clic gauche sur l’icône de la minicarte ou avec `/fairp`. Un clic droit ouvre les paramètres. Faites glisser l’icône le long du bord pour la déplacer.
2. Cliquez sur le crayon du message voulu. Le texte, son auteur et le canal apparaissent dans la session active. Choisissez **Traduire**, **Répondre** ou **Répondre RP**. Chaque choix actualise le champ **Requête**. Appuyez sur **Ctrl+C**. Un son bref confirme la prise en charge.
3. Après le signal montant, faites **Ctrl+V** dans **Requête** ou **Traduction du message**. Pour une réponse, vous obtenez aussi le texte destiné au chat et sa traduction pour le relire. Le mode RP applique le style du personnage ou la consigne RP générale.
4. Si vous modifiez la réponse, sa précédente traduction est effacée. **Traduire la réponse** permet de vérifier la nouvelle formulation. **Insérer dans le chat** remplit la saisie. Vérifiez le canal et appuyez sur **Entrée** pour publier. Les textes longs sont insérés par segments de 255 octets maximum. Cliquez après l’envoi de chaque segment. **Ctrl+A**, **Ctrl+C** copie un champ entier.

### Écrire un message et gérer les sessions

Choisissez **Mon message** dans une session, même vide. Écrivez dans **Votre texte**, puis choisissez **Traduire** ou **Traduire RP**. Les deux utilisent la langue des messages sortants. La seconde action applique le style du personnage. Copiez la requête, puis collez le résultat après le signal. Relisez ou modifiez **Traduction pour le chat** avant l’insertion. **Nouveau message** permet de poursuivre. **Message du chat** revient à l’interlocuteur. Chaque onglet conserve son mode et son brouillon.

L’onglet actif est souligné en or. Le **+** près des onglets crée une conversation. **Suppr. session** demande confirmation avant de retirer l’onglet, le brouillon et l’historique. Une session vide remplace la dernière session supprimée. Fermer puis rouvrir la fenêtre crée un onglet. Les anciens restent accessibles jusqu’à leur suppression ou au rechargement de l’interface. Les boutons **−** et **+** du titre réduisent et rétablissent la fenêtre. Ses dimensions sont fixes. Faites défiler les textes longs dans leurs champs.

**Historique** affiche les interlocuteurs, leurs messages et les réponses. À l’insertion dans le chat, le texte du champ Réponse remplace la proposition initiale de l’IA dans l’historique. **Joindre l’historique** ajoute les échanges précédents de la session à la requête. Si celle-ci dépasse 49 152 caractères, les échanges complets les plus récents sont retenus. Le réglage par défaut des nouvelles sessions est accessible par clic droit sur la minicarte.

### Suivre une opération

**Prêt pour le jeu** indique l’heure, l’état, l’action, l’auteur et le texte de chaque opération. Les pictogrammes colorés indiquent **En attente → Chargement → Traduction → Livré**. Le chargement correspond à la lecture des métadonnées du presse-papiers. L’état Livré confirme que le résultat y a été écrit. La file, l’attente de la voix, les problèmes de presse-papiers et les échecs apparaissent dans la ligne concernée.

Double-cliquez sur une ligne ou sélectionnez-la et appuyez sur **Entrée**. La fenêtre affiche les étapes horodatées, l’original, le résultat et les paquets complets avec leurs métadonnées. Copiez la requête pour réessayer, ou le résultat pour le coller en jeu. L’assistant surveille la marque `FARP2;Q,` et vérifie sous le même verrou Windows le contenu et le numéro de modification avant d’écrire `FARP2;R,`. Si vous avez copié autre chose, **Presse-papiers modifié** vous invite à récupérer le résultat dans les détails. Une requête déjà traitée peut être livrée depuis la mémoire locale, même après redémarrage. L’addon vérifie l’opération et les identifiants de requête et de message pour retrouver le bon onglet.

### Journal, mémoire et voix

- `/fairp journal` donne accès aux explications, à trois réponses proposées, à un message personnel et à la voix. `/fairp history` ouvre les traductions avec filtre de canal. `/fairp draft` permet de modifier et d’insérer les segments. `/fairp import` place le curseur pour recevoir un résultat et `/fairp export` prépare la traduction.
- Sous **Mémoire du personnage**, choisissez ou saisissez son nom complet. Enregistrez une histoire, une façon de parler, des connaissances sur l’univers et un glossaire. Le style personnel est prioritaire. Les profils et résultats sont stockés dans `%LOCALAPPDATA%\ForeverAIRP\context.sqlite3`. Les anciennes requêtes et le journal peuvent reprendre jusqu’à huit messages du même interlocuteur et du même canal.
- Activez `/chatlog`, choisissez `Logs\WoWChatLog.txt` sous **Langues et saisie** puis **Lire les nouvelles lignes**. La lecture démarre à la fin du fichier. Sélectionnez les lignes avec Ctrl ou Maj et traduisez-les. Copiez les résultats pour `/fairp legacyimport`. Pour les paquets manuels FARP1, `/fairp legacy` exporte jusqu’à huit lignes.
- Téléchargez **Whisper small (486 Mo)** ou choisissez un modèle CTranslate2 local. Le téléchargement est vérifié et peut reprendre avec les fichiers déjà validés. Depuis les sources, installez `.\.venv\Scripts\python.exe -m pip install -e ".[voice]"`. Copiez une requête **Voix** du journal. Quand le micro est prêt, maintenez **F8** pendant la dictée puis relâchez pour reconnaître jusqu’à 60 secondes de parole. L’audio est traité localement. Le fournisseur reçoit la transcription et le contexte. Désactiver le micro libère la file. Hors requête vocale, la dictée remplit le brouillon de l’assistant. Windows peut aussi lire les traductions à voix haute. [Modèle Whisper](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120)

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\build\venv\Scripts\python.exe -m unittest discover -s tests -p test_build.py -v
```

Les tests exécutent les fichiers Lua de l’addon avec une API de jeu simulée, Tk, un serveur HTTP local et des échantillons PCM courts. En jeu, vérifiez un message de joueur et de PNJ, une réponse modifiée, le changement de session et la validation manuelle dans le chat. Essayez le micro et le fournisseur avec votre propre compte.
