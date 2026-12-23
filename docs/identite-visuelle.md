# Lodége Prospection · Identité visuelle

Une seule interface sert les deux thèmes. La structure et la typographie reprennent la famille Lodège GMAO. Standard associe le violet du logo à des surfaces lavande. Premium associe le paysage de cristal à un dégradé améthyste et rubis. Le tableau indigo reste plus sombre pour guider le regard vers les noms et les coordonnées. La marque affichée est **Lodége Prospection**. Utiliser le fichier fourni `sellbird/web/lodege_prospection_logo.png` en conservant son carré violet et son losange blanc. Ne lui appliquer ni masque ni recoloration. Conserver le nom et la forme du logo dans les deux thèmes. Les noms techniques Sellbird assurent la continuité des mises à jour et des données existantes.

## Thèmes et préférences

| Rôle | Standard · clair | Premium · sombre |
|---|---|---|
| Fond et surfaces | `#f6f4fc` et `#ffffff` | `#0b081c` et `#211739` |
| Texte et secondaire | `#302346` et `#615773` | `#faf8ff` et `#ded4f3` |
| Bouton principal | `#7052b8` et texte blanc | Dégradé `#b599ff`, `#f2c3ff`, `#e084ef` et texte `#200935` |
| Sélection | Violet et lavande | Dégradé `#6740b3`, `#562d93`, `#802d96` et texte blanc |
| Accent et texte associé | `#7052b8` et blanc | `#e2b6ff` et `#200b36` |
| Focus | Violet `#7052b8` | Lilas clair `#f4cdff` |

Modifier les rôles partagés dans `sellbird/web/identity.css`, chargé après les styles de structure. Dans les écrans, réutiliser `--surface`, `--fg`, `--fg2`, `--accent`, `--on`, `--sb-heading`, `--sb-focus` et les variables d’état. Éviter les couleurs écrites directement dans les composants. La feuille de base garde le repli pour les navigateurs sans prise en charge de `light-dark()`. Aucune dépendance à une installation Lodège ni à un serveur de polices. Poppins, graisses 400, 500 et 600, est fourni sous licence OFL avec les fichiers locaux.

Le sélecteur Affichage du menu et les boutons Apparence de Configuration partagent `setTheme` et la préférence locale `sellbird-theme`. Standard correspond à `light`, Premium à `dark`, Auto à `auto`. Les deux thèmes donnent accès aux mêmes fonctions sans différence de tarif. Préserver la préférence après mise à jour et le suivi du système en mode automatique.

## Finition Premium

La feuille `sellbird/web/premium.css` complète le thème sombre quand Premium est choisi ou quand Auto suit un système sombre. Sous Windows, Segoe UI sert au texte courant et aux commandes, avec Geist en repli et Poppins pour les titres et la marque. Utiliser des tailles de 14 à 15 px sur grand écran. Garder le texte et les boutons sans halo, flou ni changement de taille au clic. Afficher les écrans sans animation de flou ni décalage vertical. Garder un anneau de focus visible au clavier. Respecter les préférences de réduction des animations et de couleurs forcées.

Le panorama local `faille.png` se prolonge dans le menu. Les facettes et les lignes de `prisme.svg` orientent le regard vers Rechercher. Les fonds des champs et des fiches restent sombres. Le pictogramme `repere.svg` accompagne les états de recherche. Les initiales complètent le nom sur écran large et restent décoratives.

Au survol des boutons, un reflet oblique traverse la surface une seule fois en 620 ms. Le point lumineux suit ensuite le pointeur sur le fond de la commande. Le texte reste immobile et net. Le module local `sellbird/web/premium.js` actualise uniquement la position du reflet sur la cible survolée. Garder les contours et changements de couleur utilisables sans mouvement. Désactiver le suivi pour le tactile, les couleurs forcées, les animations réduites et le thème clair.

## Règles communes

- Même ordre des rubriques, titre, filtres, résultats et actions dans les deux thèmes. Garder les composants de navigation, les raccourcis, les badges et la commande de suspension. Le décor du bandeau utilise exclusivement l’espace libre.
- Titres de page autour de 24 px, texte courant 14 à 16 px, légendes 13 px. Conserver les espacements de 8, 12, 16 et 24 px, les commandes principales de 40 à 44 px et des panneaux sobres. Réduire les répétitions avant de réduire la taille du texte.
- Une action principale par zone. Garder les choix secondaires lisibles. Réserver les couleurs sémantiques aux états et les accompagner de texte. Afficher la source, le prix éventuel et la destination avant l’action.
- Utiliser les classes de boutons et champs existantes. Pour les listes de contacts, conserver les séparateurs discrets et le retour à la ligne des valeurs longues. Le menu est indépendant des résultats. Les vues étroites gardent un accès au thème dans le volet.
- Toute modification d’apparence conserve filtre, sélection, brouillon, rubrique et compte. Tester les deux thèmes et Auto, la navigation clavier, le français et l’anglais, les largeurs de 1 366, 1 093, 960 et 768 pixels et le texte à 200 %. Vérifier les dialogues et tableaux sur données fictives. Le rendu Windows natif et les essais d’accessibilité se contrôlent séparément.
