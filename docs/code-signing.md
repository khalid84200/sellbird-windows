# Code signing policy

**Préparation en cours.** Le candidat local 0.5.21 est non signé. Aucune version ne doit être présentée comme signée sur la seule base d’une empreinte SHA-256 ou de cette page. Les notes de chaque version devront indiquer son statut réel. Aucun certificat de production n’est annoncé.

**Status.** The local 0.5.21 test installer is unsigned. This policy is a draft. A file checksum alone does not authenticate a publisher.

## Contrôle local

Pour un téléchargement direct, vérifier la provenance du fichier et comparer son empreinte avec celle de la version attendue. Sous Windows, ouvrir les propriétés du fichier puis l’onglet **Signatures numériques** lorsqu’il est présent. Examiner le nom du signataire et les détails de la signature. En cas de différence, interrompre l’installation.

Depuis le dépôt avec PowerShell 7 sous Windows, cette commande lit le fichier sans l’exécuter.

```powershell
./scripts/verify_windows_signature.ps1 -Path "$HOME/Downloads/Lodege-Prospection-Setup-0.5.21.exe" -Version 0.5.21 -InspectOnly
```

Le mode d’inspection renseigne `Status` et `FileSha256`. Il laisse toujours `SignatureVerified` à faux. Une signature valide peut encore s’accompagner d’un avertissement de réputation [SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options).

## Conditions proposées pour la première version signée

1. Publier les responsables du code, des revues et de l’approbation des signatures. Protéger les accès par authentification multifacteur. Faire approuver chaque demande par une personne habilitée.
2. Documenter les composants distribués, les licences, les changements effectués à l’installation et la désinstallation. Publier les règles de confidentialité et les liens des services concernés. Distinguer import et recherche sur le PC des fonctions réseau telles que mises à jour, catalogue, sources de prospection, messagerie et IA. Vérifier les réglages et possibilités de désactivation à l’installation.
3. Construire depuis le commit validé. Contrôler d’abord la signature de `Lodége Prospection.exe`, puis compiler et vérifier l’installateur final. Préserver les signatures des composants tiers. Publier l’identité approuvée et la procédure de renouvellement du certificat.
4. Avec une empreinte de certificat obtenue indépendamment du fichier à vérifier, exécuter les deux contrôles ci-dessous. Le script vérifie les métadonnées, la validité Authenticode selon Windows, la présence du certificat d’horodatage et l’empreinte SHA-256 du certificat signataire. Les variables proviennent du dossier de livraison et de la configuration approuvée.

```powershell
./scripts/verify_windows_signature.ps1 -Kind Application -Path $application -Version $version -ExpectedSignerSha256 $certificateSha256
./scripts/verify_windows_signature.ps1 -Kind Setup -Path $installer -Version $version -ExpectedSignerSha256 $certificateSha256
```

5. Refaire les essais d’installation, de mise à niveau et de redémarrage avec le Setup signé. Comparer le SHA-256 de ce même fichier à chaque étape jusqu’au téléchargement. Le nom historique éventuel doit désigner une copie identique du Setup déjà vérifié.

Le paquet MSIX diffusé par le Microsoft Store suit le [circuit de certification Microsoft](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options). Ce contrôle des exécutables concerne exclusivement le canal direct.
