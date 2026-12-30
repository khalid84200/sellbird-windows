/* Sellbird Windows Edition — lightweight FR / EN i18n runtime.
 *
 * Localizes the dashboard chrome. Templates mark generated and user content
 * with data-no-i18n so the display remains faithful to the source.
 */
(function () {
  'use strict';

  const STORAGE_KEY = 'sellbird_lang';

  const FR = {
    // Built-in signals. Match exact source text to preserve custom descriptions.
    "Search rank position": "Position dans les résultats de recherche",
    "Where the business ranks organically for a '<service> <city>' search (the search phrase is stored with it). The most useful prospecting signal there is: positions 11-30 are the sweet spot. Visible enough to be trying, not winning yet. Top 10 are already winning (harder sell); 31+ are cheaper but less motivated. Rank depends on where the searcher stands: this is the view from the city centre.": "Indique à quelle place apparaît le site pour une recherche associant un service et une ville, hors publicité.",
    "~$0.006 per search at depth 30 (paid SERP API, Live endpoint)": "Environ 0,006 $ par recherche de 30 résultats",
    "In the Google local 3-pack": "Parmi les trois premiers résultats locaux de Google",
    "Holds one of the three map slots above the organic results for a '<service> <city>' search (value = slot 1-3; ads excluded). These businesses are already winning local search. Exclude them to find the ones who aren't, or target them with something else.": "Indique si l’entreprise apparaît dans les trois résultats de la carte, hors annonces.",
    "included in the organic rank search above": "Inclus dans la recherche de position",
    "Google Maps rank position": "Position sur Google Maps",
    "Where the business appears in Google Maps for a '<service> <city>' search from the city centre (the search phrase is stored with it). Outside the top 3 on the map means outside the local pack most searchers see. Also finds businesses with no website at all.": "Indique le rang de l’entreprise sur la carte pour la recherche effectuée.",
    "~$0.002 per Maps search of up to 100 results (paid SERP API)": "Environ 0,002 $ par recherche Maps de 100 résultats maximum",
    "Discovered via search": "Entreprise trouvée par recherche",
    "The business appeared in a target-market search. This is how Sellbird found it at all.": "L’entreprise apparaît dans les résultats d’une recherche correspondant à votre cible.",
    "included in the search above": "Inclus dans la recherche",
    "No website at all": "Aucun site web indiqué",
    "The business has a listing and a phone number but no site. If you sell websites this is the highest-intent signal that exists. And it is a filter you can query for directly, not something you infer.": "La fiche de l’entreprise ne mentionne pas de site web.",
    "included in the business listing lookup": "Inclus dans la consultation de la fiche",
    "Unclaimed Google listing": "Fiche Google non revendiquée",
    "Nobody has claimed their Google Business Profile, so they are not managing how they show up locally. Strong signal for anyone selling local marketing.": "L’entreprise ne semble pas avoir pris en main sa fiche Google.",
    "Review rating": "Note des clients",
    "Their average star rating. Useful in both directions: a low rating is a reputation problem to solve, a high one with few reviews is proof they are good but invisible.": "Repérez les entreprises selon la note moyenne donnée par leurs clients.",
    "Number of reviews": "Nombre d’avis",
    "How many reviews they have. A rough proxy for size and for how much attention they pay to their online presence.": "Comparez les entreprises selon le nombre d’avis reçus.",
    "Has a marketing/web agency": "Agence web ou marketing identifiée",
    "An agency credited in the site footer ('Website by X'). High-value: it tells you who you're displacing, and every detection builds a roster you can target as a whole book of business. Only recorded when the credit wording is explicit. A wrong incumbent is worse than none.": "Le site mentionne une agence qui intervient déjà pour cette entreprise.",
    "free (homepage HTML)": "Gratuit · page d’accueil",
    "Running Google Ads": "Publicité Google",
    "Google Ads tag on the site. They are spending on acquisition TODAY. Strong budget signal.": "Des indices sur le site suggèrent que l’entreprise utilise Google Ads.",
    "Running Meta/Facebook Ads": "Publicité Meta",
    "Meta Pixel on the site. Actively spending on paid social.": "Des indices sur le site suggèrent que l’entreprise utilise les publicités Facebook ou Meta.",
    "Website platform / tools": "Outils utilisés par le site",
    "What the site is built on and which tools it runs (WordPress, Shopify, HubSpot, chat widgets, booking tools).": "Identifiez les plateformes et logiciels utilisés pour le site web.",
    "Missing structured data": "Données structurées absentes",
    "No JSON-LD schema markup. A concrete, checkable SEO gap you can name in an email.": "La page ne fournit pas les balises qui aident les moteurs de recherche à comprendre son contenu.",
    "No online booking/scheduling": "Pas de réservation en ligne détectée",
    "No booking or scheduling widget detected. Leads have to phone in, so after-hours demand is lost.": "Aucun outil de réservation ou de prise de rendez-vous n’a été repéré sur la page.",
    "Site size": "Taille du site",
    "Page count from sitemap.xml. A very thin site suggests little investment; a large stale one suggests neglect.": "Estimez le nombre de pages à partir du plan du site.",
    "free (sitemap.xml)": "Gratuit · plan du site",
    "Content gone stale": "Contenu peu récent",
    "No new content in a long time. Content marketing started and abandoned.": "Repérez les sites dont le contenu semble ne plus être actualisé.",
    "Blocks AI crawlers": "Accès des robots IA restreint",
    "robots.txt blocks AI crawlers. They'll be invisible in AI search answers.": "Les règles du site interdisent l’accès à certains robots d’intelligence artificielle.",
    "free (robots.txt)": "Gratuit · règles du site",
    "Backed by Y Combinator": "Soutien de Y Combinator",
    "The company says on its own site that it's YC-backed (a batch like W24, a YC badge, or a link to its YC page). Pairs with the YC-startups discovery preset and the startup-founder writing playbook.": "Le site indique que cette entreprise a bénéficié du soutien de Y Combinator.",
    "Went through an accelerator": "Participation à un accélérateur",
    "The company says on its own site that an accelerator backed it: Techstars, 500 Global, Antler, Entrepreneur First, South Park Commons, Neo, AI Grant, a16z speedrun, Pioneer or Plug and Play, with the cohort when stated. YC is YC_BACKED. Pairs with the accelerator discovery preset and the startup-founder writing playbook.": "Le site mentionne un programme d’accompagnement de jeunes entreprises.",
    "free (homepage and About page)": "Gratuit · pages de présentation",
    "Announced a funding round": "Levée de fonds annoncée",
    "The company announces its own raise on its site (\"we raised\", \"Acme raises $12M Series A\"): round, amount and date when stated. Raises over 18 months old aren't written to as news. Pairs with the recently-funded discovery preset.": "L’entreprise a communiqué sur un financement reçu.",
    "free (homepage, About, press page)": "Gratuit · présentation et presse",
    "Hiring for a relevant role": "Recrutement ciblé",
    "An open role that implies they're buying in your category right now: one of your hiring_signals roles (or ICP titles) on the Greenhouse, Lever, Ashby or Workable board their site links to, with department, location and posting date, or a role listed on their careers page.": "Un poste en lien avec votre cible figure parmi les recrutements de l’entreprise.",
    "free (careers page or public job-board feed)": "Gratuit · page de recrutement",
    "Open roles on their job board": "Postes ouverts",
    "How many roles are open on the Greenhouse, Lever, Ashby or Workable board their site links to. A growing team is a budget signal; zero is a quiet one.": "Indique le nombre de postes publiés par l’entreprise.",
    "free (public job-board feed, one request)": "Gratuit · offres publiées",
    "Named contact found": "Contact identifié",
    "A named person scraped from the team/about page, with their title.": "Une personne est nommée sur le site de l’entreprise.",
    "free (team page)": "Gratuit · page de l’équipe",
    "Decision-maker title": "Fonction du décideur",
    "Title matches an owner/decision-maker pattern (Owner, President, Practice Manager, Marketing Director).": "Indique le poste de la personne susceptible de prendre une décision.",
    "Confirmed in a public registry": "Présence dans un registre public",
    "The person was confirmed in an authoritative public registry (licensing board, professional registry). Also filters out scraping artifacts. A name that matches nothing usually wasn't a person.": "Les informations de l’entreprise ont été recoupées avec un registre public.",
    "free (public registry API)": "Gratuit · registre public",
    "Likely the owner": "Propriétaire probable",
    "The company's own website says this person owns or founded it: an Owner/Founder/President title, a sentence like 'owned and operated by' or a schema.org founder. Former, retired and late owners don't count. The evidence is kept with the fact.": "Le site donne des indices sur l’identité du propriétaire. Cette information reste à confirmer.",
    "free (company website)": "Gratuit · site de l’entreprise",
    "Company email pattern": "Format des adresses e-mail",
    "The domain's address format (first.last@, flast@). One real address cracks the whole company.": "Repérez la structure habituelle des adresses professionnelles de cette entreprise.",
    "free, or ~1 lookup credit": "Gratuit ou environ un crédit de recherche",
    "Email deliverability": "Validité de l’adresse e-mail",
    "Whether the address is verified, catch-all/risky, an unverified guess, or invalid.": "Indique le résultat du contrôle de l’adresse, sans garantir la réception du message.",
    "1 verification credit (free tiers available)": "Un crédit de vérification selon le forfait",
    "Contact form available": "Formulaire de contact disponible",
    "A contact form on the site. Worth knowing because it reaches the business without needing an email address at all. And roughly half of domains can't be email-verified.": "Le site propose une page permettant de contacter l’entreprise.",
    "free (site HTML)": "Gratuit · page de contact",

    // Header & dock navigation
    'Checking…': 'Vérification…',
    'Open the engine controls': 'Ouvrir les contrôles du moteur',
    'Your agent': 'Votre agent',
    'Your agent. Open its settings': 'Votre agent. Ouvrir ses paramètres',
    'Refresh this page': 'Actualiser cette page',
    'Started': 'Démarré',
    'Resets': 'Réinitialisation',
    'Sends': 'Envoi prévu',
    'Sellbird, Today': "Sellbird, Aujourd'hui",
    'Open the navigation menu': 'Ouvrir le menu de navigation',
    'Close navigation menu': 'Fermer le menu de navigation',
    'Menu': 'Menu',
    'Prospection': 'Prospection',
    'Messages': 'Messages',
    'AI disabled': 'IA désactivée',
    'AI disabled. No external agent is active.': 'IA désactivée. Aucun agent externe n’est actif.',
    'What stays under your control': 'Ce qui reste sous votre contrôle',
    'Recent activity': 'Activité récente',
    'Manual sending activity': 'Activité d’envoi manuel',
    'Nothing yet. Manual drafts and sending decisions show up here.': 'Rien à afficher. Vos brouillons manuels et décisions d’envoi s’afficheront ici.',
    'Nothing yet. Your imports, selections and manual decisions show up here.': 'Rien à afficher. Vos imports, sélections et décisions manuelles s’afficheront ici.',
    'No draft waiting for you. AI is disabled, so you can draft manually or import contacts.': 'Aucun brouillon en attente. L’IA est désactivée : vous pouvez rédiger manuellement ou importer des contacts.',
    'AI is disabled, so no sequence is drafted automatically. You can still manage contacts privately and send manually once a mailbox is connected.': 'L’IA est désactivée : aucune séquence n’est rédigée automatiquement. Vous pouvez gérer vos contacts en local et envoyer manuellement dès qu’une boîte mail est connectée.',
    'AI is disabled. Private prospecting, CSV import and manual drafting work without any API key or agent. Sending setup is optional.': 'L’IA est désactivée. La prospection privée, l’import CSV et la rédaction manuelle fonctionnent sans clé API ni agent. La configuration des envois est facultative.',
    'AI is disabled. Private prospecting is ready on this PC.': 'L’IA est désactivée. La prospection privée est prête sur ce PC.',
    'Nobody is waiting for an answer. Leads you add manually show up here.': 'Aucun prospect n’attend de réponse. Les prospects ajoutés manuellement s’affichent ici.',
    'No mailbox is connected yet (example addresses are never monitored). Connect your inbox to read form replies.': 'Aucune boîte mail n’est encore connectée (les adresses d’exemple ne sont jamais surveillées). Connectez votre messagerie pour lire les réponses aux formulaires.',
    'Configured inbox · Reading unverified': 'Boîte configurée · Lecture non vérifiée',
    'Configure an inbox': 'Configurer une boîte mail',
    'Sending paused · View': 'Envois suspendus · Voir',
    'No recent activity.': 'Aucune activité récente.',
    'No recent manual decisions.': 'Aucune décision manuelle récente.',
    'Enter an email or phone number. Adding a lead sends no message.': 'Indiquez un e-mail ou un numéro de téléphone. L’ajout du prospect n’envoie aucun message.',
    'Open navigation menu': 'Ouvrir le menu de navigation',
    'Import a CSV': 'Importer un CSV',
    'Confirm your signals, then open Find prospects under Prospection. OpenStreetMap is free and needs no account.': 'Confirmez vos signaux, puis ouvrez Rechercher des prospects dans Prospection. OpenStreetMap est gratuit et ne nécessite aucun compte.',
    'Find more businesses.': 'Trouver plus d’entreprises.',
    'Find the right person at each one.': 'Trouver le bon contact dans chaque entreprise.',
    'Pause all sending': 'Suspendre tous les envois',
    'Resume sending': 'Reprendre les envois',
    'External search only. Choose source, estimate cost and confirm before any request.': 'Recherche externe uniquement. Choisissez la source, estimez le coût et confirmez avant tout appel.',
    'Manage providers in Set up': 'Gérer les fournisseurs dans Configuration',
    'Estimate cost': 'Estimer le coût',
    'Estimate first': 'Estimer d’abord',
    'Filter saved contacts': 'Filtrer les contacts enregistrés',
    'Today': "Aujourd'hui",
    'Outbound': 'Prospection',
    'Inbound': 'Prospects entrants',
    'People': 'Contacts',
    'Calendar': 'Calendrier',
    'Numbers': 'Chiffres',
    'Set up': 'Configuration',

    // Lock screen
    'Dashboard locked': 'Tableau de bord verrouillé',
    'Dashboard token': 'Jeton du tableau de bord',
    'Unlock': 'Déverrouiller',

    // Sub-tabs & screen titles
    'Waiting for you': 'En attente',
    'Replies': 'Réponses',
    'Campaigns': 'Campagnes',
    'Find businesses': 'Trouver des entreprises',
    'Signals': 'Signaux',
    'Social': 'Réseaux sociaux',
    'Leads': 'Prospects entrants',
    'Texts': 'SMS',
    'Mentions': 'Mentions',
    'Brand mentions': 'Mentions de marque',
    'Companies': 'Entreprises',
    'Overview': "Vue d'ensemble",
    'Model usage': 'Utilisation IA',
    'Everything Sellbird does': 'Tout ce que fait Sellbird',
    'Your company': 'Votre entreprise',
    'Inboxes': 'Boîtes mail',
    'Sending and keys': 'Envoi et clés API',
    'Engine': 'Moteur',
    'Activity': 'Activité',
    'Events and webhooks': 'Événements et webhooks',
    'Texting and consent': 'SMS et consentement',
    'Email records': 'Enregistrements DNS',
    'Opt-outs and bounces': 'Désinscriptions et rebonds',
    'Limits and rules': 'Limites et règles',
    'Help': 'Aide',

    // Today & KPIs
    'What is waiting on you, and how the pipeline is moving.': 'Ce qui attend votre validation et l’avancement de votre pipeline.',
    'Finish setting up': 'Terminer la configuration',
    'Needs you': 'À valider',
    'What your agent did': 'Ce que votre agent a fait',
    'Show all': 'Tout afficher',
    'People found': 'Contacts trouvés',
    'Emails sent': 'E-mails envoyés',
    'Conversations': 'Conversations',
    'Meetings': 'Rendez-vous',
    'Meetings booked': 'Rendez-vous pris',
    'Reply rate': 'Taux de réponse',
    'Over time': 'Évolution',
    'Who was found': 'Contacts trouvés',
    'What went out': 'E-mails envoyés',
    'Who replied': 'Personnes ayant répondu',
    'Who booked': 'Rendez-vous réservés',
    'New conversations': 'Nouvelles conversations',

    // Section descriptions
    'Every line comes from a record: what your agent did through Sellbird, and what you decided.': 'Chaque ligne correspond à un enregistrement : ce que votre agent a fait via Sellbird et ce que vous avez décidé.',
    'What goes out and when, and who agreed to meet.': 'Ce qui part, quand, et qui a accepté un rendez-vous.',
    'People found, emails sent and replies, week by week and by campaign.': 'Contacts trouvés, e-mails envoyés et réponses, semaine par semaine et par campagne.',
    'Texts wait here for your approval, then go out through your own Twilio number. Only to people who said yes, never in quiet hours.': 'Les SMS attendent votre validation avant d’être envoyés depuis votre numéro Twilio. Seules les personnes ayant donné leur accord en reçoivent, en dehors des plages horaires sans envoi.',
    'Every part of the suite, what it does and whether it is set up. Set any of it up here, or ask your agent.': 'Chaque module de la suite, son rôle et son état de configuration. Configurez-le ici ou demandez à votre agent.',
    'People who came to you: a form they filled in, or a lead you or your agent added. Each gets a first answer that waits for your approval.': 'Contacts issus d’un formulaire ou ajoutés par vous ou votre agent. Sellbird prépare une première réponse à valider pour chaque prospect.',
    'Where people wrote about you, a competitor, or the thing you sell. Make one a lead, copy a reply to post yourself, or skip it. Sellbird never posts.': 'Endroits où l’on parle de vous, d’un concurrent ou de votre secteur. Transformez en prospect, copiez une réponse à publier vous-même ou ignorez. Sellbird ne publie jamais.',
    'What is watched': 'Termes surveillés',
    'The names and questions Sellbird searches for, and where it looks. It checks in a few times a day. It never posts and signs in to no social account.': 'Les noms et questions recherchés par Sellbird et les sources surveillées. Vérification plusieurs fois par jour, sans jamais publier ni se connecter à un compte social.',
    'Check now': 'Vérifier maintenant',
    'Playbooks your agent follows, and the posts it drafts. Every post waits for you. Sellbird posts nothing itself and stores no social logins.': 'Guides suivis par votre agent et brouillons de publications. Chaque post attend votre validation. Sellbird ne publie rien et ne stocke aucun identifiant social.',
    'Who said yes to texts and calls, who must never be contacted, and your own Twilio account. Sellbird checks all of it in code before anything goes out.': 'Personnes ayant accepté les SMS/appels, numéros à ne jamais contacter et votre compte Twilio. Tout est vérifié automatiquement avant chaque envoi.',
    'Four DNS records decide whether mail from your domain is trusted. Sellbird reads them and says what to change. It never changes them.': 'Quatre enregistrements DNS déterminent la confiance accordée à votre domaine. Sellbird les lit et vous indique quoi corriger sans jamais les modifier.',
    'Check again': 'Vérifier à nouveau',
    'Everyone Sellbird will never email again, and why. This is the record to show if anyone asks.': 'Toutes les personnes que Sellbird ne contactera plus jamais, avec la raison. Registre de conformité à présenter en cas de demande.',
    'Export': 'Exporter',
    'The stop button, every limit on what goes out, and every rule that lets something send without you.': 'Le bouton d’arrêt, toutes les limites d’envoi et les règles autorisant un envoi automatique.',
    'Your coding agent works Sellbird for you through its own key. Here is what it may do, everything it did, and the switch that cuts it off.': 'Votre agent pilote Sellbird via sa propre clé. Voici ce qu’il peut faire, son historique et l’interrupteur pour lui couper l’accès.',
    'Every reply, new lead, booking and stage change can be sent, signed, to a tool you choose: Zapier, n8n, your CRM, your own code.': 'Chaque réponse, nouveau prospect, rendez-vous ou changement d’étape peut être envoyé (signé) vers Zapier, n8n, votre CRM ou votre propre serveur.',
    'Send a test event': 'Envoyer un test',
    'Everything Sellbird works from and sends through. Change it here, or ask your coding agent.': 'Tout ce que Sellbird utilise pour travailler et envoyer. Modifiez-le ici ou demandez à votre agent.',
    "Everything Sellbird writes from: what you sell, who you sell to, the offer every first email ends with, and who it's from. Edit any of it here, or talk it through with your coding agent.": 'Sellbird s’appuie sur votre produit ou service, votre clientèle cible, l’offre proposée à la fin de chaque premier e-mail et l’identité de l’expéditeur. Modifiez ces éléments ici ou parlez-en à votre agent.',
    'Loading...': 'Chargement…',
    'Loading…': 'Chargement…',
    'Ask your agent to suggest signals': 'Demander à votre agent de suggérer des signaux',
    'Cohort builder': 'Créer une liste de prospects',
    'Source': 'Source',
    'Start free.': 'Commencez gratuitement.',
    'Run': 'Exécuter',
    'Look for': 'Rechercher',
    "Your ICP's industries": 'Secteurs de votre clientèle cible',
    'YC startups': 'Startups YC',
    'Accelerator startups': 'Startups accélérées',
    'Recently funded': 'Récemment financées',
    'Companies hiring for your roles': 'Entreprises qui recrutent vos profils',
    'Cities': 'Villes',
    'From your ICP, or override: Denver, CO; Boulder, CO': 'Depuis votre ICP, ou précisez : Paris ; Lyon ; Bordeaux',
    'Results per query': 'Résultats par requête',
    'Search depth': 'Profondeur de recherche',
    'Spend cap ($)': 'Plafond de dépense ($)',
    'Estimate cost': 'Estimer le coût',
    'Estimate first': "Estimer d'abord",
    'Stop': 'Arrêter',
    'Organizations Sellbird has researched, best fit first. Open one to see its people.': 'Organisations analysées par Sellbird, les plus pertinentes en premier. Ouvrez-en une pour voir ses contacts.',
    'Export register': 'Exporter le registre',
    'Everyone Sellbird has found, how sure it is of their address, and where each one stands.': 'Toutes les personnes trouvées par Sellbird, la fiabilité de leur adresse et leur statut.',
    'Looking for': 'Critères recherchés',
    'Export deliverable': 'Exporter les adresses vérifiées ou à risque',
    'Export all': 'Tout exporter',
    'Email sequences Sellbird has written, and how far each one has got.': 'Séquences d’e-mails rédigées par Sellbird et leur avancement.',
    'Emails waiting for you. Read one, decide, move on.': 'E-mails en attente de votre validation. Lisez, décidez, passez au suivant.',
    'Drafts': 'Brouillons',
    'Every reply to your outreach, and how Sellbird handled it. Drafted answers wait for you in the Outbox.': 'Toutes les réponses à votre prospection et la façon dont Sellbird les a traitées. Les brouillons de réponse attendent dans la boîte d’envoi.',
    'The email addresses Sellbird sends from. Each one sends a limited number of cold emails a day, so more inboxes means more emails out. Replies stay on the inbox that started the thread.': 'Les adresses e-mail utilisées par Sellbird pour envoyer. Chaque boîte a une limite quotidienne ; plus de boîtes = plus d’envois. Les réponses restent sur la boîte d’origine.',
    "A running log of every action Sellbird's agents have taken.": 'Journal en continu de toutes les actions effectuées par les agents Sellbird.',
    "Model usage on your subscription (Claude or Codex): calls and tokens by provider, agent and task. Subscription plans aren't billed per token, so there are no dollar costs here.": 'Appels et jetons par fournisseur de modèles, agent et tâche. Les abonnements ne sont pas facturés au jeton, donc aucun coût en dollars ne s’affiche ici.',

    // Settings
    'Sending': 'Envoi',
    'Email provider': 'Fournisseur e-mail',
    'Recommended': 'Recommandé',
    'Legacy': 'Ancien',
    'Client ID': 'ID client',
    'Client secret': 'Secret client',
    'Enter client secret': 'Saisir le secret client',
    'Show': 'Afficher',
    'Hide': 'Masquer',
    'Save Gmail': 'Enregistrer Gmail',
    'SMTP + IMAP mailbox': 'Boîte mail SMTP + IMAP',
    'SMTP host': 'Serveur SMTP',
    'Port': 'Port',
    'Username': "Nom d'utilisateur",
    'Password': 'Mot de passe',
    'Enter password / app password': "Mot de passe ou mot de passe d'application",
    'Reading replies from a different IMAP server or login': 'Lire les réponses depuis un autre serveur ou compte IMAP',
    'IMAP host': 'Serveur IMAP',
    'Same as SMTP host': 'Identique au serveur SMTP',
    'IMAP username': "Nom d'utilisateur IMAP",
    'Same as SMTP username': "Identique au nom d'utilisateur SMTP",
    'IMAP password': 'Mot de passe IMAP',
    'Same as SMTP password': 'Identique au mot de passe SMTP',
    'Use the SMTP password for IMAP': 'Utiliser le mot de passe SMTP pour IMAP',
    'Save SMTP': 'Enregistrer SMTP',
    'Application (client) ID': "ID d'application (client)",
    'Directory (tenant) ID': 'ID de répertoire (locataire)',
    'Save Microsoft 365': 'Enregistrer Microsoft 365',
    'API key': 'Clé API',
    'Enter your Instantly API key': 'Saisir votre clé API Instantly',
    'Test': 'Tester',
    'Save Instantly': 'Enregistrer Instantly',
    'Email verification': "Vérification d'e-mails",
    'Strongly recommended': 'Fortement recommandé',
    'Verifiers': 'Vérificateurs',
    'Save verification keys': 'Enregistrer les clés de vérification',
    'Optional': 'Optionnel',
    'Email or username': "E-mail ou nom d'utilisateur",
    'Enter password': 'Saisir le mot de passe',
    'Save LinkedIn': 'Enregistrer LinkedIn',
    'Account ID': 'ID de compte',
    'API token': 'Jeton API',
    'Your Cloudflare Account ID': 'Votre ID de compte Cloudflare',
    'Your Cloudflare API Token': 'Votre jeton API Cloudflare',
    'Save Cloudflare': 'Enregistrer Cloudflare',

    // Controls / Engine
    "Start and stop Sellbird's heartbeat loop, and watch what it is doing.": 'Démarrez et arrêtez la boucle automatique de Sellbird et suivez son activité en direct.',
    'Agent': 'Agent',
    'Start Sellbird': 'Démarrer Sellbird',
    'Stop Sellbird': 'Arrêter Sellbird',
    'Recent logs': 'Journaux récents',
    'Refresh': 'Actualiser',
    'No logs yet. Start Sellbird to see activity.': "Aucun journal pour l'instant. Démarrez Sellbird pour voir son activité.",

    // Help
    'What Sellbird is, how it works, and how to fix the usual problems.': 'Présentation de Sellbird, fonctionnement et résolution des problèmes courants.',
    'What is Sellbird?': "Qu'est-ce que Sellbird ?",
    'News and updates': 'Actualités et mises à jour',
    'Getting started': 'Premiers pas',
    'There are three things to do:': 'Trois étapes suffisent pour démarrer :',
    "Today shows exactly what's done and what still needs to happen.": "L'onglet Aujourd'hui indique exactement ce qui est prêt et ce qu'il reste à faire.",
    'Where everything lives': 'Emplacement des fichiers',
    'Everything Sellbird needs is inside this one project folder. Nothing is stored elsewhere.': 'Tout ce dont Sellbird a besoin se trouve dans ce dossier. Rien n’est stocké ailleurs.',
    'Getting your API keys': 'Obtenir vos clés API',
    'Instantly API key (legacy)': 'Clé API Instantly (ancien)',
    'LinkedIn credentials (optional)': 'Identifiants LinkedIn (optionnel)',
    'Cloudflare Browser Rendering (optional)': 'Cloudflare Browser Rendering (optionnel)',
    'Common issues': 'Problèmes fréquents',

    // Status badges & common actions
    'Running': 'En cours',
    'Stopped': 'Arrêté',
    'Paused': 'En pause',
    'Stale': 'Obsolète',
    'Ready': 'Prêt',
    'Connected': 'Connecté',
    'Not connected': 'Non connecté',
    'Connect': 'Connecter',
    'Reconnect': 'Reconnecter',
    'Retry': 'Réessayer',
    'Reset filters': 'Réinitialiser les filtres',
    'Modify filters': 'Modifier les filtres',
    'Open Prospection': 'Ouvrir Prospection',
    'Open Settings': 'Ouvrir les réglages',
    'Import a list': 'Importer une base',
    'Configure a mailbox': 'Configurer une boîte mail',
    'Create a campaign': 'Configurer une campagne',
    'No matches for these filters': 'Aucun résultat pour ces filtres',
    'Clear one or more filters to see your contacts again.': 'Retirez un ou plusieurs filtres pour revoir vos contacts.',
    'Nothing matches this filter.': 'Aucune conversation ne correspond à ce filtre.',
    'Reset filter': 'Réinitialiser le filtre',
    'Show all conversations': 'Voir toutes les conversations',
    'No data yet': 'Aucune donnée pour le moment',
    'Configure only what you need: AI mode, mailbox, external sources, or shared catalog. Technical diagnostics stay tucked under Advanced.': 'Configurez uniquement ce dont vous avez besoin : mode IA, messagerie, sources externes ou catalogue partagé. Les diagnostics techniques restent regroupés dans Avancé.',
    'Yesterday': 'Hier',
    'Optional for prospecting and manual drafts.': 'Facultatif pour la prospection et la rédaction manuelle.',
    'Manage AI': 'Gérer l’IA',
    'Sending through several of your own inboxes works with Gmail, Microsoft 365 or SMTP. Set channels.email.provider in sellbird.yaml to one of those to use it.': 'L’envoi depuis plusieurs de vos propres boîtes fonctionne avec Gmail, Microsoft 365 ou SMTP. Définissez channels.email.provider dans sellbird.yaml sur l’une de ces options pour l’activer.',
    'Follow-ups to a person stop on a reply, a booked meeting or an opt-out.': 'Les relances s’arrêtent automatiquement dès qu’un prospect répond, prend rendez-vous ou se désinscrit.',
    'Sending through several of your own inboxes works with Gmail, Microsoft 365 or SMTP. Set': 'L’envoi depuis plusieurs de vos propres boîtes fonctionne avec Gmail, Microsoft 365 ou SMTP. Définissez',
    'in sellbird.yaml to one of those to use it.': 'dans sellbird.yaml sur l’une de ces options pour l’activer.',
    'There is no fixed limit: set': 'Il n’y a pas de limite fixe : définissez',
    'in sellbird.yaml, or ask your coding agent.': 'dans sellbird.yaml ou demandez à votre agent.',
    'Remove': 'Retirer',
    'Approve': 'Approuver',
    'Approve & send': 'Approuver et envoyer',
    'Reject': 'Rejeter',
    'Skip': 'Ignorer',
    'Send': 'Envoyer',
    'Edit': 'Modifier',
    'Save': 'Enregistrer',
    'Cancel': 'Annuler',
    'Delete': 'Supprimer',
    'Close': 'Fermer',
    'Back': 'Retour',
    'Add': 'Ajouter',
    'Pause': 'Mettre en pause',
    'Resume': 'Reprendre',
    'Pause sending': "Mettre l'envoi en pause",
    'Resume sending': "Reprendre l'envoi",
    'Waiting on you': 'En attente',
    'Approved': 'Approuvé',
    'Sending now': 'Envoi en cours',
    'Scheduled': 'Planifié',
    'Sent': 'Envoyé',
    'Awaiting reply': 'En attente de réponse',
    'Failed': 'Échec',
    'Rejected': 'Rejeté',
    'Cancelled': 'Annulé',
    'Draft': 'Brouillon',
    'Active': 'Actif',
    'Completed': 'Terminé',
    'Open': 'Ouvert',
    'Closed': 'Fermé',
    'Won': 'Gagné',
    'Lost': 'Perdu',
    'Interested': 'Intéressé',
    'Not interested': 'Non intéressé',
    'Bounced': 'Échec de livraison',
    'Queued': 'En file',
    'Opted out': 'Désinscrit',
    'Unsubscribed': 'Désabonné',
    'Out of office': 'Absent',
    'Wrong person': 'Mauvais contact',
    'Needs a human': 'Action humaine requise',
    'Confirmed': 'Confirmé',
    'Verified': 'Vérifié',
    'Catch-all': 'Catch-all',
    'Unverified': 'Non vérifié',
    'Invalid': 'Invalide',
    "Couldn't write": 'Rédaction impossible',
    'Nothing to write about yet': 'Rien à rédiger pour le moment',
    'Approved. It sends on schedule.': "Approuvé. L'e-mail partira selon le planning.",
    "Skipped. This email won't go out.": "Ignoré. Cet e-mail ne sera pas envoyé.",
    'Marked as posted.': 'Marqué comme publié.',
    'Skipped.': 'Ignoré.',
    'Saved. It still waits for your approval.': 'Enregistré. Toujours en attente de votre validation.',
    'Export failed. Is the dashboard still running?': "Échec de l'export. Le tableau de bord est-il toujours actif ?",
  };

  const REGEX_FR = [
    [/^(Today|Outbound|Inbound|Set up), (\d+) waiting$/, (_, label, count) =>
      exact[label] + ', ' + count + ' en attente'],
    [/^Connected to (.+)$/, 'Connecté à $1'],
    [/^Sign in with (.+)$/, 'Se connecter avec $1'],
    [/^(\d+) emails? sent$/, (_, n) => n + (Number(n) > 1 ? ' e-mails envoyés' : ' e-mail envoyé')],
    [/^(\d+) emails?$/, (_, n) => n + (Number(n) > 1 ? ' e-mails' : ' e-mail')],
    [/^(\d+) repl(?:y|ies)$/, (_, n) => n + (Number(n) > 1 ? ' réponses' : ' réponse')],
    [/^(\d+) meetings?$/, (_, n) => n + ' rendez-vous'],
    [/^(\d+) (?:person|people) found$/, (_, n) => n + (Number(n) > 1 ? ' contacts trouvés' : ' contact trouvé')],
    [/^(\d+) prospects?$/, (_, n) => n + (Number(n) > 1 ? ' prospects' : ' prospect')],
    [/^(\d+) compan(?:y|ies)$/, (_, n) => n + (Number(n) > 1 ? ' entreprises' : ' entreprise')],
    [/^(\d+) campaigns?$/, (_, n) => n + (Number(n) > 1 ? ' campagnes' : ' campagne')],
    [/^(\d+) drafts?$/, (_, n) => n + (Number(n) > 1 ? ' brouillons' : ' brouillon')],
    [/^(\d+)[–-](\d+) of (\d+) compan(?:y|ies)$/, (_, a, b, total) => a + '–' + b + ' sur ' + total + (Number(total) > 1 ? ' entreprises' : ' entreprise')],
    [/^Page (\d+) of (\d+)$/, 'Page $1 sur $2'],
    [/^Created (.+)$/, 'Créée $1'],
    [/^New sequences are$/, 'Les nouvelles séquences comptent'],
    [/^(.+) · Yesterday$/, '$1 · Hier'],
    [/^(\d+) repl(?:y|ies) from (\d+) emails? in the last (\d+) days\.$/, (_, r, s, d) =>
      r + (Number(r) > 1 ? ' réponses' : ' réponse') + ' sur ' + s + (Number(s) > 1 ? ' e-mails' : ' e-mail') + ' au cours des ' + d + ' derniers jours.'],
    [/^long\. There is no fixed limit: set$/, 'Il n’y a pas de limite fixe : définissez'],
    [/^in sellbird\.yaml, or ask your coding agent\. Follow-ups to a person stop on a reply, a booked meeting or an opt-out\.$/, 'dans sellbird.yaml ou demandez à votre agent. Les relances s’arrêtent dès qu’un prospect répond, prend rendez-vous ou se désinscrit.'],
    [/^(\d+) emails? long\.?$/, (_, n) => n + (Number(n) > 1 ? ' e-mails.' : ' e-mail.')],
    [/^(\d+)m ago$/, 'il y a $1 min'],
    [/^(\d+)h ago$/, 'il y a $1 h'],
    [/^in (\d+)m$/, 'dans $1 min'],
    [/^in (\d+)h$/, 'dans $1 h'],
  ];


  const catalogs = [window.sellbirdFrCore, window.sellbirdFrSections, window.sellbirdFrApi].filter(Boolean);
  const exact = Object.assign(Object.create(null), FR, ...catalogs.map(catalog => catalog.exact));
  const patterns = [...catalogs.flatMap(catalog => catalog.patterns || []), ...REGEX_FR];
  const textState = new WeakMap();
  const attributeState = new WeakMap();
  const bilingualTextState = new WeakMap();
  const bilingualAttrState = new WeakMap();
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  const BI_ATTRS = [['data-en-placeholder', 'placeholder'], ['data-en-title', 'title'], ['data-en-aria-label', 'aria-label']];
  const RAW_TEXT = '[data-no-i18n], [data-en], code, script, style, textarea, svg defs';

  function detectDefaultLang() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'fr' || saved === 'en') return saved;
    } catch (_) {}
    const nav = (navigator.language || navigator.userLanguage || 'en').toLowerCase();
    return nav.startsWith('fr') ? 'fr' : 'en';
  }

  let currentLang = detectDefaultLang();

  // Preserve the upstream message keys. Only relabel interface copy, never
  // paths, code, signatures, or the verbatim data skipped by applyTree.
  function productLabel(text) {
    return text.replace(/(?<![\w\\/-])Sellbird\b(?![-\\/]|\.exe|\.yaml)/g, 'Lodége Prospection');
  }
  function displayText(raw) {
    if (typeof raw !== 'string') return raw;
    const key = raw.replaceAll('Lodége Prospection', 'Sellbird');
    const localized = currentLang === 'fr' ? translateString(key) : key;
    if (localized !== key) return productLabel(localized);
    if (key !== raw) return raw;
    if (raw.includes('Sellbird') && (Object.hasOwn(exact, raw.trim()) ||
        raw.includes('replies are read first, so an opt-out stops its follow-up') ||
        /^(Sellbird (?:is |isn't |has |will )|Sending is paused|.*Sellbird reads replies first)/.test(raw))) {
      return productLabel(raw);
    }
    return raw;
  }

  function translateString(raw) {
    if (!raw || typeof raw !== 'string') return raw;
    const lead = raw.match(/^\s*/)[0];
    const trail = raw.match(/\s*$/)[0];
    const core = raw.trim();
    if (!core) return raw;
    if (Object.prototype.hasOwnProperty.call(exact, core)) {
      return lead + exact[core] + trail;
    }
    const normalized = core.replace(/\s+/g, ' ');
    if (Object.prototype.hasOwnProperty.call(exact, normalized)) {
      return lead + exact[normalized] + trail;
    }
    for (const [re, replacement] of patterns) {
      if (re.test(core)) return lead + core.replace(re, replacement) + trail;
    }
    return raw;
  }

  function translateValue(input, state) {
    // Only an application write changes the source. Observer notifications
    // from a translation write see the rendered value recorded here.
    if (input !== state.rendered) state.source = input;
    state.rendered = displayText(state.source);
    return state.rendered;
  }

  function translateTextNode(node) {
    const parent = node.parentElement;
    if (!parent || parent.closest(RAW_TEXT) ||
        parent.closest('pre:not([data-i18n-text])') || !node.nodeValue.trim()) return;
    let state = textState.get(node);
    if (!state) {
      state = {};
      textState.set(node, state);
    }
    const target = translateValue(node.nodeValue, state);
    if (node.nodeValue !== target) node.nodeValue = target;
  }

  function applyBilingualEl(el) {
    if (!el || el.nodeType !== 1 || el.closest('[data-no-i18n]')) return;
    if (el.hasAttribute('data-en')) {
      let fr = bilingualTextState.get(el);
      if (fr === undefined) {
        fr = el.textContent;
        bilingualTextState.set(el, fr);
      }
      const next = currentLang === 'en' ? el.getAttribute('data-en') : fr;
      if (el.textContent !== next) el.textContent = next;
    }
    let attrMap = bilingualAttrState.get(el);
    for (const [dataAttr, realAttr] of BI_ATTRS) {
      if (!el.hasAttribute(dataAttr)) continue;
      if (!attrMap) {
        attrMap = Object.create(null);
        bilingualAttrState.set(el, attrMap);
      }
      if (attrMap[realAttr] === undefined) {
        attrMap[realAttr] = el.getAttribute(realAttr) ?? '';
      }
      const next = currentLang === 'en' ? el.getAttribute(dataAttr) : attrMap[realAttr];
      if (el.getAttribute(realAttr) !== next) el.setAttribute(realAttr, next);
    }
  }

  function translateElementAttrs(el) {
    if (el.id === 'lang-toggle' || el.closest('[data-no-i18n], script, style, svg defs')) return;
    applyBilingualEl(el);
    let states = attributeState.get(el);
    for (const attr of ATTRS) {
      if (el.hasAttribute('data-en-' + attr)) continue;
      const current = el.getAttribute(attr);
      if (current === null) {
        if (states) delete states[attr];
        continue;
      }
      if (!states) {
        states = Object.create(null);
        attributeState.set(el, states);
      }
      const target = translateValue(current, states[attr] ||= {});
      if (current !== target) el.setAttribute(attr, target);
    }
  }

  function applyTree(root) {
    if (!root) return;
    if (root.nodeType === 3) {
      translateTextNode(root);
      return;
    }
    if (root.nodeType === 1) {
      if (root.closest('[data-no-i18n]')) return;
      translateElementAttrs(root);
    }
    const walker = document.createTreeWalker(
      root,
      NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT,
      {acceptNode: node => node.nodeType === 1 && node.hasAttribute('data-no-i18n')
        ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT}
    );
    let node;
    while ((node = walker.nextNode())) {
      if (node.nodeType === 3) translateTextNode(node);
      else translateElementAttrs(node);
    }
  }

  function updateToggleButton() {
    document.documentElement.lang = currentLang;
    const btn = document.getElementById('lang-toggle');
    if (!btn) return;
    btn.textContent = currentLang.toUpperCase();
    btn.title = currentLang === 'fr'
      ? 'Switch to English (EN)'
      : 'Passer en français (FR)';
    btn.setAttribute('aria-label', btn.title);
  }

  function setLang(lang) {
    if ((lang !== 'fr' && lang !== 'en') || lang === currentLang) return;
    currentLang = lang;
    try {
      localStorage.setItem(STORAGE_KEY, lang);
    } catch (_) {}
    updateToggleButton();
    applyTree(document.body);
    document.dispatchEvent(new Event('sellbird-language-change'));
  }

  function init() {
    updateToggleButton();
    applyTree(document.body);

    const observer = new MutationObserver(mutations => {
      for (const mutation of mutations) {
        if (mutation.type === 'characterData') {
          translateTextNode(mutation.target);
        } else if (mutation.type === 'attributes') {
          translateElementAttrs(mutation.target);
        } else {
          for (const node of mutation.addedNodes) applyTree(node);
        }
      }
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: ATTRS,
    });
  }

  const activeLocale = () => {
    const locale = navigator.language || '';
    if (currentLang === 'fr') return /^fr(?:-|$)/i.test(locale) ? locale : 'fr-FR';
    return /^en(?:-|$)/i.test(locale) ? locale : 'en-US';
  };
  window.sellbirdLang = () => currentLang;
  window.sbT = (fr, en) => currentLang === 'en' ? en : fr;
  window.sellbirdFmtDate = s => s ? new Date(s).toLocaleDateString(activeLocale()) : '—';
  window.sellbirdFmtDateTime = s => s ? new Date(s).toLocaleString(activeLocale(), {dateStyle: 'short', timeStyle: 'short'}) : '—';
  window.sellbirdFmtNum = n => Number(n || 0).toLocaleString(activeLocale());

  window.sellbirdI18n = {
    get lang() { return currentLang; },
    get locale() { return activeLocale(); },
    setLang: setLang,
    toggle: () => setLang(currentLang === 'fr' ? 'en' : 'fr'),
    t: displayText,
    bi: (fr, en) => currentLang === 'en' ? en : fr,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
