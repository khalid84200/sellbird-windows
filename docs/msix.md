# Lodége Prospection pour Windows · MSIX x64

Le paquet TEST sert au contrôle local. Il reste non signé et ne vaut ni validation sur une installation réelle, ni certification Store. Le Setup Inno et les mises à jour directes ont leur propre circuit.

## Construction locale

Prévoir Windows x64, PowerShell 7, le Python du projet avec PyInstaller, Pillow, pywin32 et pefile. Utiliser les outils x64 [MakeAppx](https://learn.microsoft.com/en-us/windows/msix/package/create-app-package-with-makeappx-tool) et [MakePri](https://learn.microsoft.com/en-us/windows/uwp/app-resources/makepri-exe-command-options) du même SDK Windows. La préparation exige leurs signatures Microsoft valides. Placer les quatre fichiers Codex vérifiés par `scripts/windows_codex_assets.json` dans `build/codex-windows` comme pour le Setup Windows.

Depuis un dépôt propre, choisir des destinations neuves. Adapter le chemin du SDK à la version présente sur le PC.

```powershell
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$sdk = 'C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64'
$epoch = git log -1 --format=%ct
& $python -B packaging/msix/build_dist.py --output build/msix-input --epoch $epoch
if ($LASTEXITCODE) { throw 'Échec de PyInstaller' }
$options = @{
    PythonPath = $python
    DistDir = 'build/msix-input/dist/Sellbird'
    CollectToc = 'build/msix-input/work/sellbird/COLLECT-00.toc'
    MakeAppxPath = Join-Path $sdk 'makeappx.exe'
}
./scripts/build_windows_msix.ps1 @options -Mode Test -OutputDir build/msix-test
```

Le lanceur limite le chemin de recherche aux dépendances Python et Windows et fixe l’horodatage et la graine de hachage pour cette compilation seulement. Il évite de collecter des bibliothèques d’applications étrangères présentes dans le PATH. Pour comparer deux exécutions, garder le même commit, le même environnement et la même valeur de `--epoch`. Comparer l’ensemble des fichiers produits. Les métadonnées du conteneur MSIX peuvent différer.

## Identité et ressources

Le mode Test utilise `Lodege.LodegeProspection.TEST`, `CN=Lodege-Test-Unsigned` et le nom affiché « Lodége Prospection (TEST) ». Le fichier se termine par `-x64-TEST-unsigned.msix`. MakePri compile les descriptions françaises et anglaises dans `resources.pri`. Son rapport extrait doit indiquer les deux langues pour la bonne identité.

Le mode Store prend uniquement les valeurs relevées dans Partner Center. Le contrôle local vérifie le format et écarte les marqueurs de test. Seul Partner Center confirme l’attribution de ces valeurs. La génération n’envoie rien et ne signe aucun fichier. Après une première version, indiquer la dernière version soumise dans `PreviousMsixVersion` pour rejeter égalités et retours en arrière.

```powershell
# $identity contient les valeurs confirmées de Partner Center.
$options.PackageName = $identity.Name
$options.Publisher = $identity.Publisher
$options.PublisherDisplayName = $identity.PublisherDisplayName
$options.DisplayName = $identity.DisplayName
if ($identity.PreviousVersion) { $options.PreviousMsixVersion = $identity.PreviousVersion }
./scripts/build_windows_msix.ps1 @options -Mode Store -OutputDir build/msix-store
```

La version X.Y.Z de `installer/sellbird.iss` doit correspondre aux deux versions PE de l’exécutable x64. La conversion en `(X+1).Y.Z.0` garde une première composante positive et réserve la quatrième au Store. Ainsi 0.5.21 donne 1.5.21.0 et 1.0.0 donne 2.0.0.0. X est limité à 65534, Y et Z à 65535.

Le programme de bureau lance le tableau de bord sur la boucle locale, ouvre WebView2, accède au coffre Windows et peut utiliser des processus auxiliaires. Le manifeste déclare uniquement la capacité restreinte `runFullTrust` et l’entrée `Windows.FullTrustApplication`. Justifier ce choix lors de la certification.

## Contenu et rapports

- Utiliser le fichier COLLECT de la même compilation PyInstaller. Il fixe la liste de chemins attendus. Le contrôle interdit les fichiers absents ou supplémentaires, les liens, les profils, les bases et les exports usuels. Les tests Google GenAI, les deux fichiers de débogage ClrLoader et le composant Android de pywebview sont exclus de ce paquet Windows.
- Le modèle public `.env.example` et le fichier `sellbird.yaml` doivent correspondre à la copie de travail. Les quatre composants Codex sont comparés aux empreintes du projet. Utiliser une copie propre sans données privées. Le contrôle de la liste des fichiers ne certifie pas leur contenu.
- `prepare-report.json` détaille les ressources et exclusions. `component-inventory.json` et son CSV répertorient les exécutables et bibliothèques. Les correspondances avec les empreintes RECORD des distributions Python identifient les dépendances observées. Les indications de licence restent à confirmer pour la redistribution, y compris le moteur Google Antigravity, le chargeur PyInstaller incorporé et pywin32.
- `resources.xml` reprend les descriptions extraites de l’index. `unpack-verification.json` compare taille et SHA-256 de chaque fichier préparé avec l’extraction. Seuls `AppxBlockMap.xml` et `[Content_Types].xml` sont admis en supplément. `build-report.json` donne l’empreinte du paquet non signé, les versions des outils et celle du produit.

## Mises à jour et essais restants

L’appel Windows `GetCurrentPackageFullName` distingue le processus traditionnel d’un processus empaqueté. Une identité MSIX ou incertaine bloque le canal GitHub, y compris la consultation, le nettoyage du cache et le lancement d’un Setup. Seule une installation classique reconnue par Inno garde ce parcours. Une absence d’identité de package ne suffit pas à autoriser une mise à jour.

Sur une machine isolée et avec des profils fictifs, il reste à tester le MSIX installé, son évolution vers la version suivante, WebView2, la boucle locale, le coffre, le démarrage automatique, la coexistence des canaux et le verrouillage de la base. Sauvegarder avant toute reprise. Vérifier la restauration et la désinstallation avant d’autoriser la transition d’un profil. La certification et la diffusion nécessitent des décisions séparées.
