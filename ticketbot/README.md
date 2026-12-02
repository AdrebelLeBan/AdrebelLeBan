# 🎫 TicketBot — système de tickets Discord (Components V2 + dashboard web)

Bot de tickets complet en **Python / discord.py 2.7**. **Tous** les messages utilisent les **Components V2**
(Container, Section, TextDisplay, Thumbnail, MediaGallery, Separator, File) : aucun embed classique.
Toute la configuration se fait depuis une **interface web** (connexion Discord OAuth2) qui tourne dans le même processus que le bot.

## ✨ Fonctionnalités

| Domaine | Détails |
|---|---|
| **Types de tickets** | Illimités, chacun avec emoji, couleur, style de bouton, staff dédié, rôles mentionnés, rôles requis, message d'accueil, nom de salon, **formulaire de 5 questions max** (modal) |
| **Répartition en catégories** | Chaque type a **ses propres catégories Discord**. Plusieurs catégories par type = débordement automatique quand l'une atteint 50 salons ; si toutes sont pleines, une nouvelle catégorie est créée et enregistrée |
| **Panels** | Boutons (jusqu'à 25) ou menu déroulant, titre, description markdown, image, miniature, couleur, pied de page. **Aperçu en direct** dans le dashboard, publication et mise à jour en un clic |
| **Claim** | Bouton et `/claim`, `/unclaim`, `/ticket transfer`. Option « verrouiller après claim » : les autres membres du staff lisent mais n'écrivent plus |
| **Fermeture** | **Seul le staff peut fermer** (`/close`). Pour fermer avec l'accord du membre, le staff fait `/closerequest` (ou le bouton **Proposer la fermeture**) : **le membre qui a ouvert le ticket** accepte ou refuse avec deux boutons, et personne d'autre ne peut répondre à sa place. Raison optionnelle ou obligatoire (réglable) |
| **Transcription** | HTML autonome au style Discord (images de moins de 1,5 Mo intégrées en base64, donc elle reste lisible même si le CDN expire). **Envoyée automatiquement en MP** au membre, copiée dans un salon dédié, consultable sur le dashboard |
| **Archives** | Le salon fermé est **déplacé dans une catégorie d'archives visible uniquement par les admins** (permissions écrasées), puis renommé `ferme-0001`. Plusieurs catégories d'archives sont gérées en débordement |
| **Réouverture** | Bouton « Réouvrir » dans l'archive et `/reopen`, **réservés aux admins**. Le salon reprend sa catégorie et ses permissions d'origine |
| **Blacklist** | Stockée en base, **sans rôle**. Temporaire (`30m`, `12h`, `7j`, `2w`, `1mo`) ou définitive (`perm`), **raison obligatoire**, historique complet, levée avec raison, expiration automatique, MP au membre, logs. Accessible par `/blacklist`, clic droit sur un membre (« Blacklist tickets ») ou le dashboard |
| **🌐 Multilingue** | 6 langues intégrées (🇫🇷 🇬🇧 🇪🇸 🇩🇪 🇮🇹 🇵🇹). **Chaque ticket a sa langue** : formulaire, accueil, boutons, notifications, demande de fermeture, MP, note et transcription. Voir la section dédiée |
| **🔁 Traduction automatique** | Chaque message est traduit en direct entre le membre et le staff (Claude, DeepL ou LibreTranslate), avec les mentions, liens et le code préservés. Voir la section dédiée |
| **Gestion** | `/ticket add/remove/rename/priority/move/info/delete/transcript`, priorités (🟢🔵🟠🔴) |
| **Automatisations** | Avertissement puis fermeture automatique en cas d'inactivité, suppression des archives après N jours (optionnelle), limite de tickets ouverts par membre |
| **Satisfaction** | Note de 1 à 5 ⭐ demandée en MP après la fermeture, avec moyenne par membre du staff |
| **Stats** | Temps de première réponse, temps de résolution, satisfaction, classement du staff, répartition par type (`/stats` et dashboard) |
| **Messages** | **Tous** les textes du bot sont modifiables depuis le web, avec variables |
| **Logs** | Salon de logs (Components V2) et journal d'audit consultable sur le web |

### Niveaux d'accès
- **Admin** : permission Administrateur, *Gérer le serveur* ou un rôle « admin » configuré. A accès à tout : archives, réouverture, suppression, configuration web.
- **Staff** : rôles staff globaux ou propres à un type. Claim, fermeture, blacklist, onglets Tickets et Blacklist du dashboard.
- **Membre** : ouvre des tickets et **répond** aux propositions de fermeture du staff (accepter ou refuser). Il ne peut **jamais** fermer un ticket de lui-même : s'il a terminé, il prévient le staff dans le salon.

## 🚀 Installation

```bash
cd ticketbot
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env    # puis remplir le fichier
python run.py
```

1. Sur le [Developer Portal](https://discord.com/developers/applications), dans l'onglet **Bot**, active les intents **Server Members** et **Message Content** (indispensable pour les transcriptions).
2. Dans **OAuth2**, ajoute la redirection `OAUTH_REDIRECT_URI` (par ex. `http://localhost:8080/callback`) et copie le Client ID et le Client Secret dans `.env`.
3. Ouvre `http://localhost:8080`, connecte-toi, puis clique sur **Ajouter le bot**. Les permissions demandées sont : Gérer les salons, Gérer les rôles, Gérer les messages, Envoyer, Joindre des fichiers, etc.
4. Dans le dashboard, configure dans l'ordre : **Paramètres** (rôles staff et admin, catégories d'archives, logs), **Types de tickets**, **Panels** (« Enregistrer & publier »).
   Sinon, `/setup` crée en une commande 3 types d'exemple et un panel dans le salon courant.

> ⚠️ Le rôle du bot doit être placé **au-dessus** des rôles staff dans la hiérarchie. En production, sers le dashboard en HTTPS derrière un reverse proxy (nginx ou Caddy) et mets `COOKIE_SECURE=true`.

## 🖥️ Héberger sur un panel (Calagopus / Pterodactyl / Pelican)

1. **Créer le serveur** avec un egg **Python** (« Python Generic » ou équivalent), image **Python 3.11 ou plus**, 512 Mo de RAM suffisent. L'**allocation (port)** du serveur sert au dashboard web.
2. **Envoyer les fichiers** : dans *Fichiers*, téléverse `ticketbot.zip`, fais clic droit puis **Décompresser**, et vérifie que `run.py` est bien à la racine (`/home/container/run.py`, pas dans un sous-dossier). Tu peux ensuite supprimer le zip.
3. **Démarrage** (onglet *Startup*) : fichier Python `run.py`, fichier de dépendances `requirements.txt`. L'egg installe les dépendances à chaque démarrage.
4. **Configurer** : copie `.env.example` en `.env` dans le gestionnaire de fichiers, puis remplis :
   - `DISCORD_TOKEN`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET` ;
   - `PUBLIC_URL=http://<IP-du-node>:<port>` (l'adresse affichée dans l'onglet *Réseau*), ou ton domaine si tu as un reverse proxy ;
   - `OAUTH_REDIRECT_URI=<PUBLIC_URL>/callback`, à ajouter **à l'identique** dans le Developer Portal Discord › OAuth2 › Redirects ;
   - inutile de toucher à `WEB_PORT` : le bot utilise automatiquement le port du serveur (`SERVER_PORT`).
5. **Démarrer**. La console doit afficher `Dashboard disponible sur …` puis `Connecté en tant que …`.

> Ne mets jamais le token dans un fichier versionné : `.env` est ignoré par git, et l'archive fournie ne le contient pas. Les sauvegardes du panel conservent `data/` (base SQLite et transcriptions).

- **Compléter un type créé à la main** : un préréglage peut contenir des modèles (`fill_types`). Avec `fill="Nom du type"` dans `data/apply_preset.txt` (ex. `malheur fill="Support Bosseur"`), le bot remplit **seulement ce qui est vide** dans le type du même nom : message d'accueil, description, emoji, formulaire et traductions. Son nom, ses catégories Discord, ses rôles, sa couleur et son bouton ne sont jamais modifiés.
- **Diagnostic** : un fichier `data/diagnose.txt` fait écrire au bot, au prochain démarrage, un résumé de la configuration (types, formulaires, catégories et rôles par nom, panels) dans la console. Aucune donnée de membre n'est lue.

- **Prévenir les membres d'un rôle en message privé** (ex. Bosseurs → support prioritaire) : `data/notify_role_dm.txt` contenant `malheur dry type="Support Bosseur"` simule (liste des membres, aucun envoi), `malheur send type="Support Bosseur"` envoie. Le rôle est celui auquel le type est réservé (ou `role=<nom ou ID>`) ; `limit=N` / `user=<ID>` pour tester. Texte FR + EN : `notices.bosseur_dm`. Un membre n'est jamais prévenu deux fois, les bots sont ignorés, les MP fermés sont comptés, l'envoi s'arrête si Discord limite l'ouverture de MP (relance plus tard : seuls les restants seront prévenus). Refusé si le type n'est dans aucun panel. Après un `send`, la consigne est mémorisée : **tout nouveau membre qui reçoit ce rôle est prévenu automatiquement** (une seule fois).
- **Prévenir les anciens tickets** (changement de bot) : `data/notify_old_tickets.txt` contenant `malheur dry` fait **simuler** l'opération (comptage, aucun message), `malheur send` l'exécute, avec `limit=N` pour tester sur N salons ou `user=<ID>` pour un seul membre. Pour chaque salon des catégories « ticket » (hors fermés / archives / logs), le bot retrouve le membre qui l'a ouvert (première mention de l'ancien bot, sinon le seul membre autorisé), le mentionne avec le message `notices.old_tickets` du préréglage (FR + EN), puis le mémorise : **un salon n'est jamais prévenu deux fois**. Les salons du nouveau système, ceux auxquels le bot n'a pas accès et les membres partis sont ignorés. Un message par seconde environ.

## ❓ Questions des formulaires

Chaque type de ticket peut poser jusqu'à **5 questions** (limite de Discord) avant l'ouverture, dans une fenêtre Components V2. Trois types de réponse, au choix dans le dashboard (*Types de tickets*) :

- **Réponse courte** (une ligne) et **Paragraphe** (plusieurs lignes), avec une longueur maximale ;
- **Liste déroulante** : le membre choisit dans une liste (2 à 25 choix de 100 caractères maximum, un par ligne), avec l'option **plusieurs choix possibles**.

Les choix d'une liste se traduisent par langue (même nombre de lignes, même ordre) : le membre voit sa langue, mais le staff lit **toujours le texte d'origine** dans le ticket. Une liste qui a moins de 2 choix reste une réponse courte, et le dashboard le signale. Chaque formulaire reçoit des identifiants uniques, pour que deux membres qui valident en même temps ne mélangent jamais leurs choix.

## 🧱 Groupe Roblox

Le bot vérifie si le membre est dans ton groupe Roblox, via les API publiques de Roblox (aucune clé nécessaire).

- **Réglage** : *Paramètres › Groupe Roblox*, avec l'ID du groupe (le nombre dans `roblox.com/groups/<ID>/nom`). Vide = désactivé.
- **Automatique à l'ouverture** : si le formulaire du ticket contient une question dont le libellé mentionne « Roblox » (ex. *Pseudo Roblox*), le résultat s'affiche dans le message du ticket : ✅ dans le groupe (avec son rôle), ❌ pas dans le groupe, ⚠️ pseudo introuvable ou vérification indisponible. Le nom est un lien vers le profil Roblox.
- **Bouton « Revérifier Roblox »** (membre ou staff) : utile quand le membre vient de rejoindre le groupe. La revérification repart de l'identifiant Roblox, donc elle marche même si le compte a été renommé. Un délai de 10 secondes évite le spam.
- **`/roblox <pseudo>`** (staff) : vérifier n'importe quel pseudo, dans ou hors ticket.
- **Limites à connaître** : le pseudo est celui que le membre a **tapé**, rien ne prouve que le compte lui appartient (pour une liaison vérifiée Discord ↔ Roblox il faut un service comme Bloxlink ou RoVer). Une panne de Roblox n'empêche jamais d'ouvrir un ticket : la vérification est simplement marquée « indisponible ».

## 📦 Préréglages (configuration clé en main)

Un préréglage remplit d'un coup les types de tickets (avec leurs formulaires), le panel, les réponses rapides et les réglages. Ceux fournis sont dans `presets/` (par ex. `malheur.json` : serveur de création UGC Roblox, en français avec traduction anglaise).

- **Depuis le dashboard** : *Préréglages* → *Appliquer*.
- **Sans dashboard**, une seule fois au démarrage : crée le fichier `data/apply_preset.txt` contenant `malheur` (suivi de l'ID du serveur s'il y en a plusieurs). Le bot l'applique, écrit le compte rendu dans la console, puis renomme le fichier en `.done`.
- **Application prudente** : rien n'est supprimé, et les choix propres au serveur ne sont jamais écrasés (rôles staff/admin, salons de logs et de transcriptions, catégories d'archives, rôles de langue). Les types portant le même nom et le panel existant sont mis à jour au lieu d'être dupliqués ; les catégories « tickets » et « archives » sont reprises seulement si une seule correspond au nom.
- **Créer le tien** : copie `presets/malheur.json` et adapte-le (le test `test_presets` vérifie les limites de Discord : 5 questions par type, libellés de 45 caractères, etc.).

## 🌐 Tickets multilingues

Pour l'activer : **Dashboard › Paramètres › Langues**. Coche les langues proposées et choisis la langue par défaut.

**Choix de la langue par le membre (Components V2)**
- Le panel public reste dans la langue par défaut et reçoit un menu **🌐 Français · English · Deutsch…**.
- Quand le membre choisit sa langue, le bot lui répond avec une **copie du panel traduite et visible de lui seul** : titre, description, boutons et types traduits. Le salon n'est pas encombré.
- Les boutons de cette copie portent la langue dans leur `custom_id` (`tkb:open:<type>:<langue>`). Ils fonctionnent donc encore après un redémarrage.
- Si le membre clique directement sur le panel public, la langue de son client Discord est détectée automatiquement (désactivable).

**Ce qui est traduit**
- Tout ce que voit le membre dans son ticket : formulaire, accueil, boutons Claim/Fermer/Proposer la fermeture, priorité, notifications, demande de fermeture, avertissement d'inactivité, réouverture.
- Les messages privés et la transcription envoyés à la fermeture.
- Le modal de fermeture du staff suit la langue Discord du membre du staff.
- Les logs, les archives et la blacklist restent dans la langue du staff.

**Contenu et personnalisation**
- **Staff par langue** : par exemple, un rôle « Support EN » est ajouté et mentionné uniquement sur les tickets en anglais.
- **Contenu traduisible** : pour chaque type (nom, description, accueil, questions et placeholders) et chaque panel (titre, description, placeholder, pied de page). Un champ vide reprend la version par défaut.
- **Messages › onglet par langue** : les 66 textes du bot sont modifiables par langue (15 messages et 51 textes d'interface).
- Dans le nom des salons, `{lang}` donne le **drapeau** de la langue du ticket (par ex. `{lang}-{type}-{number}` → `🇫🇷-commande-ugc-0001`) et `{lang_code}` son code (`fr`). Si Discord refusait un nom avec emoji, le bot réessaie sans emoji. Les statistiques sont réparties par langue.
- **Ajouter une langue** : ajoute-la dans `LANGUAGES` et `STRINGS` de `core/i18n.py`. Un test vérifie que toutes les clés et toutes les variables sont présentes.

## 🔁 Traduction automatique

Le membre écrit dans sa langue et le staff dans la sienne. Sous chaque message, le bot répond avec une petite carte Components V2 `🌐 🇬🇧 → 🇫🇷 · Traduction automatique` qui contient la traduction.

- **Sens** : un message de membre est traduit vers la **langue du staff** (réglage du dashboard), un message du staff vers la **langue du ticket**. La langue source est détectée automatiquement.
- **Sans risque pour la mise en forme** : les mentions, salons, rôles, emojis personnalisés, timestamps, liens et blocs de code sont remplacés par des balises avant la traduction, puis restaurés. Les pings et le code ne sont donc jamais modifiés, et une mention perdue par le moteur est rajoutée à la fin.
- **Messages modifiés** : quand le message d'origine est modifié, sa traduction est mise à jour.
- **Fermeture** : la raison écrite par le staff est traduite dans le MP envoyé au membre. Les logs gardent la version d'origine.
- **Transcription** : les traductions y apparaissent sous chaque message.
- **Maîtrise des coûts** :
  - pas de traduction si le ticket est déjà dans la langue du staff (option) ;
  - les messages trop courts (« ok », 👍) sont ignorés, ainsi que ceux qui commencent par le préfixe `!nt` (note interne) ;
  - cache des traductions récentes ;
  - limite quotidienne de caractères par serveur (le compteur est remis à zéro au redémarrage du bot) ;
  - `/ticket translate false` pour un ticket précis.
- **Fiabilité** : une erreur du moteur ne bloque jamais le bot. Le message reste simplement sans traduction, et l'erreur est écrite dans les logs.

**Choisir le moteur** (dans `.env`, par le propriétaire du bot ; les clés ne passent jamais par le dashboard) :

| `TRANSLATION_PROVIDER` | Variables | Notes |
|---|---|---|
| `anthropic` | `ANTHROPIC_API_KEY`, `TRANSLATION_MODEL` (par défaut `claude-opus-5-5`) | SDK officiel `anthropic`. Réponse JSON structurée (langue détectée et traduction), effort `low`, consignes qui empêchent le texte du membre d'agir comme une instruction. Avec Opus 5.5, Sonnet 5.5 et Fable, un *fallback* serveur reprend automatiquement la requête si un filtre de sécurité la refuse. `TRANSLATION_MODEL` accepte n'importe quel modèle Claude (par ex. `claude-sonnet-5-5` ou `claude-haiku-5-5`, moins chers) |
| `deepl` | `DEEPL_API_KEY` | Une clé gratuite (qui finit par `:fx`) utilise automatiquement l'API Free. Balises protégées en mode XML |
| `libretranslate` | `LIBRETRANSLATE_URL`, `LIBRETRANSLATE_API_KEY` (optionnelle) | Open source et auto-hébergeable (`docker run -p 5000:5000 libretranslate/libretranslate`) |

Ensuite, chaque serveur active et règle la traduction dans **Dashboard › Paramètres › Traduction automatique** : langue du staff, sens de traduction, préfixe, nombre minimum de lettres, limite quotidienne. Cette page affiche aussi le moteur actif et la consommation du jour.

## 🧾 Commandes

| Commande | Qui | Rôle |
|---|---|---|
| `/claim` · `/unclaim` | Staff | Prendre en charge un ticket ou le libérer |
| `/close [raison]` | Staff | Fermer, transcrire, envoyer en MP et archiver |
| `/closerequest [raison]` | Staff | Proposer au membre de fermer le ticket (il accepte ou refuse) |
| `/reopen` | Admin | Réouvrir un ticket archivé |
| `/ticket add·remove·rename·transfer·priority·move·info` | Staff | Gestion du ticket courant |
| `/ticket language <langue>` | Staff | Changer la langue du ticket (messages et staff de langue) |
| `/ticket translate <actif>` | Staff | Activer ou désactiver la traduction automatique dans ce ticket |
| `/ticket delete` · `/ticket transcript` | Admin | Suppression définitive, obtention de la transcription |
| `/blacklist add <membre> <durée> <raison>` | Staff | Sanctionner (temporaire ou `perm`) |
| `/blacklist remove <membre> <raison>` · `info` · `list` | Staff | Lever une sanction, voir l'historique ou la liste |
| Clic droit → Applications → **Blacklist tickets** | Staff | Blacklist via un modal |
| `/stats` | Staff | Statistiques |
| `!tradoff` · `!tradon` | Staff (dans un ticket) | Désactive / réactive la traduction automatique de ce ticket (message simple, pas une commande slash) |
| `/setup` · `/panel send` · `/dashboard` | Admin | Configuration express, publication d'un panel, lien vers le dashboard |

## 🗂️ Architecture

```
ticketbot/
├── run.py                 # point d'entrée (bot et web dans la même boucle asyncio)
├── core/
│   ├── bot.py             # TicketBot : intents, chargement, suivi d'activité, erreurs
│   ├── service.py         # toute la logique métier (partagée par les commandes, les boutons et le web)
│   ├── layouts.py         # constructeurs Components V2
│   ├── interactions.py    # boutons et menus persistants (DynamicItem) et modals
│   ├── transcript.py      # transcription HTML
│   ├── database.py        # SQLite (aiosqlite)
│   ├── settings.py        # réglages et messages par défaut
│   └── utils.py           # durées, permissions, formatage
├── cogs/                  # tickets, blacklist, admin, tasks (boucles de fond)
└── web/                   # aiohttp, Jinja2, CSS
```

Les boutons utilisent des `custom_id` du type `tkb:<action>:<id>` traités par des `DynamicItem` : ils **continuent de fonctionner après un redémarrage**, sans stockage de vue.

---

## 💡 Idées à ajouter

Idées tirées des fonctionnalités de projets open source connus ([discord-tickets/bot](https://github.com/discord-tickets/bot), [TicketsBot](https://github.com/TicketsBot-cloud), Ticket Tool, ModMail…) et de besoins courants :

**Expérience membre**
1. **Horaires d'ouverture du support** : message automatique « hors horaires, réponse sous X h », voire blocage de l'ouverture pour certains types.
2. **Tickets en threads privés** au lieu de salons : pas de limite de 50 par catégorie, plus léger.
3. **Ticket par MP (modmail)** : le membre écrit au bot et la conversation est relayée dans un salon.
4. **Mode anonyme du staff** : les réponses partent sous le nom « Support » via un webhook.
5. **Langue par membre du staff** : traduire vers la langue de chaque membre du staff (via sa locale Discord) plutôt que vers une langue unique.
6. **Questionnaire de sortie** plus riche (modal avec commentaire libre en plus des étoiles).
7. **Rappel au membre** quand le staff répond pendant qu'il est hors-ligne (MP « Tu as une réponse dans ton ticket »).

**Staff et modération**
8. **Escalade** : bouton « Escalader » qui ajoute un rôle supérieur et passe la priorité en Urgente.
9. **Notes internes** visibles seulement par le staff (salon ou thread privé lié au ticket).
10. **Blacklist par type** (interdire seulement les Partenariats, par exemple) et **paliers automatiques** (3 abus = 7 j, puis définitif).
11. **Avertissements avant blacklist** (`/ticketwarn`) avec compteur.
12. **Anti-spam d'ouverture** : cooldown entre deux tickets, détection des tickets vides fermés sans message.
13. **Auto-assignation** : distribution tournante (round-robin) des tickets au staff disponible.
14. **Statut du staff** (« disponible » ou « absent ») qui influence l'assignation et les pings.
15. **SLA** : alerte si un ticket n'a pas de réponse du staff en moins de X minutes, avec ping du rôle d'escalade.

**Dashboard**
16. **Recherche plein texte dans les transcriptions** (SQLite FTS5).
17. **Graphiques** : tickets par jour, heures de pointe, temps de réponse par membre du staff.
18. **Export CSV** des tickets et des sanctions.
19. **Rôles d'accès au dashboard** plus fins (lecture seule, modérateur blacklist, etc.).
20. **Répondre à un ticket depuis le web** (chat en direct via WebSocket).
21. **Modèles de panels et de types** importables et exportables en JSON (sauvegarde ou copie vers un autre serveur).
22. **Webhooks sortants** (Slack, Trello, Notion) à l'ouverture ou à la fermeture.

**Technique**
23. **PostgreSQL** et plusieurs shards pour les gros bots.
24. **Sauvegarde automatique** de la base et des transcriptions (S3 ou R2).
25. **Transcriptions liées par URL signée** au lieu du fichier joint en MP.
26. **Commande `/ticket topic`** et **épinglage automatique** des messages importants.
27. **Intégration de l'IA** : résumé automatique du ticket à la fermeture, suggestion du bon type ou de tags de réponse.
