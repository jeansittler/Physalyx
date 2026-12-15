# Pilote FTDI CDM pour Physalyx

## Redistribution et consentement

La [page VCP de FTDI](https://ftdichip.com/drivers/vcp-drivers/) indique que
les pilotes peuvent être redistribués en conservant les informations de licence.
La [licence détaillée](https://ftdichip.com/driver-licence-terms-details/) § 1.3
autorise explicitement le vendeur ou distributeur d'un matériel contenant un
composant FTDI authentique à distribuer le pilote avec ce matériel. Le § 3.1
restreint les copies, modifications, incorporations et mises à disposition, sauf
autorisation expresse ou disposition légale applicable. Le § 3.1.6 impose de
conserver le copyright. Le [résumé FTDI](https://ftdichip.com/driver-licence-terms/)
indique que l'installation ou l'utilisation vaut acceptation.

FTDI-US Customer Support a donné son accord écrit le 8 décembre 2026, sans
formulaire supplémentaire. L'accord couvre la distribution du pilote original
VCP avec l'installateur Windows de Physalyx indépendamment du matériel, la
préparation ou installation hors connexion sous Windows 10 et 11 avec
consentement et droits appropriés, et la conservation des pilotes compatibles
sans remplacement forcé. Il reste soumis aux conditions de licence FTDI et
vise des composants FTDI authentiques. Les identifiants USB ne prouvent pas
l'authenticité. Le paquet propriétaire est séparé du code GPL, avec sa licence
et son copyright d'origine. Le manifeste lie cet accord au ZIP qualifié.
Un autre pilote, matériel, usage ou mode de diffusion substantiellement
différent nécessiterait une clarification distincte. La variante expérimentale
reste séparée de la publication officielle.

## Référence et contrôle local

Le ZIP Desktop 2.12.36.20 a été téléchargé manuellement depuis FTDI et contrôlé
localement après acceptation des conditions. Son SHA-256 calculé localement est
`e8ebf401d06994183694d78e5855ed5ab026bdfa8c3d4e4ccde09ec238a0eaf1`.
Aucune empreinte publiée par FTDI n'a été trouvée dans les sources consultées.

- Les deux INF déclarent `DriverVer=10/28/2024,2.12.36.20` et une section
  `NTamd64`. `ftdibus.inf` associe `USB\VID_0403&PID_6001` au service
  FTDIBUS, et `ftdiport.inf` associe `FTDIBUS\COMPORT&VID_0403&PID_6001`
  au service FTSER2K pour le port COM virtuel.
- SignTool `verify /kp` a validé `ftdibus.cat` et `ftdiport.cat` sur le poste
  de qualification. Les deux portent une signature SHA-256 de Microsoft Windows
  Hardware Compatibility Publisher et un horodatage RFC 3161. La vérification
  avec `/c` a confirmé l'appartenance de chaque INF et de son SYS amd64 au
  catalogue correspondant.
- Les conditions FTDI et les copyrights sont intégrés aux deux INF. La notice
  D2XX, avec copyright et exclusions de garantie, figure dans `ftd2xx.h`.
  Le ZIP ne contient aucun fichier de licence ou README séparé. Conserver les
  trois fichiers à l'identique.

Le CDM 2.12.36.4 est le témoin validé en TP. Le CDM Desktop 2.12.36.20 est
le candidat x64, car FTDI le liste WHQL pour Windows 10 et 11 et fournit un
paquet hors ligne. Les INF confirment 0403:6001. L'essai avec un FT232R réel
sur Windows 10 et 11 x64 reste en attente.
Inno accepte actuellement `x64compatible`,
ce qui inclut potentiellement Windows 11 ARM64 par émulation de l'application.
Un pilote noyau requiert l'architecture native. Évaluer séparément le paquet
2.12.36.20A sur Windows 11 ARM64 avant de l'activer. L'édition x86 du pilote
n'est pas une cible de l'installateur actuel.

Le [manifeste](ftdi-driver-reference.json) consigne les résultats de cette
qualification statique. Conserver tous les fichiers FTDI intacts et leurs
signatures d'origine.
Un SHA-256 calculé localement fixe les octets examinés sans attester seul
leur provenance. Le contrôle ci-dessous est en lecture seule et exige une
référence renseignée indépendamment du fichier à contrôler.

```powershell
Set-Location C:\Physalix
.\.venv\Scripts\python.exe .\scripts\verify_ftdi_archive.py 'C:\chemin\paquet-ftdi-officiel.zip'
```

## Variante Inno de validation locale

Lors de l'essai réel du 15 décembre 2026, le journal de validation a confirmé
le code 28 et l'absence de port FTDI après retrait des anciens packages.
`setupapi.dev.log` attribue l'import ultérieur des deux composants 2.12.36.20
à Windows Update, vers 18 h 16, depuis `SoftwareDistribution\\Download\\Install`.
Le retour du port COM ne valide donc pas la préparation hors ligne de l'ancien
installateur. Les essais suivants doivent rester hors connexion jusqu'au relevé
du résultat, en vérifiant aussi l'origine des packages dans les journaux.

Au deuxième essai, SetupAPI confirme à 18 h 43 l'exécution de
`pnputil /add-driver` pour les deux INF, sans `/install`. Les deux commandes
ont réussi à enregistrer les packages. Le balayage ciblé a aussi renvoyé 0,
mais le nœud USB `0403:6001` est resté en code 28, sans INF associé ni enfant
COM fonctionnel. La réussite du balayage ne confirmait donc aucune association.

`scripts/build_release.ps1` accepte une entrée explicite `-FtdiArchive`. L'option
est omise par défaut. Le garde vérifie que l'accord écrit consigné au manifeste
correspond à l'empreinte du paquet sélectionné avant d'autoriser la préparation.
Après autorisation d'un build, la variante signée est isolée dans
`artifacts/ftdi-validation` sous un nom distinct et ne génère pas d'`update.json`.
La variante utilise la signature externe Certum en deux passes via
`ExternalSignedUninstallerDir`. Le runtime temporaire de l'assistant et le
runtime/désinstalleur de l'installateur principal sont signés avant la seconde
compilation. Les exécutables assemblés sont ensuite signés et vérifiés.
L'empreinte HKLM est celle de l'assistant après signature.

Pour r2 seulement, `-ResumeValidatedFtdi` recontrôle le journal complet, les
sources de l'instantané, l'inventaire SHA-256 du bundle et les rapports de
distribution et de démarrage avant de reprendre au packaging. Le parcours
standard de signature et de publication reste séparé.

La préparation vérifie le ZIP local, les catalogues et les membres qualifiés,
puis génère les empreintes des fichiers embarqués, y compris le script de préchargement.
La compilation crée d'abord un assistant FTDI autonome signé, ensuite inclus
dans la variante. L'assistant Inno contrôle les empreintes des fichiers réellement
utilisés dans le répertoire temporaire protégé de son processus élevé (Inno 6.5
minimum). Les fichiers signés FTDI et leurs notices sont repris à l'identique.
Sous Windows x64 natif, l'installateur principal présente une seule page
commune de licence après le choix du dossier. Elle affiche les conditions FTDI
et la GPL. L'installation du pilote est présélectionnée. Le bouton « J’accepte »
valide explicitement les conditions FTDI. Le refus reste visible sur la même page.
Après acceptation, l'installateur réutilise ses droits d'administrateur
pour préparer les deux couches avant la dernière page, sans ouvrir l'assistant
de réparation et sans autre demande UAC. Le mode silencieux ignore le
préchargement faute de consentement interactif. La variante sans FTDI ne
fournit pas cet assistant.

Le script inventorie le magasin via DISM avant toute écriture. Pour chaque couche,
il recherche un modèle amd64 déclarant l'identifiant exact et conserve tout paquet
correspondant déjà présent, quelle que soit sa version. Cette reconnaissance par
INF demande une validation réelle sur les paquets OEM et les cibles de build
Windows spécifiques. Si l'inventaire échoue, l'opération s'arrête. Les couches
manquantes sont préchargées avec `pnputil /add-driver`, bus puis port, même sans
Nano connecté. Pour un nœud présent en erreur 28, l'installateur appelle
`DiInstallDevice` sur l'instance identifiée, avec le meilleur pilote selon
Windows. Il vérifie d'abord le bus, puis son enfant rattaché et le port COM.
Le délai de vérification est borné. Si le bus vient d'être configuré mais
que l'enfant n'apparaît pas, un seul balayage ciblé du bus est tenté.
La commande `/add-driver /install` n'est pas utilisée : elle peut agir sur
plusieurs périphériques correspondant au package. Le journal Inno reprend les résultats des deux
couches et indique un échec partiel ou un éventuel redémarrage. La désinstallation
de Physalyx conserve le magasin de pilotes. Après ajout, l'inventaire est
relu pour confirmer les deux couches. Un échec du contrôle est signalé, même
si PnPUtil a renvoyé un succès. Le préchargement sans périphérique est distingué
d'une association réussie. Un échec d'association explique que Windows n'a
pas pu configurer l'appareil et renvoie vers le diagnostic Physalyx.
[Documentation Microsoft PnPUtil](https://learn.microsoft.com/fr-fr/windows-hardware/drivers/devtest/pnputil-command-syntax).

Premier essai après feu vert explicite de compilation : valider
les variantes standard et FTDI avec Inno 6.5 ou ultérieur et SignTool du SDK Windows,
puis tester sur des VM Windows 10 et 11 x64 avec Nano authentique. Tester le
branchement initial, le rebranchement, le pilote existant, le mode silencieux,
le refus UAC et une politique PowerShell bloquante. `RemoteSigned` s'applique
uniquement au processus PowerShell enfant après le contrôle d'intégrité d'Inno.
Une stratégie de groupe peut toujours bloquer le script, auquel cas le composant
échoue sans interrompre l'installation principale. Vérifier le retour du COM, le handshake, les journaux et la
conservation des pilotes après désinstallation. Le code ARM64 ignore la variante
du pilote x64.

Le diagnostic partagé conserve l'assistant signé comme solution de secours.
Il propose « Installer le pilote FTDI » uniquement lorsqu'un
nœud compatible est en erreur 28 et que l'assistant local est enregistré. Il lit
le chemin et l'empreinte inscrits par Setup sous HKLM 64 bits. Il ouvre le fichier
et ses dossiers parents sans partage d'écriture ou de suppression, rejette les
points de réanalyse, contrôle le SHA-256 depuis le fichier ouvert, puis maintient
les verrous pendant l'exécution élevée. L'assistant effectue lui-même le contrôle
des fichiers du pilote avant de lancer le script. Physalyx reste sans élévation,
gère le refus UAC et rafraîchit les ports hors de l'opération privilégiée.
Sans assistant local, le diagnostic propose le lien officiel.

Le 15 décembre 2026, l'installateur expérimental r4 signé a été validé sur le
PC fixe hors connexion. Le FT232R en code 28 est resté branché pendant
l'installation. SetupAPI confirme le préchargement local de FTDI 2.12.36.20,
l'association ciblée du bus puis celle du port, déclenchée par Windows.
Les deux nœuds ont atteint le code 0, COM3 est apparu et le spectrophotomètre a
fonctionné. La couverture matérielle sur d'autres configurations reste à établir.

Mesures du journal Inno `setup-auto-20261215-193352.log` et de
`C:\Windows\INF\setupapi.dev.log` :

| Intervalle | Durée |
|---|---:|
| Fin de l'installation principale → premier ajout | 22,791 s |
| Enregistrement de `ftdibus.inf` | 0,282 s |
| Intervalle entre les deux ajouts | 0,051 s |
| Enregistrement de `ftdiport.inf` | 0,205 s |
| Fin du deuxième ajout → début de l'association USB | 21,542 s |
| Association USB | 1,647 s |
| Association COM, démarrée dans la même milliseconde que la fin de l'association USB | 0,207 s |
| Fin de l'association COM → résultat Inno | 1,167 s |
| Phase totale | 47,892 s |

Les deux grands intervalles contiennent chacun un inventaire DISM complet.
Le premier inclut aussi le démarrage PowerShell et les contrôles d'intégrité
et de permissions. Le deuxième inclut le chargement des outils PnP, la première
interrogation et l'initialisation de l'API d'association. Le journal de r4
retranscrit les messages FTDI en fin de processus. Les durées propres à ces
opérations et l'instant de création de l'enfant COM restent donc indéterminés.
Le journal ne rapporte aucun balayage ciblé ni appel explicite d'association COM.

Le packaging optimisé filtre les INF Windows publiés puis fait confirmer leur
présence dans le magasin par SetupAPI avant de vérifier la classe et le modèle
x64. Après un ajout, la seconde interrogation continue à confirmer les deux
couches. Si les deux existent déjà, aucun ajout ni second inventaire n'est
effectué. Après association ou redétection, une sonde immédiate précède toute
attente. Les repères horodatés du script et d'Inno permettent de mesurer ces
étapes séparément au prochain essai. Sur le PC fixe, le nouvel inventaire
isolé a retrouvé les deux couches en 1,32 s, compilation du pont C# comprise,
en lecture seule. La durée du parcours complet reste à mesurer après une
compilation autorisée.

Les deux essais de l'installateur optimisé se sont arrêtés au code 12 avant
le premier appel SetupAPI. Le chargement automatique des modules était
désactivé et `Add-Type` était appelé avant l'import du module Utility.
Le script importe maintenant le module système après contrôle de ses
permissions et reprend l'inventaire DISM de r4 si le chemin rapide échoue
ou si l'une des deux couches manque. Le test Windows PowerShell 5.1 x64
élevé a reproduit l'erreur initiale puis confirmé les deux couches déjà
présentes par les deux chemins, en lecture seule.

Les deux essais de l'installateur optimisé corrigé ont réussi le 15 décembre 2026.
Avec les pilotes présents, la phase FTDI a duré 1 939 ms. Les pilotes ont été
conservés et COM3 est resté opérationnel. En première installation hors connexion,
la phase a duré 26 613 ms, soit 21 279 ms de moins que r4. Le retour vers DISM
a fonctionné. Les deux couches 2.12.36.20 ont été associées automatiquement,
avec un code Windows 0 pour chacune et COM3 opérationnel, sans rebranchement
supplémentaire.

### Validation de la réparation de secours

1. Sur un Windows x64 de test hors connexion sans pilote compatible, installer
   la variante FTDI signée en choisissant « Continuer sans installer le pilote USB ».
2. Brancher le spectrophotomètre. Confirmer le code Windows 28 et l'absence de COM,
   puis ouvrir le diagnostic USB dans Physalyx et cliquer sur « Installer le pilote
   FTDI ». Accepter l'UAC et les conditions du pilote. Laisser l'appareil branché.
3. Vérifier le retour automatique du port dans Physalyx, les deux nœuds en code 0
   et une acquisition réelle. Conserver les journaux de diagnostic et SetupAPI.
   Si l'appareil est déjà fonctionnel sur le poste, utiliser un environnement de
   test distinct avec accès au spectrophotomètre pour éviter de retirer ses pilotes.

Ce parcours de secours a réussi le 15 décembre 2026 sur le PC fixe Windows 11
x64 hors connexion. Le nœud FT232R est passé du code 28 au code 0, les deux couches
2.12.36.20 ont été installées et COM3 est revenu. Le journal de l'assistant
`reparation-Inno-20261215-224422.log` mesure 26,947 s entre le début de la phase
et son résultat 0. La validation matérielle sous Windows 10 x64 reste ouverte.


La prochaine release publique doit utiliser la variante avec FTDI automatique.
La génération de manifeste public en ligne de commande est bloquée jusqu'à
validation matérielle et activation explicite de ce parcours de publication.
La compilation sans FTDI reste disponible pour le développement et ne génère
pas de manifeste de mise à jour. Aucun nouveau build n'a été exécuté pour
la modification du parcours ci-dessus.

Le parcours privilégié lance le PowerShell Windows x64 par chemin absolu,
sans profil, avec un bloc d'environnement reconstruit avant le démarrage.
Le chargement automatique des modules est désactivé. Les modules système et
leurs dépendances sont pris dans les dossiers Windows protégés. Le script
refuse les points de réanalyse et les droits d'écriture non approuvés sur
le dossier temporaire Inno et son contenu. Inno verrouille le script avant
le contrôle des empreintes et le garde ouvert en lecture seule jusqu'au retour.
Les ACL réellement produites par Inno devront être confirmées sur les VM.
