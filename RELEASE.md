# Préparer et publier une version de Physalix

> **Depuis Physalix 1.2.0**, le code source, les installateurs et le manifeste
> `update.json` sont publiés dans `jeansittler/Physalix`. L’application consulte
> `https://github.com/jeansittler/Physalix/releases/latest/download/update.json`.
> Le dépôt historique `Physalix-releases` ne fait plus partie de la chaîne de
> publication des versions 1.2.x.

## Préparation 1.2.0

- Version stable exacte : `1.2.0`, sans canal de développement.
- Build non signé accepté ; aucune tentative de contournement SmartScreen.
- AppId Inno conservé et association `.physalix` installée au niveau machine.
- `Physalix-Setup-1.2.0.exe`, son SHA-256 et `update.json` doivent être joints à
  la Release `v1.2.0` du dépôt principal.

## Préparation 1.1.3

Traduction en français des boutons de la fenêtre de confirmation lors de la fermeture d’un projet non enregistré.

- Correction locale dans `ProjectFiles.confirm_save()` : mêmes boutons standard
  Save/Discard/Cancel et mêmes retours, libellés français explicites. Aucun
  traducteur Qt global ajouté ; logique de sauvegarde inchangée.
- 18 tests projet et 33 tests updater ciblés réussis, puis 164 tests réussis
  dans le pipeline `scripts/build_release.ps1`. Les tests du dialogue cliquent
  les vrais boutons Qt et couvrent fermeture/remplacement, sauvegarde réussie,
  abandon, annulation, fermeture de la boîte, annulation du choix de fichier,
  erreur d'écriture, vidéo en préparation et refus d'écrasement.
- Source de version : `physalix/_version.py`. Artefacts générés et vérifiés :
  `artifacts/Physalix-Setup-1.1.3.exe` et `artifacts/update.json`, URL publique
  `https://github.com/jeansittler/Physalix-releases/releases/download/v1.1.3/Physalix-Setup-1.1.3.exe`.
- Build PyInstaller et lancement autonome réussis ; version embarquée et
  métadonnées PE de l'application et de l'installateur vérifiées en 1.1.3.
  Installateur : 84 108 427 octets ; SHA-256 identique au manifeste et au `.sha256` :
  `3081ac465b0810b99858b7e3cf07f58f9e9e0a41df8f8a8f35eb6412dfb79876`.
- Pipeline, AppId, destination Program Files, `PrivilegesRequired=admin` et
  lancement `runas` de 1.1.2 conservés. Garder 1.1.2 installé pour le test réel
  de mise à jour 1.1.2 → 1.1.3 ; ne pas lancer l'installateur pendant cette
  préparation. Aucune publication ni aucun push automatique.
- Installation 1.1.2 contrôlée avant/après : EXE dans Program Files inchangé
  octet pour octet. Aucun installateur exécuté. Aucun secret ajouté ;
  `git diff --check` réussi. L'avertissement Inno préexistant sur `userdocs`
  en mode administrateur reste inchangé. Le test interactif de mise à jour
  avec UAC reste à effectuer après cette préparation.

## Base conservée

Historique de l’audit initial : branche `feature/auto-update`, origin
`https://github.com/jeansittler/Physalix.git`, tag `v1.0.0` existant.
À cette date, le dépôt source était privé et son remote restait inchangé. Le dépôt public
`https://github.com/jeansittler/Physalix-releases` sert uniquement à distribuer
les installateurs et le manifeste, sans code source ni identifiants embarqués.
Entrée : `main.py` → `physalix.app.main` → `MainWindow`, interface PySide6.
PyInstaller utilise `Physalix.spec` en **onedir**, sans UPX, avec les ressources
Qt, les bibliothèques scientifiques et la correction ICU existantes.

La source de vérité reste **`physalix/_version.py`**. Elle alimente Qt, À propos,
le protocole de mise à jour, les métadonnées PE et, via le build, Inno Setup.
La version du format des projets est indépendante et reste inchangée.

`packaging/installer/Physalix.iss` conserve les paramètres d’installation de
`v1.0.0` et ajoute l’association `.physalix` :

- AppId : `{807A4F23-674E-4CD3-9B57-D66B7B819B72}` ; ne jamais le remplacer.
- `DefaultDirName={autopf}\Physalix`, `PrivilegesRequired=admin`.
- `ArchitecturesAllowed=x64compatible` et `ArchitecturesInstallIn64BitMode=x64compatible`.
- `UsePreviousAppDir=yes` et `UsePreviousTasks=yes`.
- `AppVersion`, `AppVerName`, `VersionInfoVersion` et le nom du fichier dépendent
  du paramètre `AppVersion` transmis par le build.
- Aucune suppression globale des fichiers. Une seule installation machine et
  son entrée de désinstallation sont réutilisées, y compris sur un autre disque.

Les projets/CSV restent aux emplacements choisis, les écritures projet sont
atomiques et les caches vidéo sont temporaires. Aucune préférence persistante
existante à migrer. Conserver les travaux dans Documents, hors Program Files.
Les fichiers de l'updater sont dans `%LOCALAPPDATA%\Physalix\updates` :
`state.json` (dernière tentative en secondes UTC), `check.lock`, et `updater.log`
(256 Kio, deux archives). Ils ne sont pas installés ou effacés par Inno Setup.

## Fonctionnement

La fenêtre s'ouvre avant le démarrage d'un timer de 2,5 secondes. Ensuite un
thread Python effectue le réseau et les écritures locales ; seuls les signaux Qt
mettent à jour l'interface. Les fenêtres de préparation d'un projet et les tests
ne démarrent pas la recherche automatique.

URL de production depuis la version 1.2.0, centralisée dans `physalix/updates.py` :

`https://github.com/jeansittler/Physalix/releases/latest/download/update.json`

Aucun appel à l'API REST GitHub, aucun token. HTTPS est requis, y compris sur
les redirections. Les redirections GitHub vers son stockage d'assets sont permises.
La comparaison utilise trois entiers, jamais l'ordre alphabétique.

Une tentative automatique au maximum toutes les 24 heures par profil Windows,
même après échec. Un verrou de fichier Windows protège les lancements simultanés.
Si l'état ne peut pas être écrit, la recherche automatique est omise ; la recherche
manuelle reste possible. Une horloge revenue en arrière ou un état corrompu sont
récupérés. Le bouton manuel contourne toujours le délai ; il est désactivé pendant
une opération déjà en cours.

Timeout réseau de 10 secondes par opération bloquante, avec une limite de durée
contrôlée entre les blocs de 30 secondes pour le manifeste et 30 minutes pour
l'installateur. Limites de taille : manifeste 1 Mio, notes 20 000 caractères,
installateur 2 Gio. Les erreurs automatiques restent silencieuses. Les erreurs
manuelles utilisent un message simple. Les journaux indiquent les versions,
étapes et types d'erreur, sans URL signée, notes, chemins de projets ou secrets.

Les notes sont du texte brut. `mandatory` est validé et stocké mais n'impose
aucune installation. « Plus tard » ferme simplement la proposition.

Le téléchargement annulable va dans un dossier aléatoire
`%TEMP%\Physalix-update-<version>-…\Physalix-Setup-<version>.exe`.
L'empreinte SHA-256 est calculée par blocs après le téléchargement et comparée avant
tout lancement. Un fichier incomplet, annulé ou de mauvaise empreinte est supprimé.
Après une fermeture forcée du processus, un reliquat temporaire peut subsister ;
il n'est jamais repris ou exécuté automatiquement.

Après validation, Physalix demande de sauvegarder les modifications éventuelles.
Annuler cette sauvegarde annule aussi l'installation. Depuis 1.1.2, le chargeur Inno
est lancé avec `ShellExecuteExW`, verbe `runas`, avec `/SP- /NORESTART`. Aucun `/DIR`, `/SILENT`
ou `/VERYSILENT` : le chemin précédent et l'assistant existant restent utilisés.
La recherche des DLL PyInstaller est réinitialisée pour ce processus externe.
Physalix ferme ensuite sa fenêtre et ses traitements vidéo proprement.

Windows demande le consentement UAC ou les identifiants d'un administrateur pour
un compte standard, selon la politique Windows. `SEE_MASK_NOASYNC` attend la fin
du lancement avant la fermeture ; `SEE_MASK_FLAG_NO_UI` supprime les erreurs du
Shell mais laisse l'UAC active. L'erreur Windows 1223 (`ERROR_CANCELLED`) affiche
« La mise à jour a été annulée. » et conserve le projet ouvert. Les autres erreurs
de lancement conservent également Physalix ouvert. Le PATH et la recherche des DLL
PyInstaller sont restaurés dans tous ces cas. Aucun état « installé » n'est écrit.
Après un lancement réussi, le fichier temporaire est laissé à l'installateur ; une
annulation ultérieure de son assistant nécessite de relancer Physalix normalement.

Le lanceur de 1.1.1 utilisait `Popen`/`CreateProcess`, sans demande explicite
d'élévation, et prenait la création du processus pour une réussite. Il ne pouvait
pas recevoir le refus UAC du chargeur. La correction embarquée en 1.1.2 ne modifie
pas rétroactivement le lanceur de 1.1.1 : le premier saut 1.1.1 → 1.1.2 conserve
donc l'ancien comportement côté application.

Limite Inno documentée : lorsque Setup est lancé explicitement avec `runas`, la
case finale « Lancer Physalix » peut hériter du compte et des droits administrateur
de Setup. Pour vérifier un lancement normal sous le compte standard, utiliser le
raccourci Windows après avoir quitté Setup. Le manifeste de Physalix reste
`asInvoker` ; aucun réglage n'impose son exécution en administrateur.

Références : [chargeur et UAC Inno](https://jrsoftware.org/is6help/topic_securitymeasures.htm),
[ShellExecuteExW et annulation](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-shellexecuteexw),
[verbe runas et options](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/ns-shellapi-shellexecuteinfow),
[paramètres Inno](https://jrsoftware.org/ishelp/topic_setupcmdline.htm),
[relance avec l'utilisateur d'origine](https://jrsoftware.org/ishelp/topic_runsection.htm),
[processus externes PyInstaller](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html#launching-external-programs-from-the-frozen-application).

## Préparation de 1.10.2

Le candidat local signé doit utiliser `scripts/build_release.ps1` avec
`-FtdiArchive`, le ZIP FTDI qualifié, CPython 3.12.10 x64, Inno Setup 6.7.3
et SignTool. Le pipeline vérifie le ZIP, supervise une suite complète autorisée,
reconstruit le bundle avec les métadonnées 1.10.2, contrôle la distribution et
utilise la signature Certum externe et les deux passes Inno pour les composants
FTDI. Le workflow GitHub sert aux builds non signés de développement.

La préparation des assets publics s'effectue localement après le build FTDI.
Passer l'instantané signé à `scripts/prepare_release.py --promote-ftdi`,
avec `--expected-sha256` relevé en sortie du build, `--sign-tool`,
`--source-dossier` et
`--artifacts` désignant un dossier neuf. Le script contrôle le rapport de tests,
les preuves de distribution, la signature horodatée des composants et le SHA-256
du candidat FTDI. Il copie les octets signés sous le nom public puis produit
`update.json` et le fichier SHA-256 dans ce dossier local.

Avant le tag et le téléversement, vérifier le dossier complet de sources
avec la commande suivante. Elle exige le SHA-256 de l'installateur, celui de
l'inventaire tiers du build et la couverture de chaque composant.

```powershell
python scripts/verify_release_sources.py <installateur> <third-party-inventory.json> <dossier.json>
```

Le dossier JSON contient `release`, `installer_sha256`,
`runtime_audit_sha256`, `unresolved` et `components` indexé par nom. Chaque
composant indique `provenance`, `obligations` et `files` avec `path`, `kind`
et `sha256`. Les fichiers sont relatifs au dossier. Joindre les notices
(`notice`), les sources (`source`) ou documenter une exemption applicable
(`source_exemption`), puis joindre les recettes et correctifs nécessaires.
Réutiliser les archives vérifiées par empreinte. Décrire dans les notes
publiques l'accès gratuit aux sources exactes, et vérifier cet accès avant
de promouvoir la release. Le contrôle automatique vérifie le dossier local.

Vérifier l'installateur signé sur un poste ou une VM de test avec un compte
utilisateur habituel. Sur un profil propre, vérifier le choix du dossier suivi
des conditions FTDI, l'option présélectionnée et le bouton « J'accepte ».
Revenir sur la page, choisir le refus et vérifier que le journal Inno indique
que la préparation FTDI est ignorée. Décocher le raccourci Bureau et vérifier
son absence sur ce profil. Vérifier que « Lancer Physalyx » est coché et que
Physalyx 1.10.2 s'ouvre. Un second parcours avec choix par défaut confirme la
création du raccourci et l'acceptation FTDI. Les pilotes déjà présents suffisent
pour ce parcours. La mise à jour réelle depuis 1.10.1 et la validation
matérielle Windows 10 x64 restent à planifier.

## Commandes de release

### Validation de la préparation 1.1.2

- Notes : « Amélioration du lancement des mises à jour nécessitant les droits administrateur. »
- Tests ciblés updater/UI : 33 réussis ; suite complète : 161 réussis.
- Appels Windows simulés : `runas`, chemin Unicode avec espaces, paramètres,
  refus UAC 1223, accès refusé, fichier disparu, fichier absent et dossier rejetés,
  restauration DLL/PATH après réussite, annulation et erreur.
- Tests UI : sauvegarde avant lancement, fermeture après réussite uniquement,
  annulation sans traceback avec possibilité de réessayer, hash invalide bloquant
  la chaîne téléchargement → lancement.
- Le test interactif UAC, notamment la saisie d'identifiants depuis un compte
  standard, reste à effectuer : les mocks vérifient le contrat Windows mais ne
  simulent ni le bureau sécurisé ni les stratégies de sécurité de la machine.
- Aucun installateur 1.1.2 exécuté ; conserver 1.1.1 pour le test réel de mise à
  jour. Aucune publication et aucun push dans cette préparation.

Prérequis et environnement verrouillé : [BUILD_WINDOWS.md](BUILD_WINDOWS.md).
Depuis la racine, modifier uniquement la version et le canal dans
`physalix/_version.py`, puis ajouter les notes de cette version à la source
canonique `physalix/ui/resources/release-notes.json`. La dernière version
documentée doit correspondre exactement à la version de l'application. Exemple
de build :

```powershell
Set-Location C:\Physalix
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1
```

Le build exécute à nouveau les tests, construit l'EXE, valide le bundle et son
lancement réel, signe `Physalix.exe`, compile Inno Setup en signant nativement
l'installateur et le désinstalleur, revérifie l'installateur, calcule ensuite le
SHA-256 définitif et génère **automatiquement** `artifacts/update.json`.
La release échoue si le certificat SimplySign, la signature ou l'horodatage RFC
3161 ne sont pas disponibles. Se connecter à SimplySign Desktop avant de lancer :

```powershell
Set-Location C:\Physalix
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1 -CertificateThumbprint '2ab2e1ce2e420168237ed606cf324ad2da45f809' -TimestampUrl 'http://time.certum.pl/' -SignTool 'C:\Program Files (x86)\Windows Kits\10\bin\10.0.28000.0\x64\signtool.exe'
```

Le script n'enregistre et ne contourne aucune authentification Certum. Les valeurs
sont également configurables comme décrit dans `BUILD_WINDOWS.md`. Le commutateur
`-AllowUnsigned` est uniquement destiné aux builds techniques explicitement non
publiables.
La génération vérifie aussi la version PE de l'installateur pour refuser un ancien
EXE simplement renommé. Elle utilise `pefile`, déjà dans l'environnement de build.
Aucune nouvelle dépendance d'application ou de build.

Résultat pour la version 1.2.0 :

- `artifacts/Physalix-Setup-1.2.0.exe` ;
- `artifacts/Physalix-Setup-1.2.0.exe.sha256` ;
- `artifacts/update.json` avec l'URL exacte
  `https://github.com/jeansittler/Physalix/releases/download/v1.2.0/Physalix-Setup-1.2.0.exe`.

Pour régénérer uniquement le manifeste après modification des notes ou signature
externe **définitive** de l'installateur :

```powershell
.\.venv\Scripts\python.exe .\scripts\prepare_release.py
# Autre dossier d'artefacts, si nécessaire :
.\.venv\Scripts\python.exe .\scripts\prepare_release.py --artifacts .\artifacts
```

Ne jamais modifier/signer l'EXE après ce calcul sans régénérer son manifeste.
Ne publier que les artefacts d'un build entièrement réussi. `artifacts` est ignoré
par Git : les fichiers de distribution sont des pièces jointes de la Release.

Après revue des changements et validation sur un autre PC :

```powershell
git diff --check
git diff
git status --short
# Sélectionner explicitement les fichiers modifiés du logiciel et de ses tests :
git add physalix scripts tests packaging README.md BUILD_WINDOWS.md RELEASE.md
git commit -m "Prepare Physalix 1.2.0"
git tag -a v1.2.0 -m "Physalix 1.2.0"
# Sauvegarde du code et du tag dans le dépôt principal, lorsque vous le décidez :
git push origin HEAD
git push origin v1.2.0
```

Dans **jeansittler/Physalix**, ouvrir GitHub → Releases → Draft a new release et
sélectionner le tag `v1.2.0`. Ajouter les notes, joindre **l'installateur et
`update.json`** (ainsi que `.sha256` si souhaité), puis publier comme version
stable/latest, sans cocher pre-release. L'URL `latest` doit alors servir ce
manifeste. Aucun script ne committe, ne tague ou ne publie.

**Les installations 1.0.0 n'ont pas d'updater** : leur première migration vers
la version actuelle nécessite le téléchargement et le lancement manuels de
l'installateur. L'updater pourra ensuite prendre en charge les versions suivantes.

## Essai local sans Release publique

Les tests automatisés utilisent des réponses simulées et n'exigent pas Internet :

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_update*.py" -v
```

Pour parcourir réellement la proposition, le téléchargement et l'installation,
après un build réussi, préparer un dossier local contenant les vrais artefacts :

```powershell
New-Item -ItemType Directory -Force .\artifacts\update-test | Out-Null
$testVersion = (& .\.venv\Scripts\python.exe -c 'from physalix import __version__; print(__version__)').Trim()
Copy-Item -LiteralPath ".\artifacts\Physalix-Setup-$testVersion.exe" -Destination .\artifacts\update-test
$testManifest = Get-Content .\artifacts\update.json -Raw | ConvertFrom-Json
$testManifest.installer_url = "http://127.0.0.1:8765/Physalix-Setup-$testVersion.exe"
$testJson = $testManifest | ConvertTo-Json
[IO.File]::WriteAllText('C:\Physalix\artifacts\update-test\update.json', $testJson, [Text.UTF8Encoding]::new($false))
.\.venv\Scripts\python.exe -m http.server 8765 --bind 127.0.0.1 --directory .\artifacts\update-test
```

Dans un second terminal, simuler une ancienne version **en mémoire uniquement** :

```powershell
Set-Location C:\Physalix
$env:PHYSALIX_UPDATE_MANIFEST_URL = 'http://127.0.0.1:8765/update.json'
.\.venv\Scripts\python.exe -c 'import physalix; physalix.__version__ = "1.0.0"; from physalix.app import main; raise SystemExit(main())'
Remove-Item Env:PHYSALIX_UPDATE_MANIFEST_URL
```

Le fichier version du projet et les tags ne changent pas. Le vrai installateur
actuel sera lancé si vous cliquez « Mettre à jour » et acceptez la sauvegarde.
Faire cet essai de préférence sur une machine de test. Fermer le serveur par Ctrl+C.
La substitution d'URL est ignorée par les EXE empaquetés, même si la variable
d'environnement existe ; HTTP n'est permis qu'en développement explicite et sur
loopback. Les vérifications de développement utilisent un état séparé dans
`updates/development`. Aucun réglage n'est exposé aux élèves.

Pour tester le rejet de fichier, modifier un caractère de `sha256` dans ce manifeste
local, puis utiliser le bouton manuel. Pour le réseau indisponible, arrêter le
serveur. Les timeouts et les JSON incomplets sont également couverts par les tests.

## Validation sur un deuxième PC

Sur Windows x64 sans Python, conserver l'installation 1.0.0 avec son chemin choisi,
un projet enregistré et un fichier témoin personnel. Installer la version actuelle
par-dessus : vérifier même dossier, une seule entrée Windows, raccourcis fonctionnels,
projet et fichier témoin conservés. Tester également un compte standard avec saisie
d'un autre compte administrateur à l'UAC et un chemin d'installation personnalisé.

Vérifier la case de relance, l'absence d'élévation du Physalix relancé, le refus UAC,
l'annulation de l'assistant, la sauvegarde/annulation d'un projet modifié et un fichier
vidéo ouvert. Pour l'updater empaqueté, le test réel de version supérieure se fera
avec la prochaine Release stable officielle. Tester aussi hors ligne et derrière
le proxy de l'établissement. Vérifier les téléchargements interrompus et SmartScreen.
La compilation et les mocks ne remplacent pas ces essais d'installation.

## Validation initiale — 10 septembre 2026, avant passage au dépôt public

Cette section conserve les résultats du premier build. Les artefacts actuels
après correction du dépôt de distribution sont décrits dans la section suivante.

- **151 tests réussis**, dont 27 nouveaux tests updater/release/Qt ; réponses
  réseau simulées, versions, JSON, champs, délais, empreintes, annulation,
  réactivité, sauvegarde et lancement simulé. Log : `artifacts/release-tests.log`.
- Build complet réussi : PyInstaller, contrôle de 683 fichiers (environ 295,2 Mio),
  imports updater/SSL présents, diagnostics scientifiques/Qt et lancement normal
  de l'EXE avec PATH limité à Windows, fermeture propre.
- Inno Setup 6.7.3 compilé : `Physalix-Setup-1.1.0.exe`, **84 100 365 octets**,
  métadonnées PE 1.1.0.0. `update.json` généré et empreinte revérifiée :
  `f8e361e34cce1cdf75f488c80d4af62dac4c6d4ad61bfebc7d7a818d049d36e9`.
- Test complémentaire sur un vrai serveur HTTP loopback : redirection, manifeste,
  téléchargement de 900 000 octets, bon hash accepté et mauvais hash rejeté.
  Aucun installateur exécuté lors de cet essai. Rapport : `artifacts/local-update-check.json`.
- Rendu des dialogues vérifié avec le plugin Qt Windows : `artifacts/about-dialog.png`
  et `artifacts/update-dialog.png`. Le mode hors écran seul ne rendait pas les polices
  Windows correctement, d'où cette vérification sur le vrai plugin.
- Le script Inno est identique à celui de `v1.0.0` (AppId, mode administrateur/x64,
  conservation du chemin). Ancien tag inchangé :
  `ed28c8994bf7ea99645b3496f2b72a7b35072ddc`. L'installateur 1.0.0 a conservé son hash
  `f1ed18fb0bc42bdbdeda6a25612364c783c84d39c84eb7f39f03fa134af12d6d`.
- `git diff` et `git status` revus, `git diff --check` sans erreur ; aucun secret
  détecté dans les ajouts. Les avertissements Git concernent la normalisation
  LF/CRLF existante. Aucun commit, tag, push ou publication effectué.
- Installateur **non signé** (aucun certificat fourni). Avertissement Inno
  préexistant sur `{userdocs}` en mode administrateur : il concerne ici les dossiers
  de travail des raccourcis/relance, pas une copie de données utilisateur ; tester
  avec un compte standard et d'autres identifiants UAC avant diffusion.
- L'installation réelle par-dessus 1.0.0 et l'UAC n'ont pas été exécutés dans cette
  préparation. Leur validation sur un autre PC reste à faire selon la liste ci-dessus.

## Validation après passage au dépôt public — 10 septembre 2026

- Version maintenue à **1.1.0**, remote source privé inchangé ; aucune publication.
- **28 tests updater réussis**, puis **152 tests** réussis dans le build complet.
- PyInstaller reconstruit, bundle et lancement Windows validés, compilation Inno
  réussie. Le code updater extrait du véritable EXE utilise bien le dépôt public ;
  l'override de développement fonctionne en source et reste ignoré en mode empaqueté.
- `artifacts/Physalix-Setup-1.1.0.exe` : **84 104 400 octets**.
- `artifacts/update.json` contient exclusivement l'URL d'installateur
  `https://github.com/jeansittler/Physalix-releases/releases/download/v1.1.0/Physalix-Setup-1.1.0.exe`.
- SHA-256 revérifié contre l'EXE et son fichier `.sha256` :
  `48d3b9bad0690bb05eef40d2e5d28ba8f68ffeb16b308697a4a9d7187316a434`.
- Aucune URL de Release du dépôt privé dans le manifeste, le code updater ou le
  générateur. Aucun secret ajouté, `git diff --check` sans erreur.
