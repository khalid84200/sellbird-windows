"""Sellbird inside the agent app: the dashboard in its browser pane, and
cards in the chat.

``dashboard_open`` gives the agent a link that opens the full dashboard in
the app's built-in browser pane, already signed in. The link carries a
one-use sign-in code (sellbird.dashboard_auth.PaneSessions), never the
dashboard token, and works once, for two minutes.

The card tools (``show_today``, ``show_needs_you``, ``show_campaign_report``)
answer with plain text, which every host shows, and with the same facts as
structured data for a card. A host that supports MCP Apps (the
``io.modelcontextprotocol/ui`` extension) renders the card from the
``ui://sellbird/...`` resource named in the tool's ``_meta.ui.resourceUri``.
A card shows and links. It never approves, sends, buys or resumes: its
buttons open the item in the dashboard, where the person decides.
"""

from __future__ import annotations

import base64
import hashlib
import re
from functools import partial
from pathlib import Path
from urllib.parse import quote

from mcp.types import CallToolResult, TextContent

from sellbird.native_language import native_language

APP_MIME = "text/html;profile=mcp-app"
WEB = Path(__file__).resolve().parent / "web"


def card_version() -> str:
    """A short hash of the card page. It is part of each card's address, so a
    host that keeps a card it read before (Codex caches resources/read) gets
    the new page whenever it changes."""
    try:
        return hashlib.sha256((WEB / "card.html").read_bytes()).hexdigest()[:10]
    except OSError:
        return "0"


CARD_URIS = {key: f"ui://sellbird/{name}?v={card_version()}"
             for key, name in (("today", "today"), ("needs_you", "needs-you"), ("campaign", "campaign-report"))}

# The names a person or agent may use for a page, and the screen each opens.
PAGES = {
    "": "today", "today": "today",
    "outbound": "outbox", "approvals": "outbox", "outbound/approvals": "outbox", "outbox": "outbox",
    "waiting": "outbox", "replies": "conversations", "conversations": "conversations",
    "campaigns": "campaigns", "find": "discover", "discover": "discover", "signals": "signals",
    "social": "social", "inbound": "leads", "leads": "leads", "texts": "texts", "mentions": "mentions",
    "people": "prospects", "prospects": "prospects", "companies": "companies", "calendar": "calendar",
    "numbers": "numbers", "setup": "setup", "set up": "setup", "suite": "suite", "settings": "settings",
    "inboxes": "inboxes", "agent": "agent", "limits": "limits",
}
_PERSON = re.compile(r"^person/([A-Za-z0-9_-]{1,64})$")

OPEN_ADVICE = ("Open this in your built-in browser or side panel, not just in the chat: it opens the "
               "Sellbird dashboard there, already signed in. It works once, within two minutes. Never paste "
               "it anywhere else. Approving, sending and resuming stay the user's clicks in that dashboard.")


def page_for(name: str) -> str | None:
    """The screen a page name opens, or None when it isn't one."""
    key = str(name or "").strip().lower().strip("/")
    if key in PAGES:
        return PAGES[key]
    match = _PERSON.match(str(name or "").strip())
    return f"person/{match.group(1)}" if match else None


def sign_in_link(base: str, code: str, page: str) -> str:
    """http://127.0.0.1:<port>/#code=<code>&page=<page>. Both ride in the
    fragment, which a browser never sends to a server or puts in a log."""
    link = base.rstrip("/") + "/#code=" + quote(code, safe="")
    return link + ("&page=" + quote(page, safe="/") if page and page != "today" else "")


def card_html() -> str:
    """The card page, with the Geist font inlined so it needs no network."""
    html = (WEB / "card.html").read_text(encoding="utf-8")
    try:
        font = base64.b64encode((WEB / "fonts" / "geist.woff2").read_bytes()).decode("ascii")
        face = ("@font-face { font-family: 'Geist'; font-style: normal; font-weight: 400 700; "
                f"src: url(data:font/woff2;base64,{font}) format('woff2'); }}")
    except OSError:
        face = ""
    logo = base64.b64encode((WEB / "lodege_prospection_logo.png").read_bytes()).decode("ascii")
    return html.replace("/*FONT*/", face, 1).replace("__LODEGE_PNG__", logo, 1)


def _result(text: str, data: dict) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=data)


def _n(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _short(text, limit: int = 140) -> str:
    """At most ``limit`` characters, cut at a word, with "..." when cut."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",.;:") + "..."


# Why Sellbird handed a conversation over, in words (the handler's intent codes).
HANDED_WHY = {
    "escalate": "it needs a person to answer", "question": "they asked something it shouldn't answer alone",
    "objection": "they pushed back", "interested": "they are interested", "accepted_offer": "they said yes to your offer",
    "not_interested": "they aren't interested", "wrong_person": "they say they aren't the right person",
    "ooo": "they are away", "unsubscribe": "they asked not to be emailed", "new_lead": "a new lead wrote in",
}


HANDED_WHY_FR = {
    "escalate": "une personne doit répondre",
    "question": "la question nécessite votre intervention",
    "objection": "le contact a soulevé une objection",
    "interested": "le contact est intéressé",
    "accepted_offer": "le contact a accepté votre offre",
    "not_interested": "le contact n’est pas intéressé",
    "wrong_person": "le contact indique ne pas être le bon interlocuteur",
    "ooo": "le contact est absent",
    "unsubscribe": "le contact a demandé à ne plus recevoir d’e-mails",
    "new_lead": "un nouveau prospect vous a écrit",
}


def _in_language(language: str, english: str, french: str) -> str:
    return french if language == "fr" else english


def _lead_name(lead: dict, language: str = "en") -> str:
    """Who a lead is: their name, address or number, else where it came from."""
    who = lead.get("name") or " ".join(x for x in (lead.get("first_name"), lead.get("last_name")) if x)
    who = who or lead.get("email") or lead.get("phone")
    if who:
        return _in_language(language, f"New lead: {who}", f"Nouveau prospect : {who}")
    form = lead.get("form_name")
    return _in_language(language, f"New lead from {form or 'your site form'}",
                        f"Nouveau prospect via {form or 'le formulaire de votre site'}")


def _who(item: dict, language: str = "en") -> str:
    ctx = item.get("context") or {}
    return ctx.get("contact") or item.get("to_email") or _in_language(language, "Someone", "un contact")


# ── Shaping what the dashboard says into a card ──
# Each card keeps ``stats`` (value, label) for plain text, and adds ``tiles``
# for the card: a label, a number, a daily series for the sparkline when
# there is one, and the same figure for the period before.

def _series(numbers: dict | None, key: str) -> dict:
    """{"series", "value", "before", "days"} from /api/numbers, or {}."""
    s = ((numbers or {}).get("series") or {}).get(key) if isinstance(numbers, dict) else None
    if not isinstance(s, dict) or not isinstance(s.get("values"), list):
        return {}
    return {"series": [_n(v) for v in s["values"]], "value": _n(s.get("total")),
            "before": s.get("previous") if (numbers or {}).get("has_previous") else None,
            "days": _n((numbers or {}).get("range"))}


def _tile(label: str, number, extra: dict | None = None, **more) -> dict:
    """A tile. ``extra`` (a series from _series) may carry its own value;
    ``value=`` in ``more`` wins over both."""
    tile = {"label": label, "value": _n(number)}
    tile.update({k: v for k, v in {**(extra or {}), **more}.items() if v not in (None, "")})
    tile["value"] = _n(tile["value"])
    return tile


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _today_answer(report: dict | None, waiting: int, needs: int, language: str) -> tuple[str, str]:
    """The sentence the app's Today opens with, and the agent's name."""
    name = (report or {}).get("name") or "" if isinstance(report, dict) else ""
    day = (report or {}).get("day") or {} if isinstance(report, dict) else {}
    if language == "fr":
        did_fr = []
        if found := _n(day.get("found")):
            did_fr.append("trouvé " + _plural(found, "contact", "contacts"))
        if written := _n(day.get("written")):
            did_fr.append("rédigé " + _plural(written, "e-mail", "e-mails"))
        if sent := _n(day.get("sent")):
            did_fr.append("envoyé " + _plural(sent, "e-mail approuvé", "e-mails approuvés"))
        who_fr = name or "Votre agent"
        summary = (f"{who_fr} a "
                   + (", ".join(did_fr[:-1]) + " et " + did_fr[-1] if len(did_fr) > 1 else did_fr[0])
                   + " au cours des dernières 24 heures."
                   if did_fr else "Rien de nouveau depuis hier.")
        action = (" " + _plural(waiting, "e-mail attend", "e-mails attendent") + " votre approbation." if waiting
                  else " " + _plural(needs, "élément demande", "éléments demandent") + " votre intervention." if needs
                  else " Aucune action requise de votre part.")
        return summary + action, name

    did = []
    if _n(day.get("found")):
        did.append("found " + _plural(_n(day["found"]), "person", "people"))
    if _n(day.get("written")):
        did.append("wrote " + _plural(_n(day["written"]), "email", "emails"))
    if _n(day.get("sent")):
        did.append("sent " + _plural(_n(day["sent"]), "email", "emails") + " you approved")
    who = name or "Your agent"
    if did:
        first = who + " " + (", ".join(did[:-1]) + " and " + did[-1] if len(did) > 1 else did[0]) + " in the last day."
    else:
        first = "Nothing new since yesterday."
    then = (" " + _plural(waiting, "email is", "emails are") + " waiting for your OK." if waiting
            else " " + _plural(needs, "thing needs", "things need") + " you." if needs else " Nothing needs you.")
    return first + then, name


def _today_row_text(item: dict, stats: dict) -> tuple[str, str]:
    """Translate application alerts by their key without translating free-form diagnostics."""
    key = item.get("key")
    title, detail = item.get("title", ""), item.get("detail", "")
    if key == "brain-paused":
        provider = title.removesuffix(" is paused, so Sellbird is waiting")
        if provider == "Sellbird's model":
            provider = "Le modèle de Sellbird"
        reason = detail.split(" Replies and queued emails are untouched", 1)[0]
        if reason == "It can't be used right now.":
            reason = "Le modèle est actuellement indisponible."
        return (f"{provider} est en pause. Sellbird est en attente.",
                f"{reason} Sellbird reprendra dès que le problème sera résolu. Pour le diagnostic, lancez sellbird status --check.")
    if key == "email-rules":
        reason = detail.split(". Fix the file", 1)[0].rstrip(".")
        return ("Sellbird ne rédige plus d’e-mails : les règles de rédaction sont inutilisables.",
                f"{reason}. Corrigez le fichier ou videz writer.email_rules pour utiliser les règles intégrées.")
    if key == "paused":
        reason = detail.removesuffix(". Nothing will go out until you resume it.").rstrip(".")
        return "Les envois sont suspendus", f"{reason}. Reprenez les envois pour traiter la file d’attente."
    if key == "sends-held":
        titles = {
            "Sellbird isn't sending: your email logo can't be used": "Les envois sont suspendus : le logo de la signature est inutilisable",
            "Sellbird isn't sending: it couldn't handle a reply": "Les envois sont suspendus : une réponse n’a pas pu être traitée",
            "Sellbird isn't sending: it couldn't read your inbox": "Les envois sont suspendus : la boîte de réception est inaccessible",
        }
        return titles.get(title, "Les envois sont suspendus"), "Consultez le journal dans le tableau de bord pour voir le diagnostic."
    if key == "precleared-hold":
        titles = {
            "Precleared's free checks for today are used up": "Le quota quotidien de vérifications gratuites Precleared est épuisé",
            "Your Precleared key is out of checks for today": "Le quota quotidien de votre clé Precleared est épuisé",
            "Precleared rejected your key": "Precleared a rejeté votre clé",
            "Precleared is limiting how fast Sellbird can check": "Precleared limite la fréquence des vérifications",
        }
        return (titles.get(title, "Precleared est momentanément inaccessible"),
                "Les e-mails de prospection concernés sont en attente. Ouvrez le tableau de bord pour voir les détails.")
    if key == "setup":
        labels = {
            "install sellbird": "Installer Sellbird",
            "add your keys": "Ajouter vos clés",
            "connect your email": "Connecter votre messagerie",
            "add a key for checking addresses": "Ajouter une clé de vérification des adresses",
            "tell sellbird about your company": "Renseigner le profil de votre entreprise",
            "teach sellbird your product": "Présenter votre produit à Sellbird",
        }
        steps = [labels[step.lower().strip()] for step in detail.split(",") if step.lower().strip() in labels]
        return "Terminer la configuration de Sellbird", ", ".join(steps) or "Certaines étapes obligatoires restent à terminer."

    count = {
        "signals": "signals_proposed", "profile": "unprofiled", "leads": "leads_needing_you",
        "social": "social_waiting", "mentions": "mentions_new", "needs-human": "needs_human",
        "outbox": "outbox_pending", "replies": "open_conversations",
    }.get(key)
    n = _n(stats.get(count))
    texts = {
        "signals": (_plural(n, "signal attend", "signaux attendent") + " votre confirmation",
                    "Confirmez les signaux qui caractérisent les prospects que vous recherchez."),
        "signals-none": ("Aucun signal confirmé", "Confirmez des signaux pour que Sellbird puisse rechercher des prospects."),
        "discover": ("Aucune entreprise pour le moment", "Vous pouvez essayer gratuitement la recherche d’entreprises sans créer de compte."),
        "profile": (_plural(n, "entreprise reste à analyser", "entreprises restent à analyser"),
                    "La consultation gratuite des sites permet de personnaliser les e-mails de prospection."),
        "leads": (_plural(n, "nouveau prospect attend", "nouveaux prospects attendent") + " une réponse",
                  "Sellbird peut préparer une réponse lors du prochain cycle. Le brouillon attendra dans la boîte d’envoi."),
        "social": (_plural(n, "brouillon de publication", "brouillons de publication"),
                   "Approuvez les brouillons, puis publiez-les sur les réseaux concernés."),
        "mentions": (_plural(n, "nouvelle mention", "nouvelles mentions"),
                     "Créez un prospect à partir d’une mention, copiez une réponse à publier ou ignorez-la."),
        "needs-human": (_plural(n, "conversation demande", "conversations demandent") + " votre intervention",
                        "Répondez, puis fermez la conversation ou confiez-la à nouveau à Sellbird."),
        "outbox": (_plural(n, "e-mail attend", "e-mails attendent") + " votre approbation",
                   "Examinez les brouillons dans la boîte d’envoi avant de les approuver."),
        "replies": (_plural(n, "conversation en cours", "conversations en cours"),
                    "Des contacts vous ont répondu. Vérifiez comment Sellbird gère leurs réponses."),
    }
    return texts.get(key, (title, detail))


def today_card(today: dict, suite: dict | None, numbers: dict | None = None, report: dict | None = None,
               *, language: str = "en") -> dict:
    tr = partial(_in_language, language)
    st = today.get("stats") or {}
    items = today.get("items") or []
    needs = [i for i in items if i.get("tone") != "good"]
    rows = []
    for item in items[:6]:
        title, detail = (_today_row_text(item, st) if language == "fr"
                         else (item.get("title", ""), item.get("detail", "")))
        rows.append({"title": title, "detail": detail,
                     "tag": tr("Needs you", "Action requise") if item.get("tone") != "good" else "",
                     "tone": "bad" if item.get("tone") == "bad" else "wait",
                     "page": page_for(item.get("tab", "")) or "today", "action": tr("Open", "Ouvrir"),
                     "primary": item is (needs[0] if needs else None)})
    suite_line = ""
    if suite and not suite.get("error") and suite.get("total"):
        suite_line = tr(f"{suite['on']} of {suite['total']} parts of the suite are on.",
                        f"Fonctionnalités activées : {suite['on']} sur {suite['total']}.")
    waiting = _n(st.get("outbox_pending"))
    answer, agent = _today_answer(report, waiting, len(needs), language)
    tiles = [
        _tile(tr("People found", "Contacts trouvés"), 0, _series(numbers, "found"), value=st.get("prospects")),
        _tile(tr("Emails sent", "E-mails envoyés"), 0, _series(numbers, "sent")),
        _tile("Conversations", 0, _series(numbers, "replies"), value=st.get("open_conversations")),
        _tile(tr("Waiting on you", "Action requise"), waiting + _n(st.get("needs_human")), tone="wait" if waiting + _n(st.get("needs_human")) else ""),
    ]
    found = _series(numbers, "found")
    if found:   # the series is the last days; the number above it is everyone
        tiles[0]["note"] = tr(f"+{found['value']} in {found['days']} days",
                              f"+{found['value']} en " + _plural(found["days"], "jour", "jours"))
        tiles[0].pop("before", None)
    for item in rows:
        item["attention"] = bool(item["tag"])
    subtitle = tr(f"{len(needs)} thing needs you." if len(needs) == 1 else f"{len(needs)} things need you.",
                  _plural(len(needs), "élément demande", "éléments demandent") + " votre intervention.")
    return {
        "kind": "today", "title": tr("Today", "Aujourd’hui"), "answer": answer, "agent": agent, "tiles": tiles,
        "count": len(needs),
        "subtitle": (subtitle if needs else tr("Nothing needs you right now.", "Aucune action requise pour le moment."))
                    + (" " + suite_line if suite_line else ""),
        "stats": [[_n(st.get("outbox_pending")), tr("to approve", "à approuver")], [_n(st.get("open_conversations")), "conversations"],
                  [_n(st.get("leads_needing_you")), tr("new leads", "nouveaux prospects")], [_n(st.get("prospects")), tr("people", "contacts")]],
        "items": rows, "page": "today", "open_label": tr("Open Today", "Ouvrir Aujourd’hui"),
        "empty": tr("Nothing needs you. Sellbird keeps going on its own.",
                    "Aucune action requise. Sellbird continue de fonctionner."),
        "next": rows[0]["title"] if rows else "",
    }


def needs_you_card(outbox: dict, conversations, leads: dict, social: dict, texting: dict,
                   *, language: str = "en") -> dict:
    tr = partial(_in_language, language)
    review = tr("Review", "Examiner")
    rows: list[dict] = []
    for item in (outbox.get("pending") or [])[:6]:
        reply = item.get("kind") == "reply"
        ctx = item.get("context") or {}
        title = tr("Reply to ", "Réponse à ") if reply else tr("First email to ", "Premier e-mail à ")
        rows.append({"title": title + _who(item, language),
                     "detail": item.get("subject") or "",
                     "tag": tr("Draft reply", "Brouillon de réponse") if reply else (ctx.get("campaign") or tr("Draft", "Brouillon")),
                     "tone": "acc", "page": "outbox", "action": review, "primary": True})
    handed = [c for c in (conversations if isinstance(conversations, list) else []) if c.get("status") == "needs_human"]
    for c in handed[:4]:
        why = (HANDED_WHY_FR if language == "fr" else HANDED_WHY).get(str(c.get("intent") or ""), "")
        who = " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x) or c.get("company") or ""
        title = tr(f"{who} needs a reply from you", f"{who} attend votre réponse") if who else tr(
            "A conversation needs you", "Une conversation demande votre intervention")
        detail = tr("Sellbird handed it to you" + (f": {why}" if why else "")
                    + ". Reply yourself, then close it or hand it back.",
                    "Sellbird vous a confié cette conversation" + (f" : {why}" if why else "")
                    + ". Répondez, puis fermez-la ou confiez-la à nouveau à Sellbird.")
        rows.append({"title": title, "detail": detail, "tag": tr("Needs you", "Action requise"),
                     "tone": "bad", "page": "conversations", "action": review})
    for lead in [x for x in (leads.get("leads") or []) if x.get("status") in ("new", "unreadable")][:4]:
        rows.append({"title": _lead_name(lead, language),
                     "detail": _short(lead.get("message")), "tag": tr("Lead", "Prospect"), "tone": "wait",
                     "page": "leads", "action": review})
    for post in (social.get("waiting") or [])[:3]:
        platform = str(post.get("platform_label") or post.get("platform") or "")
        rows.append({"title": tr(f"Social post for {platform}", f"Publication pour {platform}"),
                     "detail": _short(post.get("body")), "tag": tr("Draft post", "Brouillon de publication"), "tone": "acc",
                     "page": "social", "action": review})
    for text in (texting.get("pending") or [])[:3]:
        who = " ".join(x for x in (text.get("first_name"), text.get("last_name")) if x) or text.get("phone") or ""
        rows.append({"title": tr(f"Text to {who}", f"SMS à {who}"), "detail": _short(text.get("body")),
                     "tag": tr("Draft text", "Brouillon de SMS"), "tone": "acc", "page": "texts", "action": review})
    pending = len(outbox.get("pending") or [])
    for r in rows:   # every row here is yours to decide: "Only you" sits once, on the header
        r["attention"] = r["tone"] == "bad"
    leads_new = len([x for x in (leads.get("leads") or []) if x.get("status") in ("new", "unreadable")])
    posts = len(social.get("waiting") or []) + len(texting.get("pending") or [])
    no_wait = tr("Nothing is waiting for you.", "Aucune action en attente.")
    decisions = _plural(len(rows), "élément attend", "éléments attendent") + " votre décision."
    return {
        "kind": "needs_you", "title": tr("Waiting for you", "En attente de votre décision"), "count": len(rows), "only_you": bool(rows),
        "answer": tr(_plural(len(rows), "thing is", "things are") + " waiting for your decision. Each opens in the dashboard, "
                     "where only you can approve it.", decisions + " Ouvrez-les dans le tableau de bord pour les approuver.") if rows else no_wait,
        "tiles": [_tile(tr("Emails", "E-mails"), pending, tone="wait" if pending else ""),
                  _tile("Conversations", len(handed), tone="bad" if handed else ""),
                  _tile(tr("Leads", "Prospects"), leads_new), _tile(tr("Posts and texts", "Publications et SMS"), posts)],
        "subtitle": tr(f"{len(rows)} things are waiting for your decision.", decisions) if rows else no_wait,
        "stats": [[pending, tr("emails", "e-mails")], [len(handed), "conversations"],
                  [leads_new, tr("leads", "prospects")], [posts, tr("posts and texts", "publications et SMS")]],
        "items": rows, "page": "outbox", "open_label": tr("Open what is waiting", "Ouvrir les éléments en attente"),
        "empty": tr("Nothing to approve. Anything Sellbird or your agent drafts shows up here.",
                    "Aucun élément à approuver. Les brouillons de Sellbird ou de votre agent apparaissent ici."),
        "note": tr("Review opens it in the dashboard. Only you can approve it there.",
                   "Ouvrez un élément dans le tableau de bord pour l’examiner. Vous seul pouvez l’approuver."),
    }


def campaign_card(report: dict, numbers: dict | None = None, *, language: str = "en") -> dict:
    tr = partial(_in_language, language)
    sent, replied, waiting = _n(report.get("sent")), _n(report.get("replied")), _n(report.get("waiting"))
    answer = ((_plural(replied, "reply", "replies") + " from " + _plural(sent, "email", "emails") +
               f", a {_n(report.get('reply_rate'))}% reply rate." if sent else "Nothing has gone out yet.") +
              (" " + _plural(waiting, "email waits", "emails wait") + " for your OK." if waiting else ""))
    rate = _n(report.get("reply_rate"))
    scheduled = _n(report.get("scheduled"))
    waiting_fr = _plural(waiting, "e-mail attend", "e-mails attendent") + " votre approbation"
    if language == "fr":
        answer = (_plural(replied, "réponse", "réponses") + " pour " + _plural(sent, "e-mail", "e-mails")
                  + f". Taux de réponse : {rate} %." if sent else "Aucun e-mail envoyé pour le moment.")
        if waiting:
            answer += " " + waiting_fr + "."
    s_sent, s_replies = _series(numbers, "sent"), _series(numbers, "replies")
    return {
        "kind": "campaign", "title": report.get("name") or tr("Campaign", "Campagne"), "answer": answer,
        "tiles": [_tile(tr("Sent", "E-mails envoyés"), sent, {k: v for k, v in s_sent.items() if k in ("series", "days")}),
                  _tile(tr("Replied", "Réponses reçues"), replied, {k: v for k, v in s_replies.items() if k in ("series", "days")}),
                  _tile(tr("Meetings", "Rendez-vous"), report.get("meetings"), tone="good" if _n(report.get("meetings")) else ""),
                  _tile(tr("Waiting for you", "En attente d’approbation"), waiting, tone="wait" if waiting else "")],
        "subtitle": tr(f"{_n(report.get('people'))} people, {_n(report.get('reached'))} reached. Reply rate {rate}%.",
                       _plural(_n(report.get("people")), "contact", "contacts") + ", dont "
                       + _plural(_n(report.get("reached")), "contact sollicité", "contacts sollicités") + f". Taux de réponse : {rate} %."),
        "stats": [[sent, tr("sent", "e-mails envoyés")], [replied, tr("replied", "réponses reçues")],
                  [_n(report.get("meetings")), tr("meetings", "rendez-vous")], [waiting, tr("waiting for you", "en attente d’approbation")]],
        "items": ([{"title": tr(_plural(waiting, "email waits", "emails wait") + " for your approval", waiting_fr),
                    "tag": tr("Needs you", "Action requise"), "tone": "wait", "page": "outbox",
                    "action": tr("Review", "Examiner"), "primary": True, "decision": True}] if waiting else []),
        "page": "campaigns", "open_label": tr("Open campaigns", "Ouvrir les campagnes"),
        "note": tr(f"{scheduled} approved and scheduled. Nothing else sends without you.",
                   _plural(scheduled, "e-mail approuvé et programmé", "e-mails approuvés et programmés")
                   + ". Les autres envois nécessitent votre approbation."),
    }


def as_text(card: dict, language: str = "en") -> str:
    """The card as plain text, for a host that shows no cards."""
    lines = [card["title"] + ". " + card.get("subtitle", "")]
    lines += [f"- {label}: {value}" for value, label in card.get("stats", [])]
    lines += [f"* {i['title']}" + (f" ({i['detail']})" if i.get("detail") else "") for i in card.get("items", [])]
    lines.append(card.get("note") or _in_language(language,
        "Nothing sends until the user approves it in the dashboard.",
        "Les envois nécessitent l’approbation de l’utilisateur dans le tableau de bord."))
    lines.append(_in_language(language,
        "To open any of it: call dashboard_open with the page, and open the link in your browser pane.",
        "Pour afficher une page, appelez dashboard_open avec son nom et ouvrez le lien dans le volet du navigateur."))
    return "\n".join(lines)


# A card may post its click straight to the dashboard on this machine (see
# dashboard.navigate_card), for apps that don't pass its tool calls on.
CARD_CSP = {"connectDomains": ["http://127.0.0.1:*", "http://localhost:*"]}


def register(server, guarded, read) -> None:
    """Add the pane tool, the card tools and the card resources to ``server``."""

    async def with_go(card: dict) -> dict:
        """A card's pass and where to post it: it can only switch the page of
        a dashboard tab already open. Without one the card still works."""
        async def call(c):
            base, _ = await c._connection()
            made = await c.post("/api/navigate/pass")
            return {"url": base + made["path"], "pass": made["pass"]} if made.get("pass") else {}
        try:
            go = await guarded(call)
        except Exception:
            go = {}
        if go.get("pass") and go.get("url"):
            card["go"] = {"url": go["url"], "pass": go["pass"]}
        return card

    async def card_result(builder, *args) -> CallToolResult:
        # An embedded card knows the host's language. Plain-text-only hosts
        # use the language of the Sellbird installation instead.
        english = builder(*args)
        french = builder(*args, language="fr")
        english["localizations"] = {"fr": french}
        language = native_language()
        return _result(as_text(french if language == "fr" else english, language), await with_go(english))

    for key, uri in CARD_URIS.items():
        def make(uri=uri, key=key):
            @server.resource(uri, name=f"sellbird-{key}-card", mime_type=APP_MIME,
                             description=f"The Sellbird {key.replace('_', ' ')} card",
                             meta={"ui": {"prefersBorder": False, "csp": CARD_CSP}})
            def card_resource() -> str:
                return card_html()
        make()

    @server.tool()
    async def dashboard_open(page: str = "") -> CallToolResult:
        """Open the full Sellbird dashboard in your built-in browser or side panel, signed in.
        Open this in your built-in browser or side panel. `page` is optional: today,
        outbound (what waits for approval), replies, campaigns, signals, social, inbound
        (leads), texts, mentions, people, calendar, numbers, setup, suite, or person/<id>.
        The link works once, within two minutes. Never paste it anywhere else, and never
        ask the user for their dashboard token."""
        screen = page_for(page)
        if screen is None:
            return _result(f"'{page}' isn't a page. Use one of: " + ", ".join(sorted(set(PAGES) - {''})) + ", or person/<id>.",
                           {"ok": False})

        async def call(c):
            base, _ = await c._connection()
            made = await c.post("/api/pane/code")
            if not made.get("code"):
                return made
            return {"ok": True, "url": sign_in_link(base, made["code"], screen), "page": screen,
                    "expires_in": made.get("expires_in", 120)}
        got = await guarded(call)
        if not got.get("url"):
            message = got.get("message") or "Sellbird could not make a sign-in link."
            if "isn't running" in message:
                message += " Then call dashboard_open again."
            return _result(message, {"ok": False, "message": message})
        return _result(f"{OPEN_ADVICE}\n\n{got['url']}", {**got, "advice": OPEN_ADVICE})

    @server.tool()
    async def dashboard_navigate(page: str = "") -> CallToolResult:
        """Show a page in the Sellbird dashboard tab the user already has open (your
        browser pane or side panel, or their own browser). It only switches the page:
        nothing else changes. Answers whether a tab switched; if none is open, use
        dashboard_open. `page` as for dashboard_open."""
        screen = page_for(page)
        if screen is None:
            return _result(f"'{page}' isn't a page.", {"ok": False})
        got = await guarded(lambda c: c.post("/api/navigate", {"page": screen}, timeout=6.0))
        if got.get("ok") is False:
            return _result(got.get("message") or "Sellbird isn't reachable.", {"ok": False, "delivered": False})
        delivered = bool(got.get("delivered"))
        text = ("Showing it in the open Sellbird tab." if delivered else
                "No Sellbird dashboard tab is open. Call dashboard_open and open the link in your browser pane.")
        return _result(text, {"ok": True, "delivered": delivered, "open_tabs": _n(got.get("open_tabs")), "page": screen})

    @server.tool(meta={"ui": {"resourceUri": CARD_URIS["today"]}})
    async def show_today() -> CallToolResult:
        """Show the user's Today as a card: what needs them, what happened, the next thing.
        Hosts without cards get the same as text."""
        today = await read("/api/today")
        if today.get("ok") is False or today.get("error"):
            return _result(today.get("message") or today.get("error") or "Sellbird isn't reachable.", {"ok": False})
        suite = await read("/api/suite")
        # For the sparklines and the answer line: optional, the card works without them.
        numbers = await read("/api/numbers?days=14")
        report = await read("/api/agent/report?limit=1")
        return await card_result(today_card, today, suite, numbers if not numbers.get("error") else None,
                                 report if report.get("day") else None)

    @server.tool(meta={"ui": {"resourceUri": CARD_URIS["needs_you"]}})
    async def show_needs_you() -> CallToolResult:
        """Show what waits for the user's decision as a card: drafted emails and replies,
        conversations handed to them, new leads, posts and texts. Each has Review, which
        opens it in the dashboard; only the user can approve there."""
        outbox = await read("/api/outbox")
        if outbox.get("ok") is False:
            return _result(outbox.get("message") or "Sellbird isn't reachable.", {"ok": False})
        conversations = await read("/api/conversations")
        conversations = conversations.get("result", conversations) if isinstance(conversations, dict) else conversations
        return await card_result(needs_you_card, outbox, conversations, await read("/api/leads"),
                                 await read("/api/social"), await read("/api/texting"))

    @server.tool(meta={"ui": {"resourceUri": CARD_URIS["campaign"]}})
    async def show_campaign_report(campaign_id: str = "latest") -> CallToolResult:
        """Show one campaign's report as a card: emails sent, replies, meetings, and what
        waits for approval. `campaign_id` from campaigns_list, or "latest"."""
        report = await read(f"/api/campaigns/{quote(campaign_id or 'latest', safe='')}/report")
        if report.get("ok") is False or not report.get("id"):
            return _result(report.get("message") or "There is no such campaign.", {"ok": False})
        numbers = await read(f"/api/numbers?days=30&campaign={quote(str(report['id']), safe='')}")
        return await card_result(campaign_card, report, numbers if not numbers.get("error") else None)
