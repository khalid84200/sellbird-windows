# Lodége Prospection

## À chaque lot validé

1. Vérifier la racine Git, la branche, son suivi distant et les modifications locales. Récupérer les références distantes avant intégration. Préserver les changements des autres intervenants et isoler les travaux parallèles.
2. Développer et corriger. Si Gemini ou un autre intervenant a participé, relire son diff, reproduire les constats et intégrer uniquement les changements validés.
3. Compiler le périmètre modifié, lancer les tests ciblés et contrôler le parcours utilisateur concerné. Utiliser des données fictives et des profils isolés. Signaler les contrôles non exécutés.
4. Examiner les fichiers suivis et nouveaux, le diff indexé, les commits sortants et leur historique. Ajouter explicitement les chemins du lot. Vérifier `git diff --cached --check`.
5. Après validation, effectuer systématiquement un commit puis un push GitHub sur la branche de développement correspondante, sans attendre une nouvelle demande. Ne pas créer de commit vide. Si un commit validé existe déjà, vérifier son contenu et le pousser si nécessaire.
6. Relire la référence sur GitHub avec `git ls-remote`, actualiser le suivi et comparer les SHA complets. Vérifier que `git rev-list --left-right --count HEAD...@{upstream}` donne deux zéros et contrôler `git status`. En cas de divergence, préserver les deux historiques, réconcilier et retester avant le push. Ne jamais forcer un push.
7. Indiquer dans le compte rendu la version, les tests, le dépôt, la branche, le lien du commit et l’état de la synchronisation. En cas de blocage, préciser ce qui reste uniquement en local.

## Périmètre de la sauvegarde

Ne jamais versionner de fichiers de contacts, bases, exports, sauvegardes, pièces privées, profils, mots de passe, jetons, clés, fichiers de configuration réels, journaux, captures de recette, installateurs, caches ou sorties de compilation. Les exemples doivent être fictifs. Vérifier aussi les fichiers déjà suivis, que .gitignore ne protège pas.

## Publication

La sauvegarde du développement ne vaut pas autorisation de modifier `main`, de publier une version ou de déployer un service. Attendre une demande explicite pour la signature, les balises de version, les installateurs Windows, GitHub Releases, le Microsoft Store, la mise à jour du site ou le déploiement du serveur. Vérifier ensuite chaque canal demandé.

## Client Windows public

Le dépôt public est `khalid84200/lodege-prospection`. La branche de développement est `codex/prospection-integration`. Vérifier le propriétaire et l’URL de push avant tout envoi. Seuls le client et les éléments publiables nécessaires à sa construction et à sa validation ont leur place ici. Ne pas inclure le service central, ses tests internes, les outils d’exploitation ou l’historique de branches privées. Lors d’une intégration, reporter les modifications contrôlées du client sur l’historique public sans fusionner l’historique interne.
