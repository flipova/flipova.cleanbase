# Effaceur

**Efface ton empreinte numérique et fais le ménage dans tes boîtes mail.** Un seul logiciel libre pour Windows, macOS, Linux et Android (iOS possible), construit en Python avec [Flet](https://flet.dev). Tout se passe sur ton appareil : aucun serveur intermédiaire, aucun compte à créer.

## Fonctionnalités

### Ménage dans les boîtes mail (autant de comptes que tu veux)
- **Multi-comptes IMAP** : Gmail, Outlook/Hotmail, Yahoo, iCloud, Orange, Free, SFR, La Poste, Bouygues, GMX, Proton (via Bridge), mailbox.org, Posteo, Infomaniak, Fastmail, ou n'importe quel serveur IMAP. Les réglages sont pré-remplis selon l'adresse.
- **Analyse incrémentale rapide** : seuls les en-têtes sont lus et mis en cache localement, jamais le contenu des mails. Une boîte de 50 000 messages s'analyse en quelques minutes, puis seuls les nouveaux mails sont relus.
- **Top expéditeurs et domaines** (par nombre, taille ou date), avec sélection multiple et actions groupées : corbeille, suppression définitive, archivage, déplacement, marquer lu/non lu, étoile, indésirables.
- **Désabonnement des newsletters**, de trois façons selon ce que l'expéditeur propose :
  - « one-click » RFC 8058, entièrement automatique ;
  - email de désinscription ;
  - lien à ouvrir dans le navigateur.

  Les anciens mails peuvent partir à la corbeille en même temps, et une règle peut jeter automatiquement les suivants. L'appli signale aussi les expéditeurs qui continuent d'écrire après le désabonnement.
- **Doublons** (même Message-ID dans un dossier), **gros mails et pièces jointes**, **vieux mails**, taille de chaque dossier.
- **Recherche avancée** par expéditeurs, domaines, objet, ancienneté, taille, non lus, pièces jointes ou type de dossier. Une recherche peut être enregistrée comme **règle automatique**.
- **Vider la corbeille ou les indésirables** d'un compte en un clic.
- **Mode simulation** avant toute action, et corbeille par défaut : rien n'est supprimé définitivement sans le demander explicitement.

### Effacement chez les courtiers en données (RGPD)
- **732 courtiers** embarqués : la liste de [delistd](https://github.com/drumandbytes/delistd) (licence MIT), plus des ajouts français (Sirdata, Weborama, Ogury, Numberly, Kaspr, Cartégie/IDAIA, SLS Data, Base Plus, LiveRamp France, SocieteInfo). Ils sont filtrés par pays et par région (UE, international, États-Unis).
- **Demandes renforcées**, en français ou en anglais selon l'organisme :
  - opposition à la prospection (art. 21, que l'organisme ne peut pas refuser) ;
  - effacement (art. 17) ;
  - notification des destinataires de tes données (art. 19) ;
  - origine des données (art. 14/15).

  Pas de date de naissance envoyée, et pas de pièce d'identité sans doute motivé (art. 12.6).
- **Envoi depuis ta propre boîte**, avec un délai entre deux envois et un nombre maximum par lot.
- **Suivi automatique** :
  - les réponses sont retrouvées dans tes boîtes et classées (effacé, aucune donnée, lien à confirmer, pièce d'identité demandée, formulaire, refus) ;
  - l'échéance d'un mois est suivie et les demandes en retard sont signalées ;
  - relance en un clic ;
  - texte de **plainte CNIL** prêt à coller.
- **Découverte des comptes** : les expéditeurs de tes mails sont rapprochés d'un annuaire de **2 338 organismes** avec leur contact RGPD ([datarequests.org](https://www.datarequests.org), CC0). Les mails de bienvenue, commandes ou mots de passe signalent les comptes que tu peux faire supprimer en lot.
- **Dossier de preuves** : export HTML (à imprimer en PDF) et CSV, avec textes envoyés, Message-ID, dates et réponses.

### Sécurité
- Les mots de passe et jetons OAuth sont dans un **coffre chiffré** : clé dérivée par scrypt du mot de passe maître, chiffrement Fernet (AES + HMAC). Le mot de passe maître n'est stocké nulle part.
- Connexions TLS vérifiées. Le « one-click » n'accepte que HTTPS (HTTP seulement vers localhost).
- **OAuth2** Gmail (PKCE + boucle locale) et Microsoft (code d'appareil), avec **tes propres** identifiants d'application : aucun secret n'est intégré au code (voir [docs/OAUTH.md](docs/OAUTH.md)).

## Démarrer en développement

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -e ".[dev]"
flet run src/main.py          # interface graphique (fenêtre de bureau)
pytest -q                     # tests (vrai serveur IMAP pymap + SMTP aiosmtpd + interface sans écran)
```

## Compiler pour chaque plateforme

`flet build` télécharge Flutter tout seul et produit une appli autonome, avec Python embarqué. On compile en général chaque plateforme sur son propre OS. La CI GitHub (`.github/workflows/build.yml`) le fait automatiquement pour les cinq cibles à chaque push, et publie une *release* quand tu pousses un tag `v*`.

| Cible | Commande | Machine | Résultat |
|---|---|---|---|
| Windows | `flet build windows` | Windows + Visual Studio 2022 (charge « Développement desktop C++ ») | `build/windows/` (`Effaceur.exe`) |
| macOS | `flet build macos` | macOS + Xcode | `build/macos/Effaceur.app` |
| Linux | `flet build linux` | Linux + `ninja-build libgtk-3-dev clang cmake pkg-config` | `build/linux/` |
| Android | `flet build apk` (ou `aab` pour le Play Store) | n'importe quel OS + JDK 17 (le SDK Android est installé automatiquement) | `build/apk/*.apk` |
| iOS | `flet build ipa` | macOS + Xcode + compte Apple Developer | `build/ipa/` |

Raccourcis : `scripts/build.sh linux|macos|apk` et `scripts\build.ps1` (Windows).

Pour un APK signé, crée un keystore et renseigne `[tool.flet.android.signing]` dans `pyproject.toml`, ou utilise les options `--android-signing-*` de `flet build`.

## Ligne de commande (serveur, cron, automatisation)

```bash
effaceur-cli init                                   # crée le coffre (EFFACEUR_PASSWORD pour l'automatiser)
effaceur-cli compte-ajout moi@gmail.com             # pré-remplit Gmail ; demande le mot de passe d'application
effaceur-cli analyser
effaceur-cli expediteurs -n 30 --tri size
effaceur-cli nettoyer trash --newsletters --plus-vieux-que 180            # simulation
effaceur-cli nettoyer trash --newsletters --plus-vieux-que 180 --appliquer
effaceur-cli desabonner --min 5 --appliquer
effaceur-cli profil --nom "Marie Dupont" --email moi@gmail.com --ville Lyon --cp 69001 --pays France
effaceur-cli courtiers --compte 1 --region eu --region global
effaceur-cli envoyer --max 100
effaceur-cli reponses                               # après `analyser`
effaceur-cli preuves
```

## Organisation du code

```
src/main.py                 point d'entrée Flet
src/effaceur/core/          logique métier sans interface (testée)
  imapconn.py               IMAP robuste (UID, lots, MOVE/UIDPLUS, SPECIAL-USE, UTF-7)
  scanner.py                analyse incrémentale -> cache SQLite des en-têtes
  cleanup.py                statistiques, critères, actions groupées, règles
  unsubscribe.py            List-Unsubscribe : one-click / mailto / web
  gdpr.py, templates.py     demandes RGPD, délais, relances, classification des réponses
  discovery.py, catalog.py  rapprochement expéditeurs <-> organismes / courtiers
  evidence.py               dossier de preuves HTML / CSV
  vault.py, oauth.py        coffre chiffré, OAuth2 Google / Microsoft
src/effaceur/ui/            interface Flet adaptative (rail sur ordinateur, barre du bas sur mobile)
src/effaceur/cli.py         ligne de commande
src/effaceur/data/          catalogues JSON (régénérables : scripts/build_data.py)
tests/                      tests unitaires, intégration IMAP/SMTP réels, interface sans écran
```

## Limites connues
- **Outlook/Hotmail personnels** : Microsoft impose OAuth. Il faut enregistrer une application gratuite sur Azure (10 minutes, voir docs/OAUTH.md).
- **Proton Mail** : nécessite Proton Bridge, donc uniquement sur ordinateur.
- **Android** : le désabonnement « web » et l'OAuth Google ouvrent le navigateur du téléphone. Les exports s'enregistrent via le sélecteur de fichiers.
- Les analyses tournent quand l'appli est ouverte. Pour un fonctionnement planifié, utilise `effaceur-cli` avec cron ou le Planificateur de tâches Windows.
- La classification des réponses repose sur des mots-clés FR/EN. Corrige le statut à la main si besoin (menu ⋮).

## Licences
Code sous licence MIT (voir `LICENSE`). Données tierces : voir `THIRD_PARTY.md`.
