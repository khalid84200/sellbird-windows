/* Sellbird Windows Edition — lightweight FR / EN i18n runtime.
 *
 * Localizes the dashboard chrome. Templates mark generated and user content
 * with data-no-i18n so the display remains faithful to the source.
 */
(function () {
  'use strict';

  const STORAGE_KEY = 'sellbird_lang';

  const FR = {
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
    "Your ICP's industries": 'Secteurs de votre ICP',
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
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  const RAW_TEXT = '[data-no-i18n], code, script, style, textarea, svg defs';

  function detectDefaultLang() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'fr' || saved === 'en') return saved;
    } catch (_) {}
    const nav = (navigator.language || navigator.userLanguage || 'en').toLowerCase();
    return nav.startsWith('fr') ? 'fr' : 'en';
  }

  let currentLang = detectDefaultLang();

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
    state.rendered = currentLang === 'fr' ? translateString(state.source) : state.source;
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

  function translateElementAttrs(el) {
    if (el.id === 'lang-toggle' || el.closest('[data-no-i18n], script, style, svg defs')) return;
    let states = attributeState.get(el);
    for (const attr of ATTRS) {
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

  window.sellbirdI18n = {
    get lang() { return currentLang; },
    get locale() {
      const locale = navigator.language || '';
      if (currentLang === 'fr') return /^fr(?:-|$)/i.test(locale) ? locale : 'fr-FR';
      return /^en(?:-|$)/i.test(locale) ? locale : 'en-US';
    },
    setLang: setLang,
    toggle: () => setLang(currentLang === 'fr' ? 'en' : 'fr'),
    t: value => currentLang === 'fr' ? translateString(value) : value,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
