# Ma base de prospection sous Windows

Depuis **Aujourd’hui**, choisissez **Ma base de prospection**. L’onglet **Ma base** est aussi le premier écran de **Prospection** à la première visite. Les autres fonctions de Sellbird restent accessibles dans la même barre.

## Chercher et compléter

Dans **Ma base**, **Rechercher des prospects** et **Contacts**, cliquez dans le champ du poste puis tapez les premières lettres. Par exemple, « resp » propose **Responsable maintenance**, **Responsable technique** et d’autres intitulés. La liste associe des suggestions courantes à des postes déjà enregistrés dans votre annuaire local. Une suggestion peut ne correspondre à aucune fiche dans la zone choisie.

Cliquez sur une proposition ou utilisez les flèches puis Entrée. Pour ajouter un autre poste, tapez un point-virgule suivi des premières lettres du deuxième poste. Échap ferme la liste et conserve le texte libre.

Choisissez le thème dans **Configuration → Apparence**. Le choix automatique suit le système. Les suggestions reprennent les couleurs du thème actif.

Le Maroc est sélectionné au départ. Choisissez **Tous les pays** pour voir aussi les fiches étrangères et celles dont le pays manque. Les compteurs portent sur les résultats filtrés. Le nombre d’entreprises correspond aux noms distincts après normalisation des accents et de la casse. Il ne s’agit pas d’un décompte juridique par ICE.

- Combinez le pays, le poste, la ville, le secteur et l’historique. Séparez plusieurs choix d’un même filtre par un point-virgule.
- Essayez « responsable maintenance » pour trouver aussi « Maintenance Manager ». Quelques équivalences usuelles sont reconnues. Une ville ou un secteur absent ne peut pas être déduit du domaine.
- Ouvrez une fiche pour consulter l’origine, le dernier envoi, le statut, la dernière réponse disponible et les notes. **Enregistrer la fiche** protège les champs que vous corrigez contre les imports suivants.
- **Exporter les résultats** produit un CSV de toutes les pages filtrées, y compris les notes et les réponses. Conservez-le dans un emplacement privé. Les liens LinkedIn et les sites ne sont ouverts que sur demande.

## Ajouter des données

**Importer un CSV** propose un modèle et un aperçu avant confirmation. Le format des exports « contacted-leads » est aussi reconnu. Le fichier doit comporter une ligne d’en-têtes, séparée par des virgules, des points-virgules ou des tabulations. Privilégiez UTF-8. La limite est de 8 Mo et 20 000 lignes par fichier, retours à la ligne inclus. Utilisez MA ou Maroc dans la colonne Pays. Utilisez des dates ISO comme 2026-10-23.

Pour alimenter la base automatiquement, copiez uniquement les fichiers que vous souhaitez intégrer dans le dossier indiqué par **Importer un CSV → Copier le chemin**. Le dossier Windows par défaut est `%APPDATA%\sellbird\data\imports-annuaire`. Sellbird lit les CSV au démarrage du tableau de bord puis toutes les minutes pendant son fonctionnement, même depuis un autre écran. Les fichiers déposés sont importés **sans confirmation** dès que leur dernière modification remonte à cinq secondes au moins. Un fichier identique est reconnu par son empreinte. Vous pouvez ensuite l’archiver ailleurs. Cette fonction ne consulte ni les autres dossiers ni Internet.

## Contrôles automatiques

Dépliez **Mise à jour automatique** pour connaître l’heure du dernier contrôle, les changements et les erreurs éventuelles. Utilisez **Contrôler maintenant** pour relire le dossier. Quitter complètement Sellbird suspend les contrôles jusqu’au prochain démarrage.

Les exports Apollo sont reconnus directement. Le filtre **Qualité des données** distingue les adresses absentes, estimées ou déclarées vérifiées dans le fichier. La date affichée pour l’e-mail provient de la source. Sellbird ne teste pas la boîte aux lettres. La ville de l’entreprise et son standard sont conservés séparément de la ville et du numéro direct de la personne. Le filtre Ville concerne la personne. Un domaine d’e-mail différent du site est signalé sur la fiche, sans réécrire l’adresse.

Le contrôle harmonise les espaces, les codes pays, certaines graphies de villes et les numéros marocains de format reconnu. Une fiche peut recevoir le secteur d’autres fiches qui portent exactement le même nom d’entreprise normalisé, le même domaine et le même pays. Un secteur déduit est signalé et retiré si les sources divergent. Aucune ville personnelle ni adresse e-mail n’est déduite.

- Une personne est rapprochée par son adresse e-mail ou son profil LinkedIn. Une fiche d’entreprise dépourvue des deux est rapprochée par nom, pays et ville. Les homonymes et les changements simultanés d’identifiants demandent une vérification humaine.
- Les données incompatibles sur les deux identifiants sont écartées et comptées. Une ligne invalide annule le fichier entier. Corrigez le fichier avant de le soumettre à nouveau.
- Les imports complètent les valeurs manquantes. Pour classer les versions d’une fiche, renseignez **Date de relevé** au format ISO. À défaut, Sellbird utilise la date de modification du fichier si elle est disponible. Évitez de réenregistrer un ancien export avec la date du jour. Les dates d’envoi et de vérification des adresses sont comparées séparément. Le compteur d’envois conserve le maximum connu. Les réponses, désinscriptions, rebonds et demandes de ne pas appeler sont conservés.
- Une adresse importée ne bénéficie d’aucune garantie de délivrabilité. Cet annuaire n’inscrit personne à une campagne et ne modifie ni les contacts ni la liste d’opposition du moteur d’envoi. Avant toute autre utilisation, contrôlez les oppositions et le contexte des échanges.

## Sauvegarde

Avec Sellbird fermé, copiez `%APPDATA%\sellbird\data\annuaire.sqlite3` vers un emplacement privé. Ce fichier contient l’annuaire, les champs protégés et le journal des imports. Il reste sur le PC lors d’une mise à jour du programme. Le CSV filtré sert au partage sélectif et ne contient pas tout l’état interne. La base locale n’est pas chiffrée par Sellbird. Protégez votre session Windows et vos sauvegardes.
