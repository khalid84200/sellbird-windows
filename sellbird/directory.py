"""A private address book. No network, CRM writes, scoring or campaign enrollment."""
import csv
import hashlib
import io
import json
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

MAX_BYTES = 8 * 1024 * 1024
PAGE = 25
FILE = "annuaire.sqlite3"
INBOX = "imports-annuaire"
EDIT = ("name", "title", "company", "domain", "size", "country", "city", "industry",
        "email", "phone", "linkedin", "notes", "company_city", "company_country", "company_phone")
FLAGS = ("replied", "bounced", "unsubscribed", "no_call")
FIELDS = (*EDIT, "campaign", "sent", "first", "last", "status", *FLAGS, "reply_at", "reply",
          "email_quality", "email_checked", "observed")
ORIGINAL_HEADERS = {
    "name": "Name|Full name|full_name|Nom complet|Nom", "first_name": "First name|Prénom", "last_name": "Last name",
    "title": "Job title|Poste|Fonction|Title", "company": "Company|Entreprise|Société|Company name",
    "domain": "Domain|Domaine|Site web|Site|Website", "size": "Company size|Effectif|Taille|# Employees",
    "country": "Country|Pays", "city": "City|Ville", "industry": "Industry|Secteur|Activité",
    "email": "Email|E-mail|Courriel|Adresse e-mail", "phone": "Phone|Téléphone|Tel|Work Direct Phone",
    "linkedin": "LinkedIn|LinkedIn URL|Person Linkedin Url", "notes": "Notes", "campaign": "Campaign|Campagne",
    "sent": "Emails sent|Envois", "first": "First email at|Premier envoi",
    "last": "Last email at|Dernier envoi", "status": "Status|Statut", "replied": "Replied|Réponse reçue",
    "bounced": "Bounced|Rebond|Email Bounced", "unsubscribed": "Unsubscribed|Désinscrit",
    "reply_at": "Last reply at|Date de réponse", "reply": "Last reply|Dernière réponse",
    "company_city": "Company City|Ville entreprise", "company_country": "Company Country|Pays entreprise",
    "company_phone": "Company Phone|Standard", "corporate_phone": "Corporate Phone",
    "no_call": "Do Not Call|Ne pas appeler", "was_sent": "Email Sent",
    "email_quality": "Email Status|Qualité e-mail",
    "email_checked": "Primary Email Last Verified At|Date de vérification",
    "observed": "Updated At|Date de relevé|Last Updated At",
    "inferred": "Secteur déduit",
}
# Additional suggestions must not preempt a recognized column in unattended imports.
EXTRA_HEADERS = {
    "name": "Contact Name|Nom et prénom|Prénom et nom|Person Name",
    "first_name": "First|Prénoms",
    "last_name": "Last|Surname|Nom de famille",
    "title": "Position|Job Position|Role|Intitulé de poste|Intitulé du poste|Profession",
    "company": "Organization|Organisation|Account|Account Name|Nom de l'entreprise|Nom de l’entreprise|Raison sociale|Employer|Employeur",
    "domain": "Company Domain|Company Website|Website URL|Site Internet|URL site|Site web entreprise",
    "size": "Employees|Employee Count|Headcount|Nb employés|Nombre d'employés|Taille entreprise",
    "country": "Person Country|Work Country|Pays du poste|Pays de travail",
    "city": "Person City|Work City|Localisation|Location|Ville du poste|Ville de travail",
    "industry": "Sector|Secteur d'activité|Secteur d’activité|Company Industry|Business Sector",
    "email": "Work Email|Business Email|User Email|Email Address|E-mail professionnel|Adresse email|Mail",
    "phone": "Direct Phone|Phone Number|Mobile|Mobile Phone|Direct Number|Téléphone direct|Numéro direct|Portable",
    "linkedin": "LinkedIn Profile|Linkedin Profile Url|Profile URL|Profil LinkedIn|URL LinkedIn|Social LinkedIn",
    "notes": "Note|Commentaire|Commentaires|Comments|Remarks",
    "company_city": "HQ City|Headquarters City|Ville du siège|Ville siège|City HQ",
    "company_country": "HQ Country|Headquarters Country|Pays du siège|Pays siège|Country HQ",
    "company_phone": "Switchboard|Main Phone|Office Phone|Téléphone entreprise|Téléphone standard|Numéro standard",
    "email_quality": "Email Verification|Email Validity|Verification Status|Statut e-mail|Statut email|Validité e-mail",
    "email_checked": "Verified At|Email Verified At|Vérifié le|Date vérification e-mail",
    "observed": "Last Modified|Modified At|Scraped At|Date mise à jour",
}
HEADERS = {k: "|".join(filter(None, (v, EXTRA_HEADERS.get(k)))) for k, v in ORIGINAL_HEADERS.items()}
IMPORT_TARGETS = tuple(HEADERS.keys())
COUNTRIES = {
    "maroc": "MA", "morocco": "MA", "المغرب": "MA",
    "france": "FR", "فرنسا": "FR",
    "belgique": "BE", "belgium": "BE", "belgie": "BE",
    "switzerland": "CH", "suisse": "CH", "schweiz": "CH",
    "united states": "US", "etats unis": "US", "etats-unis": "US", "usa": "US",
    "united kingdom": "GB", "royaume uni": "GB", "royaume-uni": "GB", "uk": "GB", "england": "GB", "angleterre": "GB",
    "germany": "DE", "allemagne": "DE", "deutschland": "DE",
    "spain": "ES", "espagne": "ES", "espana": "ES",
    "italy": "IT", "italie": "IT", "italia": "IT",
    "netherlands": "NL", "pays bas": "NL", "pays-bas": "NL", "holland": "NL", "hollande": "NL",
    "canada": "CA",
    "united arab emirates": "AE", "emirats arabes unis": "AE", "uae": "AE",
    "saudi arabia": "SA", "arabie saoudite": "SA",
    "tunisia": "TN", "tunisie": "TN", "تونس": "TN",
    "algeria": "DZ", "algerie": "DZ", "الجزائر": "DZ",
    "senegal": "SN",
    "ivory coast": "CI", "cote d'ivoire": "CI", "cote d ivoire": "CI",
    "luxembourg": "LU",
    "portugal": "PT",
    "poland": "PL", "pologne": "PL",
    "sweden": "SE", "suede": "SE",
    "india": "IN", "inde": "IN",
    "indonesia": "ID", "indonesie": "ID",
    "australia": "AU", "australie": "AU",
    "brazil": "BR", "bresil": "BR",
    "mexico": "MX", "mexique": "MX",
    "turkey": "TR", "turquie": "TR", "turkiye": "TR",
    "egypt": "EG", "egypte": "EG",
    "qatar": "QA",
    "ireland": "IE", "irlande": "IE",
    "austria": "AT", "autriche": "AT",
    "denmark": "DK", "danemark": "DK",
    "norway": "NO", "norvege": "NO",
    "finland": "FI", "finlande": "FI",
    "japan": "JP", "japon": "JP",
    "china": "CN", "chine": "CN",
    "singapore": "SG", "singapour": "SG",
    "south africa": "ZA", "afrique du sud": "ZA",
    "cameroon": "CM", "cameroun": "CM",
}
DRAFT_KINDS = ("commercial", "application")
ROLES = (
    ("maintenance manager", "responsable maintenance", "responsable de maintenance", "chef de maintenance",
     "مسؤول الصيانة", "مدير الصيانة", "الصيانة"),
    ("production manager", "responsable production", "responsable de production",
     "مسؤول الإنتاج", "مدير الإنتاج", "الإنتاج"),
    ("chief executive officer", "ceo", "pdg", "directeur general", "directrice generale", "المدير العام"),
    ("chief financial officer", "cfo", "directeur financier", "directrice financiere", "daf"),
    ("production director", "directeur de production", "directeur production", "directrice de production"),
    ("technical director", "directeur technique", "directrice technique", "responsable technique"),
    ("plant manager", "plant director", "directeur d'usine", "directeur usine",
     "directrice d'usine", "directrice usine", "directeur de site", "directrice de site"),
    ("hr manager", "human resources manager", "hr director", "head of hr",
     "responsable rh", "responsable des ressources humaines", "responsable ressources humaines",
     "directeur rh", "directeur des ressources humaines",
     "directrice rh", "directrice des ressources humaines", "drh",
     "rh", "hr", "مسؤول الموارد البشرية", "مدير الموارد البشرية", "الموارد البشرية"),
)


def fold(s):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", s.casefold())
                            if not unicodedata.combining(c)).split())


def country(s):
    return COUNTRIES.get(fold(s), s.upper())


MA_CITIES = {"kenitra": "Kénitra", "fes": "Fès", "meknes": "Meknès", "sale": "Salé",
             "tetouan": "Tétouan", "marrakesh": "Marrakech", "tangier": "Tanger",
             "casablanca": "Casablanca", "rabat": "Rabat", "oujda": "Oujda",
             "طنجة": "Tanger", "الدار البيضاء": "Casablanca", "الرباط": "Rabat",
             "فاس": "Fès", "مراكش": "Marrakech", "القنيطرة": "Kénitra",
             "مكناس": "Meknès", "تطوان": "Tétouan", "وجدة": "Oujda"}
SECTORS = {
    "automotive": "automobile", "building materials": "materiaux de construction",
    "food production": "agroalimentaire", "government administration": "administration publique",
    "mining & metals": "mines et metaux",
}


def clean_fields(row):
    for key in ("name", "title", "company", "industry", "city", "company_city"):
        row[key] = " ".join(row[key].split())
    for prefix in ("", "company_"):
        code = prefix + "country"
        city = prefix + "city"
        phone = prefix + "phone"
        row[code] = country(row[code])
        if row[code] == "MA":
            row[city] = MA_CITIES.get(fold(row[city]), row[city])
            digits = re.sub(r"[\s().-]", "", row[phone])
            match = re.fullmatch(r"(?:0|(?:\+|00)2120?)([5-7][0-9]{8})", digits)
            if match:
                row[phone] = "+212" + match[1]
    row["email"] = row["email"].lower()
    return row


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def normalize(values):
    row = {}
    for key in FIELDS:
        value = values.get(key, "")
        if not isinstance(value, str) or len(value) > (30000 if key in ("reply", "notes") else 512):
            raise ValueError("Format ou longueur de champ incorrect.")
        row[key] = value.strip().replace("\x00", "")
    clean_fields(row)
    if row["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", row["email"]):
        raise ValueError("Adresse e-mail incorrecte.")
    if row["domain"]:
        link = row["domain"]
        host = urlsplit(link if "://" in link else "//" + link).hostname or ""
        if "." not in host or not re.fullmatch(r"[\w.-]+", host):
            raise ValueError("Domaine incorrect.")
        row["domain"] = host.lower().removeprefix("www.")
    if not row["name"] and not row["company"]:
        raise ValueError("Indiquez un nom ou une entreprise.")
    if row["name"] and not row["email"] and not row["linkedin"]:
        raise ValueError("Ajoutez un e-mail ou un profil LinkedIn pour identifier la personne.")
    if row["linkedin"]:
        link = row["linkedin"]
        if "://" not in link:
            link = "https://" + link
        url = urlsplit(link)
        if (url.scheme not in ("http", "https")
                or not re.fullmatch(r"([\w-]+\.)*linkedin\.com", url.hostname or "")
                or not url.path.strip("/")):
            raise ValueError("Lien LinkedIn incorrect.")
        row["linkedin"] = "https://www.linkedin.com/" + url.path.strip("/")
    for key in FLAGS:
        flag = fold(row[key])
        if flag not in ("yes", "oui", "1", "true", "no", "non", "0", "false", ""):
            raise ValueError("Indicateur invalide. Utilisez oui ou non.")
        row[key] = "yes" if flag in ("yes", "oui", "1", "true") else "no"
    if row["sent"] and not re.fullmatch(r"\d{1,9}", row["sent"]):
        raise ValueError("Nombre d’envois incorrect.")
    row["sent"] = str(int(row["sent"] or 0))
    for key in ("last", "first", "reply_at", "email_checked", "observed"):
        if row[key]:
            try:
                dt = datetime.fromisoformat(row[key].replace("Z", "+00:00"))
                row[key] = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()
            except (ValueError, OverflowError):
                raise ValueError("Date invalide. Utilisez le format AAAA-MM-JJ.") from None
    if row["reply_at"] or row["reply"]:
        row["replied"] = "yes"
    if not row["email"]:
        row["email_quality"] = row["email_checked"] = ""
    return row


def _decode_csv_text(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Fichier trop volumineux (8 Mo maximum).")
    head = raw[:16]
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"MZ", b"\x7fELF", b"%PDF-", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")):
        raise ValueError("Fichier refusé : format binaire ou archive déguisée. Utilisez un CSV authentique.")
    if b"\x00" in raw[:65536]:
        raise ValueError("Fichier CSV refusé : contenu binaire détecté.")
    probe = raw[:2048].lstrip(b"\xef\xbb\xbf").decode("latin-1", errors="ignore")
    if re.match(r"^\s*(?:<!doctype|<html|<script|<svg|<\?xml)\b", probe, re.IGNORECASE):
        raise ValueError("Fichier CSV refusé : contenu HTML/XML ou script détecté.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def _open_csv_reader(text):
    # Only separators outside a quoted header field count, including multiline titles.
    counts = dict.fromkeys(",;\t", 0)
    quoted = False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        elif not quoted:
            if ch in "\r\n":
                break
            if ch in counts:
                counts[ch] += 1
    delimiter = max(counts, key=counts.get)
    return delimiter, csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)


def _strip_formula_quote(val):
    return val[1:] if re.match(r"^'[=+@\-\t\r\n]", val) else val


def _header_aliases(headers=HEADERS):
    return {fold(label): k for k, labels in headers.items() for label in labels.split("|")}


def _detect_columns(headers, *, unattended=False):
    keys = [fold(col) for col in headers]
    aliases = _header_aliases()
    detected = [aliases.get(key) for key in keys]
    if unattended:
        original = _header_aliases(ORIGINAL_HEADERS)
        preferred = {original[key] for key in keys if key in original}
        detected = [original.get(key) if target in preferred else target
                    for key, target in zip(keys, detected)]
    if "first_name" in detected and "last_name" not in detected and keys.count("nom") == 1:
        detected[keys.index("nom")] = "last_name"
    return detected


def validate_mapping(columns):
    """Validate resolved column target positions without silently choosing between conflicts."""
    issues = []
    positions = {}
    for idx, target in enumerate(columns):
        if target:
            positions.setdefault(target, []).append(idx)
    for target, idxs in positions.items():
        if len(idxs) > 1:
            for idx in idxs:
                issues.append({
                    "column": idx,
                    "code": "duplicate_target",
                    "message": "Plusieurs colonnes pointent vers le même champ. Choisissez une seule colonne ou sélectionnez Ignorer.",
                })
    if "name" in positions and ("first_name" in positions or "last_name" in positions):
        for key in ("name", "first_name", "last_name"):
            for idx in positions.get(key, ()):
                issues.append({
                    "column": idx,
                    "code": "incompatible_name",
                    "message": "N’associez pas Nom complet en même temps que Prénom ou Nom de famille.",
                })
    if "company_phone" in positions and "corporate_phone" in positions:
        for key in ("company_phone", "corporate_phone"):
            for idx in positions.get(key, ()):
                issues.append({
                    "column": idx,
                    "code": "incompatible_phone",
                    "message": "Choisissez une seule colonne pour le standard de l’entreprise.",
                })
    if not {"company", "name", "first_name", "last_name"}.intersection(positions):
        issues.append({
            "column": None,
            "code": "missing_identity",
            "message": "Associez au moins une colonne Entreprise, Nom complet, Prénom ou Nom de famille.",
        })
    elif ("company" not in positions
          and not {"email", "linkedin"}.intersection(positions)):
        issues.append({
            "column": None,
            "code": "missing_contact_key",
            "message": "Pour identifier une personne sans entreprise, associez aussi une colonne E-mail ou Lien LinkedIn.",
        })
    return issues


def resolve_columns(raw_headers, mapping=None):
    """Resolve column targets from auto-detection or an explicit user mapping."""
    if not raw_headers:
        raise ValueError("En-têtes manquants ou en double. Utilisez le modèle CSV.")
    if mapping is None:
        resolved = _detect_columns(raw_headers, unattended=True)
        known = [k for k in resolved if k]
        if len(known) != len(set(known)) or not {"company", "name", "last_name"}.intersection(known):
            raise ValueError("En-têtes manquants ou en double. Utilisez le modèle CSV.")
        return resolved

    if isinstance(mapping, list):
        if len(mapping) != len(raw_headers):
            raise ValueError("Le nombre de correspondances ne correspond pas aux colonnes du fichier.")
        entries = list(enumerate(mapping))
    elif isinstance(mapping, dict):
        entries = []
        for raw_key, value in mapping.items():
            if type(raw_key) is int:
                idx = raw_key
            elif isinstance(raw_key, str) and re.fullmatch(r"0|[1-9][0-9]{0,8}", raw_key):
                idx = int(raw_key)
            else:
                raise ValueError("Position de colonne invalide.")
            if not 0 <= idx < len(raw_headers):
                raise ValueError("Position de colonne hors limites.")
            entries.append((idx, value))
    else:
        raise ValueError("Correspondance de colonnes incorrecte.")

    resolved = [None] * len(raw_headers)
    for idx, value in entries:
        if value is None or value == "":
            resolved[idx] = None
        elif isinstance(value, str) and value in IMPORT_TARGETS:
            resolved[idx] = value
        else:
            raise ValueError("Champ de destination invalide.")

    issues = validate_mapping(resolved)
    if issues:
        raise ValueError(issues[0]["message"])
    return resolved


def _prior_import(db, digest, raw):
    previous = db.execute("SELECT report FROM imports WHERE digest=?", (digest,)).fetchone()
    if previous:
        return previous
    # Previous desktop versions converted Windows CSVs to plain UTF-8 before upload.
    normalized = _decode_csv_text(raw).encode("utf-8")
    if normalized != raw:
        return db.execute("SELECT report FROM imports WHERE digest=?",
                          (hashlib.sha256(normalized).hexdigest(),)).fetchone()


def inspect_csv(path, raw):
    """Read-only CSV column inspection with plain-text samples. Never creates or writes the DB."""
    digest = hashlib.sha256(raw).hexdigest()
    known = False
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            has_table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='imports'"
            ).fetchone()
            if has_table:
                known = _prior_import(db, digest, raw) is not None
    text = _decode_csv_text(raw)
    try:
        delimiter, reader = _open_csv_reader(text)
        raw_headers = next(reader, None)
        if not raw_headers or not any(h.strip() for h in raw_headers):
            raise ValueError("Le fichier ne contient aucun en-tête CSV.")
        samples = [""] * len(raw_headers)
        seen_rows = 0
        for cells in reader:
            if not any(v.strip() for v in cells):
                continue
            seen_rows += 1
            for idx, val in enumerate(cells[:len(raw_headers)]):
                if not samples[idx] and val.strip():
                    cleaned = " ".join(_strip_formula_quote(val).replace("\x00", "").split())
                    samples[idx] = cleaned[:80] + ("…" if len(cleaned) > 80 else "")
            if seen_rows >= 5 or all(samples):
                break
    except (csv.Error, UnicodeError):
        raise ValueError("CSV illisible. Enregistrez-le en UTF-8 avec des colonnes régulières.") from None
    detected = _detect_columns(raw_headers)
    issues = validate_mapping(detected)
    # A company alone can be valid, but don't skip review when unknown columns
    # might contain the only person or contact identifiers.
    review = None in detected and not {"name", "first_name", "last_name", "email", "linkedin"}.intersection(detected)
    return {
        "delimiter": delimiter,
        "known": known,
        "digest": digest,
        "column_count": len(raw_headers),
        "columns": [
            {
                "index": idx,
                "header": header,
                "sample": samples[idx],
                "detected": detected[idx] or "",
            }
            for idx, header in enumerate(raw_headers)
        ],
        "issues": issues,
        "auto_ready": not issues and not known and not review,
    }


def parse_csv(raw, *, column_info=None, mapping=None):
    text = _decode_csv_text(raw)
    _, reader = _open_csv_reader(text)
    raw_headers = next(reader, [])
    columns = resolve_columns(raw_headers, mapping=mapping)
    known = [k for k in columns if k]
    if column_info is not None:
        column_info["recognized"] = known
        column_info["ignored"] = len(columns) - len(known)
    for cells in reader:
        if not any(v.strip() for v in cells):
            continue
        if reader.line_num > 20001 or len(cells) != len(columns):
            raise ValueError(f"Ligne {reader.line_num} incorrecte ou limite de 20 000 lignes dépassée.")
        values = {k: _strip_formula_quote(v) for k, v in zip(columns, cells) if k}
        if not values.get("name"):
            values["name"] = " ".join(values.get(k, "") for k in ("first_name", "last_name"))
        if not values.get("company_phone"):
            values["company_phone"] = values.get("corporate_phone", "")
        if fold(values.get("inferred", "")) in ("oui", "yes"):
            values["industry"] = ""
        if not values.get("sent") and fold(values.get("was_sent", "")) in ("yes", "true", "1", "oui"):
            values["sent"] = "1"
        try:
            yield normalize(values)
        except ValueError as exc:
            raise ValueError(f"Ligne {reader.line_num} · {exc}") from None


@contextmanager
def connect(path, write=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS cards (
              id INTEGER PRIMARY KEY, email TEXT, profile TEXT, business TEXT,
              payload TEXT NOT NULL, locked TEXT NOT NULL, source TEXT NOT NULL, updated TEXT NOT NULL,
              keywords TEXT NOT NULL, role TEXT NOT NULL, city TEXT NOT NULL, industry TEXT NOT NULL,
              country TEXT NOT NULL, company TEXT NOT NULL, contact_state TEXT NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS cards_email ON cards(email) WHERE email IS NOT NULL;
            CREATE UNIQUE INDEX IF NOT EXISTS cards_profile ON cards(profile) WHERE profile IS NOT NULL;
            CREATE UNIQUE INDEX IF NOT EXISTS cards_business ON cards(business) WHERE business IS NOT NULL;
            CREATE INDEX IF NOT EXISTS cards_country ON cards(country,company);
            CREATE TABLE IF NOT EXISTS imports (
              digest TEXT PRIMARY KEY, source TEXT NOT NULL, imported TEXT NOT NULL, report TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS private_work (
              card_id INTEGER PRIMARY KEY REFERENCES cards(id) ON DELETE CASCADE,
              saved INTEGER NOT NULL DEFAULT 0, draft TEXT NOT NULL DEFAULT '',
              revision INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS private_drafts (
              card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
              kind TEXT NOT NULL CHECK(kind IN ('commercial', 'application')),
              draft TEXT NOT NULL DEFAULT '',
              revision INTEGER NOT NULL DEFAULT 1,
              PRIMARY KEY (card_id, kind));
            CREATE TABLE IF NOT EXISTS maintenance (
              key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS community_sync_queue (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              operation_id TEXT NOT NULL UNIQUE,
              batch_id TEXT NOT NULL,
              scope_kind TEXT NOT NULL CHECK(scope_kind IN ('member', 'visitor')),
              owner_user_id TEXT NOT NULL DEFAULT '',
              owner_team_id TEXT NOT NULL DEFAULT '',
              service_url TEXT NOT NULL DEFAULT '',
              source_code TEXT NOT NULL DEFAULT 'user_import_lodege_pro_v1',
              payload_json TEXT NOT NULL,
              row_count INTEGER NOT NULL DEFAULT 0,
              status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'syncing', 'synced', 'needs_correction', 'cancelled')),
              attempts INTEGER NOT NULL DEFAULT 0,
              next_retry_at TEXT NOT NULL DEFAULT '',
              last_error_code TEXT NOT NULL DEFAULT '',
              last_error_message TEXT NOT NULL DEFAULT '',
              server_batch_id TEXT NOT NULL DEFAULT '',
              server_counters_json TEXT NOT NULL DEFAULT '{}',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              synced_at TEXT NOT NULL DEFAULT '');
            CREATE INDEX IF NOT EXISTS idx_csq_status_retry ON community_sync_queue(status, next_retry_at);
            CREATE INDEX IF NOT EXISTS idx_csq_batch ON community_sync_queue(batch_id);
            CREATE TABLE IF NOT EXISTS personal_lists (
              id TEXT PRIMARY KEY,
              name TEXT NOT NULL,
              name_norm TEXT NOT NULL UNIQUE,
              revision INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS personal_list_members (
              list_id TEXT NOT NULL REFERENCES personal_lists(id) ON DELETE CASCADE,
              card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
              added_at TEXT NOT NULL,
              PRIMARY KEY (list_id, card_id));
            CREATE INDEX IF NOT EXISTS idx_plm_card ON personal_list_members(card_id, list_id);
            CREATE TABLE IF NOT EXISTS personal_tags (
              id TEXT PRIMARY KEY,
              name TEXT NOT NULL,
              name_norm TEXT NOT NULL UNIQUE,
              revision INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS personal_card_tags (
              tag_id TEXT NOT NULL REFERENCES personal_tags(id) ON DELETE CASCADE,
              card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
              added_at TEXT NOT NULL,
              PRIMARY KEY (tag_id, card_id));
            CREATE INDEX IF NOT EXISTS idx_pct_card ON personal_card_tags(card_id, tag_id);
            CREATE TABLE IF NOT EXISTS saved_searches (
              id TEXT PRIMARY KEY,
              scope TEXT NOT NULL CHECK(scope IN ('local', 'catalog')),
              name TEXT NOT NULL,
              name_norm TEXT NOT NULL,
              criteria_json TEXT NOT NULL,
              revision INTEGER NOT NULL DEFAULT 1,
              last_run_at TEXT NOT NULL DEFAULT '',
              last_total INTEGER NOT NULL DEFAULT 0,
              last_snapshot_json TEXT NOT NULL DEFAULT '{}',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(scope, name_norm));
            CREATE INDEX IF NOT EXISTS idx_saved_searches_scope ON saved_searches(scope, updated_at DESC);
        """)
        db.create_function("sb_seniority", 1, _classify_seniority, deterministic=True)
        db.create_function("sb_department", 1, _classify_department, deterministic=True)
        db.create_function("sb_size_band", 1, _size_bucket, deterministic=True)
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def identity(row):
    email = row["email"] or None
    profile = row["linkedin"].casefold() or None
    business = None
    if not email and not profile:
        business = json.dumps([fold(row[k]) for k in ("company", "country", "city")])
    return email, profile, business


def state(row):
    if row["unsubscribed"] == "yes":
        return "blocked"
    if row["bounced"] == "yes":
        return "bounce"
    if row["replied"] == "yes":
        return "reply"
    return "sent" if int(row.get("sent") or 0) or row["last"] or row["first"] else "unknown"


def unpack(record):
    # 0.5.12 stored a shorter JSON object. Reading an old card never rewrites it.
    return {**dict.fromkeys(FIELDS, ""), "no_call": "no", **json.loads(record["payload"])}


def newer(incoming, previous):
    if not previous:
        return True
    return bool(incoming) and datetime.fromisoformat(incoming) >= datetime.fromisoformat(previous)


def firm_key(row):
    return tuple(fold(row[key]) for key in ("company", "domain", "country"))


def save(db, values, source, manual_id=None, version=""):
    """Email or LinkedIn, never a person's name or employer alone."""
    row = normalize(values) if manual_id is not None else values
    ids = identity(row)
    hits = db.execute("SELECT * FROM cards WHERE email=? OR profile=? OR business=?", ids).fetchall()
    locked = set()
    if manual_id is not None:
        existing = db.execute("SELECT * FROM cards WHERE id=?", (manual_id,)).fetchone()
        if any(hit["id"] != manual_id for hit in hits):
            raise ValueError("Cette fiche existe déjà. Ouvrez-la pour la modifier.")
        if manual_id and (not existing or existing["updated"] != version):
            raise ValueError("Fiche modifiée entre-temps. Rouvrez-la avant de corriger.")
        old = unpack(existing) if existing else {}
        locked = set(json.loads(existing["locked"])) if existing else set()
        locked.update(k for k in EDIT if old.get(k, "") != row[k])
        row = normalize({**old, **{k: row[k] for k in EDIT}})
        if existing:
            source = existing["source"]
            if row["email"] != old["email"]:
                row["email_quality"] = row["email_checked"] = ""
            if old.get("derived_sector") and row["industry"] == old["industry"]:
                row["derived_sector"] = True
    else:
        if len(hits) > 1:
            return "conflicts"
        existing = hits[0] if hits else None
        if existing:
            old = unpack(existing)
            if any(old[k] and row[k] and old[k].casefold() != row[k].casefold() for k in ("email", "linkedin")):
                return "conflicts"
            if (old["name"] and row["name"] and fold(old["name"]) != fold(row["name"])
                    and not (ids[1] and ids[1] == existing["profile"])):
                return "conflicts"
            locked = set(json.loads(existing["locked"]))
            fresh = (newer(row["observed"], old["observed"]) if old["observed"] or row["observed"]
                     else newer(row["last"], old["last"]))
            merged = dict(old)
            for key, val in row.items():
                if not val or key in locked or key in ("email_quality", "email_checked"):
                    continue
                if key in FLAGS:
                    if val == "yes":
                        merged[key] = val
                elif key == "sent":
                    merged[key] = str(max(int(old[key]), int(val)))
                elif key == "first":
                    merged[key] = val if not old[key] or newer(old[key], val) else old[key]
                elif key == "last":
                    if newer(val, old[key]):
                        merged[key] = val
                elif key in ("reply", "reply_at"):
                    if newer(row["reply_at"], old["reply_at"]):
                        merged[key] = val
                elif key == "industry" and merged.get("derived_sector") and firm_key(row) == firm_key(old):
                    merged.pop("derived_sector")
                    merged[key] = val
                elif not old[key] or fresh:
                    merged[key] = val
            if (row["email"] and row["email"] == merged["email"] and row["email_quality"]
                    and newer(row["email_checked"], old["email_checked"])
                    and (row["email_checked"] or fresh or not old["email_quality"])):
                merged["email_quality"] = row["email_quality"]
                merged["email_checked"] = row["email_checked"]
            if row["company"] and old["company"] and fold(row["company"]) != fold(old["company"]):
                for key in ("industry", "domain", "company_phone", "company_city", "company_country", "size"):
                    if key not in locked:
                        merged[key] = row[key] if fresh else old[key]
                if fresh:
                    merged.pop("derived_sector", None)
            if merged == old:
                return "unchanged"
            row = merged
    write_card(db, existing, row, locked, source)
    return "updated" if existing else "added"


def write_card(db, existing, row, locked, source):
    # The updated value doubles as the optimistic lock. A short clock tick or
    # backwards correction must never make an earlier edit valid again.
    updated = timestamp()
    if existing:
        previous = datetime.fromisoformat(existing["updated"])
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
        if datetime.fromisoformat(updated) <= previous:
            updated = (previous.astimezone(timezone.utc) + timedelta(microseconds=1)).isoformat(timespec="microseconds")
    data = dict(zip(("email", "profile", "business"), identity(row)))
    data.update(payload=json.dumps(row, ensure_ascii=False), locked=json.dumps(sorted(locked)),
                source=source, updated=updated, keywords=fold(" ".join(row[k] for k in EDIT)),
                role=fold(row["title"]), city=fold(row["city"]), industry=fold(row["industry"]),
                country=row["country"], company=fold(row["company"]), contact_state=state(row))
    if existing:
        db.execute("UPDATE cards SET " + ",".join(f"{k}=?" for k in data) + " WHERE id=?",
                   (*data.values(), existing["id"]))
    else:
        db.execute(f"INSERT INTO cards ({','.join(data)}) VALUES ({','.join('?' for _ in data)})",
                   tuple(data.values()))


def repair(db):
    """Only propagate one unambiguous sector from the same named local firm.

    Never propagate personal fields. Computed sectors are not themselves evidence.
    A new contradiction withdraws an inference. Human corrections have priority.
    """
    sectors = {}
    for record in db.execute("SELECT payload FROM cards WHERE industry<>''"):
        row = json.loads(record[0])
        firm = firm_key(row)
        if all(firm) and not row.get("derived_sector"):
            sectors.setdefault(firm, {})[fold(row["industry"])] = row["industry"]
    count = 0
    for record in db.execute("SELECT * FROM cards ORDER BY id"):
        row = unpack(record)
        old = row.copy()
        locked = set(json.loads(record["locked"]))
        clean_fields(row)
        for key in locked:
            if key in old:
                row[key] = old[key]
        if "industry" not in locked and (not row["industry"] or row.get("derived_sector")):
            evidence = sectors.get(firm_key(row), {})
            if len(evidence) == 1:
                row["industry"] = next(iter(evidence.values()))
                row["derived_sector"] = True
            elif row.pop("derived_sector", False):
                row["industry"] = ""
        if row == old:
            continue
        try:
            write_card(db, record, row, locked, record["source"])
        except sqlite3.IntegrityError:
            # A spelling correction must never merge two business-only cards.
            continue
        count += 1
    return count


def ingest(path, raw, source, preview=False, modified=None, mapping=None):
    digest = hashlib.sha256(raw).hexdigest()
    report = dict(added=0, updated=0, unchanged=0, conflicts=0, rows=0, ma=0, replied=0, sent=0,
                  corrected=0, conflict_rows=[], without_email=0, estimated=0, verified=0)
    with connect(path, True) as db:
        prior = _prior_import(db, digest, raw)
        if prior:
            previous = json.loads(prior[0])
            return {**previous, "added": 0, "updated": 0, "corrected": 0,
                    "unchanged": previous["rows"] - previous["conflicts"], "known": True}
        try:
            for row in parse_csv(raw, column_info=report if preview else None, mapping=mapping):
                if not row["observed"] and modified and 0 < modified <= time.time() + 300:
                    row["observed"] = datetime.fromtimestamp(modified, timezone.utc).isoformat()
                report["rows"] += 1
                report["ma"] += row["country"] == "MA"
                report["replied"] += row["replied"] == "yes"
                report["sent"] += bool(int(row["sent"]) or row["last"] or row["first"])
                report["without_email"] += not row["email"]
                report["estimated"] += fold(row["email_quality"]) == "extrapolated"
                report["verified"] += bool(row["email"]) and fold(row["email_quality"]) == "verified"
                result = save(db, row, source)
                report[result] += 1
                if result == "conflicts" and len(report["conflict_rows"]) < 20:
                    report["conflict_rows"].append(report["rows"])
        except (csv.Error, UnicodeError):
            raise ValueError("CSV illisible. Enregistrez-le en UTF-8 avec des colonnes régulières.") from None
        if not report["rows"]:
            raise ValueError("Le fichier ne contient aucune fiche.")
        report["corrected"] = repair(db)
        if preview:
            db.rollback()
        else:
            db.execute("INSERT INTO imports VALUES (?,?,?,?)", (digest, source, timestamp(), json.dumps(report)))
    return report


def saved_titles(path):
    """Offer only job titles, without exporting contact details to the picker."""
    if not path.is_file():
        return []
    with connect(path) as db:
        rows = db.execute("""
            SELECT min(json_extract(payload, '$.title')) AS title
            FROM cards WHERE role <> '' AND length(role) <= 120
              AND instr(role, ';') = 0 AND instr(role, '@') = 0
            GROUP BY role ORDER BY count(*) DESC, role LIMIT 2000
        """)
        return [record["title"] for record in rows if record["title"]]


def _role_norm(text):
    return fold(text).replace("’", "'")


@contextmanager
def _work_transaction(path):
    # Old clients write bookmark + commercial text together. Their revision
    # must advance on either change. Modern bookmark edits have their own clock.
    with connect(path, True) as db:
        if not any(col["name"] == "bookmark_revision" for col in db.execute("PRAGMA table_info(private_work)")):
            db.execute("ALTER TABLE private_work ADD COLUMN bookmark_revision INTEGER")
        yield db


def save_private_work(path, body):
    """Personal follow-up only. Never mixed into card payloads, imports or outbound mail."""
    ident = body.get("id")
    if type(ident) is not int or not 0 < ident < 2**63:
        raise ValueError("Sélection ou brouillon invalide.")
    has_saved = "saved" in body
    has_draft = "draft" in body
    has_kind = "draft_kind" in body

    # Mode 1: favorite-only toggle (never overwrites any draft).
    if has_saved and not has_draft and not has_kind:
        saved, revision = body.get("saved"), body.get("revision")
        if type(saved) is not bool or type(revision) is not int or revision < 0:
            raise ValueError("Sélection ou brouillon invalide.")
        with _work_transaction(path) as db:
            current = db.execute(
                "SELECT c.updated, COALESCE(w.bookmark_revision,w.revision,0) FROM cards c "
                "LEFT JOIN private_work w ON w.card_id=c.id WHERE c.id=?", (ident,)
            ).fetchone()
            if not current or current[0] != body.get("updated") or current[1] != revision:
                raise ValueError("Cette fiche a changé. Conservez votre texte et rouvrez la fiche.")
            old_work = db.execute("SELECT draft, revision FROM private_work WHERE card_id=?", (ident,)).fetchone()
            old_draft, old_rev = (old_work[0], old_work[1]) if old_work else ("", 0)
            db.execute(
                "INSERT OR IGNORE INTO private_drafts(card_id,kind,draft,revision) VALUES (?,'commercial',?,?)",
                (ident, old_draft, old_rev),
            )
            db.execute(
                "INSERT INTO private_work(card_id,saved,draft,revision,bookmark_revision) VALUES (?,?,'',1,1) "
                "ON CONFLICT(card_id) DO UPDATE SET saved=excluded.saved, "
                "bookmark_revision=COALESCE(private_work.bookmark_revision,private_work.revision)+1, "
                "revision=private_work.revision+1", (ident, int(saved))
            )
        return {"revision": revision + 1, "saved": saved}

    # Mode 2: typed draft save (commercial or spontaneous application, independent revisions).
    if has_kind:
        draft_kind = body.get("draft_kind")
        draft = body.get("draft")
        draft_revision = body.get("draft_revision", body.get("revision"))
        if (draft_kind not in DRAFT_KINDS or type(draft_revision) is not int or draft_revision < 0
                or not isinstance(draft, str) or len(draft) > 10000):
            raise ValueError("Sélection ou brouillon invalide.")
        with _work_transaction(path) as db:
            card = db.execute("SELECT updated FROM cards WHERE id=?", (ident,)).fetchone()
            if not card or card[0] != body.get("updated"):
                raise ValueError("Cette fiche a changé. Conservez votre texte et rouvrez la fiche.")
            work = db.execute("SELECT saved, draft, revision FROM private_work WHERE card_id=?", (ident,)).fetchone()
            existing_draft = db.execute(
                "SELECT draft, revision FROM private_drafts WHERE card_id=? AND kind=?", (ident, draft_kind)
            ).fetchone()
            if existing_draft:
                current_rev = existing_draft[1]
            elif draft_kind == "commercial":
                current_rev = work[2] if work else 0
            else:
                current_rev = 0
            if current_rev != draft_revision:
                raise ValueError("Ce brouillon a changé entre-temps. Conservez votre texte et rouvrez la fiche.")
            new_rev = current_rev + 1
            db.execute(
                "INSERT INTO private_drafts(card_id,kind,draft,revision) VALUES (?,?,?,?) "
                "ON CONFLICT(card_id,kind) DO UPDATE SET draft=excluded.draft, revision=excluded.revision",
                (ident, draft_kind, draft, new_rev),
            )
            work_rev = work[2] if work else 0
            if draft_kind == "commercial":
                db.execute(
                    "INSERT INTO private_work(card_id,saved,draft,revision,bookmark_revision) VALUES (?,0,?,1,0) "
                    "ON CONFLICT(card_id) DO UPDATE SET draft=excluded.draft, "
                    "bookmark_revision=COALESCE(private_work.bookmark_revision,private_work.revision), "
                    "revision=private_work.revision+1", (ident, draft)
                )
                work_rev += 1
        return {"draft_kind": draft_kind, "draft_revision": new_rev, "revision": work_rev}

    # Mode 3: legacy contract (no draft_kind) keeps commercial behavior intact.
    saved, draft, revision = body.get("saved"), body.get("draft"), body.get("revision")
    if (type(saved) is not bool or type(revision) is not int or revision < 0
            or not isinstance(draft, str) or len(draft) > 10000):
        raise ValueError("Sélection ou brouillon invalide.")
    with _work_transaction(path) as db:
        current = db.execute(
            "SELECT c.updated, COALESCE(w.revision,0) FROM cards c "
            "LEFT JOIN private_work w ON w.card_id=c.id WHERE c.id=?", (ident,)
        ).fetchone()
        if not current or current[0] != body.get("updated") or current[1] != revision:
            raise ValueError("Cette fiche a changé. Conservez votre texte et rouvrez la fiche.")
        db.execute(
            "INSERT INTO private_work(card_id,saved,draft) VALUES (?,?,?) "
            "ON CONFLICT(card_id) DO UPDATE SET saved=excluded.saved, draft=excluded.draft, "
            "bookmark_revision=COALESCE(private_work.bookmark_revision,private_work.revision)+1, "
            "revision=private_work.revision+1", (ident, int(saved), draft)
        )
        db.execute(
            "UPDATE private_drafts SET draft=?, revision=revision+1 WHERE card_id=? AND kind='commercial'",
            (draft, ident),
        )
    return {"revision": revision + 1}


def _city_groups():
    return tuple({fold(k), fold(v)} for k, v in MA_CITIES.items() if fold(k) != fold(v))


def _sector_groups():
    return tuple({fold(en), fold(fr)} for en, fr in SECTORS.items())


def filters(params):
    parts, args = [], []
    if params.get("saved"):
        parts.append("id IN (SELECT card_id FROM private_work WHERE saved=1)")
    list_id = params.get("list_id")
    if isinstance(list_id, str) and list_id.strip():
        parts.append("id IN (SELECT card_id FROM personal_list_members WHERE list_id=?)")
        args.append(list_id.strip())
    raw_tags = params.get("tag_ids")
    if isinstance(raw_tags, (list, tuple)):
        tag_ids = []
        seen_t = set()
        for t in raw_tags:
            if isinstance(t, str) and t.strip() and t.strip() not in seen_t:
                seen_t.add(t.strip())
                tag_ids.append(t.strip())
        if tag_ids:
            tag_mode = "any" if params.get("tag_mode") == "any" else "all"
            if tag_mode == "any":
                slots = ",".join("?" for _ in tag_ids)
                parts.append(f"id IN (SELECT card_id FROM personal_card_tags WHERE tag_id IN ({slots}))")
                args.extend(tag_ids)
            else:
                for tid in tag_ids:
                    parts.append("id IN (SELECT card_id FROM personal_card_tags WHERE tag_id=?)")
                    args.append(tid)
    if params.get("country"):
        parts.append("country=?")
        args.append(country(params["country"]))
    if params.get("state"):
        parts.append("contact_state=?")
        args.append(params["state"])
    entity = params.get("entity")
    if entity == "people":
        parts.append("(coalesce(trim(json_extract(payload,'$.name')),'')<>'' OR email IS NOT NULL OR profile IS NOT NULL)")
    elif entity == "companies":
        parts.append("coalesce(trim(company),'')<>''")
    for key in ("keywords", "role", "city", "industry", "company"):
        if key == "role" and entity == "companies":
            continue
        terms = {fold(v) for v in params.get(key, "").split(";") if fold(v)}
        if key == "role" and terms:
            norm_terms = {_role_norm(t) for t in terms}
            for group in ROLES:
                norm_group = {_role_norm(g) for g in group}
                if norm_terms.intersection(norm_group):
                    terms.update(group)
            # Match both straight and curly apostrophes against stored rows.
            apostrophe_variants = set()
            for t in terms:
                if "'" in t:
                    apostrophe_variants.add(t.replace("'", "’"))
                if "’" in t:
                    apostrophe_variants.add(t.replace("’", "'"))
            terms.update(apostrophe_variants)
        if key == "city" and terms:
            for group in _city_groups():
                if terms.intersection(group):
                    terms.update(group)
        if key == "industry" and terms:
            for group in _sector_groups():
                if any(t in alias for t in terms for alias in group):
                    terms.update(group)
        if terms:
            parts.append("(" + " OR ".join(f"instr({key},?)" for _ in terms) + ")")
            args.extend(sorted(terms))
    if params.get("missing"):
        parts.append("(city='' OR industry='')")
    if params.get("profile"):
        parts.append("profile IS NOT NULL")
    if params.get("quality") == "missing":
        parts.append("email IS NULL")
    elif params.get("quality") == "estimated":
        parts.append("lower(json_extract(payload,'$.email_quality')) IN ('extrapolated','guess')")
    elif params.get("quality") == "verified":
        parts.append("lower(json_extract(payload,'$.email_quality'))='verified' AND email IS NOT NULL")
    elif params.get("quality") == "risky":
        parts.append("lower(json_extract(payload,'$.email_quality'))='risky' AND email IS NOT NULL")
    elif params.get("quality") == "invalid":
        parts.append("(lower(json_extract(payload,'$.email_quality'))='invalid' OR contact_state='bounce')")
    elif params.get("quality") == "unverified":
        parts.append("email IS NOT NULL AND coalesce(trim(lower(json_extract(payload,'$.email_quality'))),'') IN ('','unverified') AND contact_state<>'bounce'")
    elif params.get("quality") == "inferred":
        parts.append("json_extract(payload,'$.derived_sector')=1")
    seniority = str(params.get("seniority") or "").strip().lower()
    if seniority in SENIORITY_VALUES:
        parts.append("sb_seniority(role)=?")
        args.append(seniority)
    department = str(params.get("department") or "").strip().lower()
    if department in DEPARTMENT_VALUES:
        parts.append("sb_department(role)=?")
        args.append(department)
    size_band = str(params.get("size_band") or "").strip()
    if size_band in SIZE_BAND_VALUES:
        parts.append("sb_size_band(coalesce(json_extract(payload,'$.size'),''))=?")
        args.append(size_band)
    freshness = params.get("freshness_days")
    if freshness not in (None, "", 0, "0"):
        try:
            days = int(freshness)
        except (TypeError, ValueError):
            days = 0
        if days in FRESHNESS_DAYS_VALUES:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            parts.append("coalesce(nullif(json_extract(payload,'$.observed'),''), updated) >= ?")
            args.append(cutoff)
    tech = fold(str(params.get("technology") or ""))
    if tech:
        parts.append("instr(lower(coalesce(json_extract(payload,'$.technologies'),'')), ?) > 0")
        args.append(tech)
    return (" AND ".join(parts) or "1"), args


def search(path, params, export=False):
    where, args = filters(params)
    with connect(path) as db:
        query = f"SELECT * FROM cards WHERE {where} ORDER BY company, id"
        if export:
            return export_csv(db.execute(query, args))
        stats = dict(db.execute(f"""SELECT count(*) total, count(DISTINCT nullif(company,'')) companies,
            count(CASE WHEN json_extract(payload,'$.replied')='yes' THEN 1 END) replies,
            count(CASE WHEN city='' OR industry='' THEN 1 END) missing,
            count(CASE WHEN city<>'' THEN 1 END) cities, count(CASE WHEN industry<>'' THEN 1 END) industries
            FROM cards WHERE {where}""", args).fetchone())
        page = min(max(1, params.get("page", 1)), max(1, (stats["total"] + PAGE - 1) // PAGE))
        items = []
        page_rows = db.execute(query + " LIMIT ? OFFSET ?", (*args, PAGE, (page-1) * PAGE)).fetchall()
        followups = {}
        card_lists = {}
        card_tags = {}
        if page_rows:
            ids = [row["id"] for row in page_rows]
            slots = ",".join("?" for _ in ids)
            work_rows = {row["card_id"]: dict(row) for row in db.execute(
                f"SELECT * FROM private_work WHERE card_id IN ({slots})", ids)}
            draft_rows = {}
            for row in db.execute(
                f"SELECT card_id, kind, draft, revision FROM private_drafts WHERE card_id IN ({slots})", ids
            ):
                draft_rows.setdefault(row["card_id"], {})[row["kind"]] = {
                    "draft": row["draft"], "revision": row["revision"]
                }
            for row in db.execute(
                f"SELECT m.card_id, l.id, l.name, l.revision FROM personal_list_members m "
                f"JOIN personal_lists l ON l.id=m.list_id "
                f"WHERE m.card_id IN ({slots}) ORDER BY l.name_norm, l.id",
                ids,
            ):
                card_lists.setdefault(row["card_id"], []).append(
                    {"id": row["id"], "name": row["name"], "revision": row["revision"]}
                )
            for row in db.execute(
                f"SELECT ct.card_id, t.id, t.name, t.revision FROM personal_card_tags ct "
                f"JOIN personal_tags t ON t.id=ct.tag_id "
                f"WHERE ct.card_id IN ({slots}) ORDER BY t.name_norm, t.id",
                ids,
            ):
                card_tags.setdefault(row["card_id"], []).append(
                    {"id": row["id"], "name": row["name"], "revision": row["revision"]}
                )
            for cid in work_rows.keys() | draft_rows.keys():
                w = work_rows.get(cid)
                dr = draft_rows.get(cid, {})
                saved = w["saved"] if w else 0
                work_rev = w["revision"] if w else 0
                comm = dr.get("commercial") or {"draft": w["draft"] if w else "", "revision": work_rev}
                app = dr.get("application") or {"draft": "", "revision": 0}
                followups[cid] = {
                    "card_id": cid,
                    "saved": saved,
                    "draft": comm["draft"],
                    "revision": work_rev,
                    "bookmark_revision": w["bookmark_revision"] if w and w.get("bookmark_revision") is not None else work_rev,
                    "drafts": {"commercial": comm, "application": app},
                }
        for record in page_rows:
            cid = record["id"]
            items.append({**unpack(record), "personal": followups.get(cid),
                          "lists": card_lists.get(cid, []), "tags": card_tags.get(cid, []),
                          "id": cid, "state": record["contact_state"],
                          "updated": record["updated"], "source": record["source"], "locked": json.loads(record["locked"])})
        favorites_count = db.execute("SELECT count(*) FROM private_work WHERE saved=1").fetchone()[0]
        personal_lists = _fetch_personal_lists(db)
        personal_tags = _fetch_personal_tags(db)
        cov_row = db.execute("""
            SELECT count(*) AS total_cards,
                   count(CASE WHEN role<>'' THEN 1 END) AS with_role,
                   count(CASE WHEN coalesce(trim(json_extract(payload,'$.size')),'')<>'' THEN 1 END) AS with_size,
                   count(CASE WHEN email IS NOT NULL THEN 1 END) AS with_email,
                   count(CASE WHEN lower(json_extract(payload,'$.email_quality'))='verified' AND email IS NOT NULL THEN 1 END) AS with_verified_email,
                   count(CASE WHEN coalesce(nullif(json_extract(payload,'$.observed'),''), updated)<>'' THEN 1 END) AS with_observed_or_updated,
                   count(CASE WHEN coalesce(trim(json_extract(payload,'$.technologies')),'') NOT IN ('', '[]') THEN 1 END) AS with_technologies
            FROM cards
        """).fetchone()
        field_coverage = {k: int(cov_row[k] or 0) for k in cov_row.keys()} if cov_row else {}
        countries = dict(db.execute("SELECT country,count(*) FROM cards GROUP BY country ORDER BY country"))
        last = db.execute("SELECT source,imported,report FROM imports ORDER BY imported DESC LIMIT 1").fetchone()
        audit = {r["key"]: json.loads(r["value"]) for r in db.execute("SELECT * FROM maintenance")}
        matching_companies = 0
        if params.get("saved") and not stats["total"]:
            # Only count matches outside the list. Loading their cards requires a new search.
            local_where, local_args = filters({**params, "saved": False})
            stats["local_matches"] = db.execute(
                f"SELECT count(*) FROM cards WHERE {local_where}", local_args
            ).fetchone()[0]
            stats["list_empty"] = not db.execute("SELECT 1 FROM private_work WHERE saved=1 LIMIT 1").fetchone()
        if params.get("entity") == "people" and stats["total"] == 0:
            comp_params = {k: v for k, v in params.items() if k not in ("entity", "role")}
            comp_params["entity"] = "companies"
            c_where, c_args = filters(comp_params)
            matching_companies = db.execute(
                f"SELECT count(DISTINCT nullif(company,'')) FROM cards WHERE {c_where}", c_args
            ).fetchone()[0]
        return {**stats, "items": items, "countries": countries, "page": page, "page_size": PAGE,
                "matching_companies": matching_companies,
                "favorites_count": favorites_count,
                "personal_lists": personal_lists,
                "personal_tags": personal_tags,
                "field_coverage": field_coverage,
                "inbox": str(path.parent / INBOX), "last": dict(last) if last else None, "audit": audit}


def export_csv(rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writerow([HEADERS[k].split("|")[0] for k in FIELDS] + ["Source", "Mise à jour", "Secteur déduit"])
    for record in rows:
        row = unpack(record)
        values = [row[k] for k in FIELDS] + [record["source"], record["updated"], "oui" if row.get("derived_sector") else ""]
        writer.writerow(["'" + v if re.match(r"^[=+@\-\t\r\n]", v) else v for v in values])
    return output.getvalue().encode("utf-8-sig")


def scan(path):
    """Only the dedicated local folder. Never scan Downloads or follow links."""
    inbox = path.parent / INBOX
    inbox.mkdir(exist_ok=True)
    if inbox.resolve() != path.parent.resolve() / INBOX:
        raise ValueError("Le dossier d’import doit être un dossier local direct.")
    report = {"files": 0, "added": 0, "updated": 0, "conflicts": 0, "corrected": 0, "errors": []}
    candidates = []
    for file in inbox.glob("*.csv"):
        try:
            if file.is_symlink() or not file.is_file() or file.resolve().parent != inbox.resolve():
                continue
            info = file.stat()
            if time.time() - info.st_mtime >= 5:
                candidates.append((info.st_mtime, file))
        except OSError:
            report["errors"].append(file.name)
    for modified, file in sorted(candidates):
        try:
            with file.open(mode="rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
            if file.stat().st_mtime != modified:
                continue
            result = ingest(path, raw, file.name, modified=modified)
            if not result.get("known"):
                report["files"] += 1
                for key in ("added", "updated", "conflicts", "corrected"):
                    report[key] += result[key]
        except (OSError, ValueError) as exc:
            report["errors"].append(file.name + (" · " + str(exc) if isinstance(exc, ValueError) else ""))
    with connect(path, True) as db:
        previous = db.execute("SELECT value FROM maintenance WHERE key='revision'").fetchone()
        latest = db.execute("SELECT max(updated) FROM cards").fetchone()[0]
        if not previous or json.loads(previous[0]) != latest:
            report["corrected"] += repair(db)
        revision = db.execute("SELECT max(updated) FROM cards").fetchone()[0]
        data = {"revision": revision, "checked": timestamp(), "errors": report["errors"][:10]}
        if report["files"] or report["corrected"]:
            data["changes"] = {**report, "checked": data["checked"], "errors": []}
        db.executemany("INSERT OR REPLACE INTO maintenance VALUES (?,?)",
                       [(k, json.dumps(v)) for k, v in data.items()])
    return report


# ── Personal Lists, Personal Tags & Bulk Operations (Mission 21B) ─────────────────────────
# Strictly local to annuaire.sqlite3 (profile-isolated). Never writes to private_work.saved
# ("Ma liste"), never touches private_drafts, never queues community catalog contributions.

MAX_LABEL_LEN = 80
MAX_BULK_ITEMS = 1000
RESERVED_LIST_NORMS = frozenset({"ma liste", "my list", "favoris", "favorites", "favourites"})
PERSONAL_TABLES = ("personal_card_tags", "personal_tags", "personal_list_members", "personal_lists")


class DirectoryConflictError(ValueError):
    """Raised on optimistic concurrency or uniqueness conflict (maps to HTTP 409)."""


class DirectoryNotFoundError(ValueError):
    """Raised when a requested local list or tag does not exist (maps to HTTP 404)."""


def _clean_label(name, *, kind="list"):
    if not isinstance(name, str):
        raise ValueError("Nom invalide.")
    cleaned = " ".join(name.replace("\x00", "").split())
    if not cleaned:
        raise ValueError("Indiquez un nom de liste." if kind == "list" else "Indiquez un nom d’étiquette.")
    if len(cleaned) > MAX_LABEL_LEN:
        raise ValueError(f"Nom trop long ({MAX_LABEL_LEN} caractères maximum).")
    norm = fold(cleaned)
    if not norm:
        raise ValueError("Nom invalide.")
    if kind == "list" and norm in RESERVED_LIST_NORMS:
        raise DirectoryConflictError(
            "Ce nom est réservé aux favoris « Ma liste ». Choisissez un autre nom."
        )
    return cleaned, norm


def _fetch_personal_lists(db, query=""):
    q_norm = fold(query) if isinstance(query, str) else ""
    rows = db.execute("""
        SELECT l.id, l.name, l.name_norm, l.revision, l.created_at, l.updated_at,
               COUNT(DISTINCT m.card_id) AS member_count
        FROM personal_lists l
        LEFT JOIN personal_list_members m ON m.list_id = l.id
        GROUP BY l.id
        ORDER BY l.name_norm, l.id
    """).fetchall()
    out = []
    for r in rows:
        if q_norm and q_norm not in r["name_norm"]:
            continue
        out.append({
            "id": r["id"],
            "name": r["name"],
            "member_count": int(r["member_count"] or 0),
            "revision": int(r["revision"]),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        })
    return out


def _fetch_personal_tags(db, query=""):
    q_norm = fold(query) if isinstance(query, str) else ""
    rows = db.execute("""
        SELECT t.id, t.name, t.name_norm, t.revision, t.created_at, t.updated_at,
               COUNT(DISTINCT ct.card_id) AS card_count
        FROM personal_tags t
        LEFT JOIN personal_card_tags ct ON ct.tag_id = t.id
        GROUP BY t.id
        ORDER BY t.name_norm, t.id
    """).fetchall()
    out = []
    for r in rows:
        if q_norm and q_norm not in r["name_norm"]:
            continue
        out.append({
            "id": r["id"],
            "name": r["name"],
            "card_count": int(r["card_count"] or 0),
            "revision": int(r["revision"]),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        })
    return out


def migrate_personal_lists(path):
    """Idempotent schema migration for personal lists and tags on an existing 0.5.38 DB."""
    with connect(path, True) as db:
        counts = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in PERSONAL_TABLES}
        cards = db.execute("SELECT count(*) FROM cards").fetchone()[0]
        favs = db.execute("SELECT count(*) FROM private_work WHERE saved=1").fetchone()[0]
    return {"tables": counts, "cards": cards, "favorites": favs}


def rollback_personal_lists(path):
    """Reversibly drop only the 4 Mission 21B tables. Preserves all 0.5.38 data untouched."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        for tbl in PERSONAL_TABLES:
            db.execute(f"DROP TABLE IF EXISTS {tbl}")
    return {"dropped": list(PERSONAL_TABLES)}


def list_personal_lists(path, query=""):
    with connect(path) as db:
        lists = _fetch_personal_lists(db, query)
        tags = _fetch_personal_tags(db)
        fav_count = db.execute("SELECT count(*) FROM private_work WHERE saved=1").fetchone()[0]
    return {"lists": lists, "tags": tags, "favorites_count": int(fav_count)}


def create_personal_list(path, name):
    cleaned, norm = _clean_label(name, kind="list")
    now = timestamp()
    lid = f"plist-{secrets.token_hex(6)}"
    with connect(path, True) as db:
        existing = db.execute("SELECT id FROM personal_lists WHERE name_norm=?", (norm,)).fetchone()
        if existing:
            raise DirectoryConflictError("Une liste personnelle portant ce nom existe déjà.")
        db.execute(
            "INSERT INTO personal_lists(id, name, name_norm, revision, created_at, updated_at) "
            "VALUES (?, ?, ?, 1, ?, ?)",
            (lid, cleaned, norm, now, now),
        )
    return {
        "list": {
            "id": lid,
            "name": cleaned,
            "member_count": 0,
            "revision": 1,
            "created_at": now,
            "updated_at": now,
        }
    }


def rename_personal_list(path, list_id, name, revision=None):
    if not isinstance(list_id, str) or not list_id.strip():
        raise ValueError("Identifiant de liste invalide.")
    list_id = list_id.strip()
    cleaned, norm = _clean_label(name, kind="list")
    now = timestamp()
    with connect(path, True) as db:
        cur = db.execute("SELECT * FROM personal_lists WHERE id=?", (list_id,)).fetchone()
        if not cur:
            raise DirectoryNotFoundError("Liste personnelle introuvable.")
        if revision is not None and (type(revision) is not int or int(cur["revision"]) != revision):
            raise DirectoryConflictError("Cette liste a été modifiée ailleurs. Rechargez « Mes listes ».")
        dup = db.execute(
            "SELECT id FROM personal_lists WHERE name_norm=? AND id<>?", (norm, list_id)
        ).fetchone()
        if dup:
            raise DirectoryConflictError("Une autre liste personnelle porte déjà ce nom.")
        new_rev = int(cur["revision"]) + 1
        db.execute(
            "UPDATE personal_lists SET name=?, name_norm=?, revision=?, updated_at=? WHERE id=?",
            (cleaned, norm, new_rev, now, list_id),
        )
        member_count = db.execute(
            "SELECT count(DISTINCT card_id) FROM personal_list_members WHERE list_id=?", (list_id,)
        ).fetchone()[0]
    return {
        "list": {
            "id": list_id,
            "name": cleaned,
            "member_count": int(member_count),
            "revision": new_rev,
            "created_at": cur["created_at"],
            "updated_at": now,
        }
    }


def delete_personal_list(path, list_id, revision=None):
    if not isinstance(list_id, str) or not list_id.strip():
        raise ValueError("Identifiant de liste invalide.")
    list_id = list_id.strip()
    with connect(path, True) as db:
        cur = db.execute("SELECT * FROM personal_lists WHERE id=?", (list_id,)).fetchone()
        if not cur:
            raise DirectoryNotFoundError("Liste personnelle introuvable.")
        if revision is not None and (type(revision) is not int or int(cur["revision"]) != revision):
            raise DirectoryConflictError("Cette liste a été modifiée ailleurs. Rechargez « Mes listes ».")
        member_count = db.execute(
            "SELECT count(DISTINCT card_id) FROM personal_list_members WHERE list_id=?", (list_id,)
        ).fetchone()[0]
        # Only removes the list and its membership links; cards, private_work, and private_drafts are preserved.
        db.execute("DELETE FROM personal_lists WHERE id=?", (list_id,))
    return {"deleted_id": list_id, "removed_memberships": int(member_count)}


def _merge_preview_on_db(db, source_id, target_id):
    src = db.execute("SELECT * FROM personal_lists WHERE id=?", (source_id,)).fetchone()
    if not src:
        raise DirectoryNotFoundError("Liste source introuvable.")
    tgt = db.execute("SELECT * FROM personal_lists WHERE id=?", (target_id,)).fetchone()
    if not tgt:
        raise DirectoryNotFoundError("Liste de destination introuvable.")
    src_count = db.execute(
        "SELECT count(DISTINCT card_id) FROM personal_list_members WHERE list_id=?", (source_id,)
    ).fetchone()[0]
    tgt_count = db.execute(
        "SELECT count(DISTINCT card_id) FROM personal_list_members WHERE list_id=?", (target_id,)
    ).fetchone()[0]
    overlap_count = db.execute(
        "SELECT count(*) FROM personal_list_members s "
        "JOIN personal_list_members t ON t.card_id = s.card_id "
        "WHERE s.list_id=? AND t.list_id=?",
        (source_id, target_id),
    ).fetchone()[0]
    added_count = int(src_count) - int(overlap_count)
    final_count = int(tgt_count) + added_count
    return {
        "source": {"id": src["id"], "name": src["name"], "revision": int(src["revision"])},
        "target": {"id": tgt["id"], "name": tgt["name"], "revision": int(tgt["revision"])},
        "source_count": int(src_count),
        "target_count": int(tgt_count),
        "overlap_count": int(overlap_count),
        "added_count": added_count,
        "final_count": final_count,
    }


def preview_merge_personal_lists(path, source_id, target_id):
    if not isinstance(source_id, str) or not isinstance(target_id, str):
        raise ValueError("Identifiants de listes invalides.")
    source_id, target_id = source_id.strip(), target_id.strip()
    if not source_id or not target_id or source_id == target_id:
        raise ValueError("Choisissez deux listes distinctes à fusionner.")
    with connect(path) as db:
        return _merge_preview_on_db(db, source_id, target_id)


def merge_personal_lists(
    path,
    source_id,
    target_id,
    *,
    source_revision=None,
    target_revision=None,
    _fail_after_insert=False,
):
    if not isinstance(source_id, str) or not isinstance(target_id, str):
        raise ValueError("Identifiants de listes invalides.")
    source_id, target_id = source_id.strip(), target_id.strip()
    if not source_id or not target_id or source_id == target_id:
        raise ValueError("Choisissez deux listes distinctes à fusionner.")
    now = timestamp()
    with connect(path, True) as db:
        preview = _merge_preview_on_db(db, source_id, target_id)
        if source_revision is not None and (
            type(source_revision) is not int or preview["source"]["revision"] != source_revision
        ):
            raise DirectoryConflictError("La liste source a été modifiée ailleurs. Rechargez la prévisualisation.")
        if target_revision is not None and (
            type(target_revision) is not int or preview["target"]["revision"] != target_revision
        ):
            raise DirectoryConflictError("La liste de destination a été modifiée ailleurs. Rechargez la prévisualisation.")
        db.execute(
            "INSERT OR IGNORE INTO personal_list_members(list_id, card_id, added_at) "
            "SELECT ?, card_id, ? FROM personal_list_members WHERE list_id=?",
            (target_id, now, source_id),
        )
        if _fail_after_insert:
            raise RuntimeError("Interruption simulée en cours de fusion.")
        new_rev = preview["target"]["revision"] + 1
        db.execute(
            "UPDATE personal_lists SET revision=?, updated_at=? WHERE id=?",
            (new_rev, now, target_id),
        )
        db.execute("DELETE FROM personal_lists WHERE id=?", (source_id,))
        final_count = db.execute(
            "SELECT count(DISTINCT card_id) FROM personal_list_members WHERE list_id=?", (target_id,)
        ).fetchone()[0]
    return {
        **preview,
        "target": {**preview["target"], "revision": new_rev},
        "final_count": int(final_count),
    }


def list_personal_tags(path, query=""):
    with connect(path) as db:
        return {"tags": _fetch_personal_tags(db, query)}


def create_personal_tag(path, name):
    cleaned, norm = _clean_label(name, kind="tag")
    now = timestamp()
    tid = f"ptag-{secrets.token_hex(6)}"
    with connect(path, True) as db:
        existing = db.execute("SELECT id FROM personal_tags WHERE name_norm=?", (norm,)).fetchone()
        if existing:
            raise DirectoryConflictError("Une étiquette portant ce nom existe déjà.")
        db.execute(
            "INSERT INTO personal_tags(id, name, name_norm, revision, created_at, updated_at) "
            "VALUES (?, ?, ?, 1, ?, ?)",
            (tid, cleaned, norm, now, now),
        )
    return {
        "tag": {
            "id": tid,
            "name": cleaned,
            "card_count": 0,
            "revision": 1,
            "created_at": now,
            "updated_at": now,
        }
    }


def delete_personal_tag(path, tag_id):
    if not isinstance(tag_id, str) or not tag_id.strip():
        raise ValueError("Identifiant d’étiquette invalide.")
    tag_id = tag_id.strip()
    with connect(path, True) as db:
        cur = db.execute("SELECT id FROM personal_tags WHERE id=?", (tag_id,)).fetchone()
        if not cur:
            raise DirectoryNotFoundError("Étiquette introuvable.")
        removed = db.execute(
            "SELECT count(DISTINCT card_id) FROM personal_card_tags WHERE tag_id=?", (tag_id,)
        ).fetchone()[0]
        db.execute("DELETE FROM personal_tags WHERE id=?", (tag_id,))
    return {"deleted_id": tag_id, "removed_links": int(removed)}


def _resolve_card_ids_on_db(db, *, scope="ids", card_ids=None, filter_params=None, max_items=MAX_BULK_ITEMS):
    if scope == "filtered":
        params = filter_params if isinstance(filter_params, dict) else {}
        where, args = filters(params)
        rows = db.execute(f"SELECT id FROM cards WHERE {where} ORDER BY company, id LIMIT ?", (*args, max_items + 1)).fetchall()
        if len(rows) > max_items:
            raise ValueError(f"Sélection trop volumineuse ({max_items} fiches maximum par opération).")
        return [int(r["id"]) for r in rows]
    if scope != "ids":
        raise ValueError("Portée de sélection invalide.")
    if not isinstance(card_ids, list):
        raise ValueError("Sélection de fiches invalide.")
    out = []
    seen = set()
    for raw_id in card_ids:
        if type(raw_id) is not int or not 0 < raw_id < 2**63:
            raise ValueError("Identifiant de fiche invalide.")
        if raw_id not in seen:
            seen.add(raw_id)
            out.append(raw_id)
    if len(out) > max_items:
        raise ValueError(f"Sélection trop volumineuse ({max_items} fiches maximum par opération).")
    if not out:
        return []
    slots = ",".join("?" for _ in out)
    existing = {int(r["id"]) for r in db.execute(f"SELECT id FROM cards WHERE id IN ({slots})", out).fetchall()}
    return [cid for cid in out if cid in existing]


def resolve_card_ids(path, *, scope="ids", card_ids=None, filter_params=None, max_items=MAX_BULK_ITEMS):
    with connect(path) as db:
        return _resolve_card_ids_on_db(db, scope=scope, card_ids=card_ids, filter_params=filter_params, max_items=max_items)


def add_cards_to_list(path, list_id, *, scope="ids", card_ids=None, filter_params=None):
    if not isinstance(list_id, str) or not list_id.strip():
        raise ValueError("Identifiant de liste invalide.")
    list_id = list_id.strip()
    now = timestamp()
    with connect(path, True) as db:
        lst = db.execute("SELECT * FROM personal_lists WHERE id=?", (list_id,)).fetchone()
        if not lst:
            raise DirectoryNotFoundError("Liste personnelle introuvable.")
        resolved = _resolve_card_ids_on_db(db, scope=scope, card_ids=card_ids, filter_params=filter_params)
        if not resolved:
            raise ValueError("Aucune fiche valide sélectionnée.")
        before = db.execute(
            "SELECT count(DISTINCT card_id) FROM personal_list_members WHERE list_id=?", (list_id,)
        ).fetchone()[0]
        db.executemany(
            "INSERT OR IGNORE INTO personal_list_members(list_id, card_id, added_at) VALUES (?, ?, ?)",
            [(list_id, cid, now) for cid in resolved],
        )
        after = db.execute(
            "SELECT count(DISTINCT card_id) FROM personal_list_members WHERE list_id=?", (list_id,)
        ).fetchone()[0]
        added = int(after) - int(before)
        new_rev = int(lst["revision"])
        if added > 0:
            new_rev += 1
            db.execute("UPDATE personal_lists SET revision=?, updated_at=? WHERE id=?", (new_rev, now, list_id))
    return {
        "list_id": list_id,
        "selected_count": len(resolved),
        "added_count": added,
        "already_count": len(resolved) - added,
        "member_count": int(after),
        "revision": new_rev,
    }


def remove_cards_from_list(path, list_id, *, scope="ids", card_ids=None, filter_params=None):
    if not isinstance(list_id, str) or not list_id.strip():
        raise ValueError("Identifiant de liste invalide.")
    list_id = list_id.strip()
    now = timestamp()
    with connect(path, True) as db:
        lst = db.execute("SELECT * FROM personal_lists WHERE id=?", (list_id,)).fetchone()
        if not lst:
            raise DirectoryNotFoundError("Liste personnelle introuvable.")
        resolved = _resolve_card_ids_on_db(db, scope=scope, card_ids=card_ids, filter_params=filter_params)
        if not resolved:
            raise ValueError("Aucune fiche valide sélectionnée.")
        slots = ",".join("?" for _ in resolved)
        cur = db.execute(
            f"DELETE FROM personal_list_members WHERE list_id=? AND card_id IN ({slots})",
            (list_id, *resolved),
        )
        removed = int(cur.rowcount or 0)
        after = db.execute(
            "SELECT count(DISTINCT card_id) FROM personal_list_members WHERE list_id=?", (list_id,)
        ).fetchone()[0]
        new_rev = int(lst["revision"])
        if removed > 0:
            new_rev += 1
            db.execute("UPDATE personal_lists SET revision=?, updated_at=? WHERE id=?", (new_rev, now, list_id))
    return {
        "list_id": list_id,
        "selected_count": len(resolved),
        "removed_count": removed,
        "member_count": int(after),
        "revision": new_rev,
    }


def apply_tags_to_cards(path, tag_ids, *, scope="ids", card_ids=None, filter_params=None):
    if not isinstance(tag_ids, list) or not tag_ids:
        raise ValueError("Sélectionnez au moins une étiquette.")
    clean_tags = list(dict.fromkeys(str(t).strip() for t in tag_ids if isinstance(t, str) and t.strip()))
    if not clean_tags:
        raise ValueError("Sélectionnez au moins une étiquette.")
    now = timestamp()
    with connect(path, True) as db:
        slots = ",".join("?" for _ in clean_tags)
        found = {r["id"] for r in db.execute(f"SELECT id FROM personal_tags WHERE id IN ({slots})", clean_tags).fetchall()}
        if len(found) != len(clean_tags):
            raise DirectoryNotFoundError("Une ou plusieurs étiquettes sont introuvables.")
        resolved = _resolve_card_ids_on_db(db, scope=scope, card_ids=card_ids, filter_params=filter_params)
        if not resolved:
            raise ValueError("Aucune fiche valide sélectionnée.")
        pairs = [(tid, cid, now) for tid in clean_tags for cid in resolved]
        before = db.execute(f"SELECT count(*) FROM personal_card_tags WHERE tag_id IN ({slots})", clean_tags).fetchone()[0]
        db.executemany("INSERT OR IGNORE INTO personal_card_tags(tag_id, card_id, added_at) VALUES (?, ?, ?)", pairs)
        after = db.execute(f"SELECT count(*) FROM personal_card_tags WHERE tag_id IN ({slots})", clean_tags).fetchone()[0]
        added = int(after) - int(before)
        if added > 0:
            db.execute(
                f"UPDATE personal_tags SET revision=revision+1, updated_at=? WHERE id IN ({slots})",
                (now, *clean_tags),
            )
    return {"selected_count": len(resolved), "tag_ids": clean_tags, "added_links": added}


def remove_tags_from_cards(path, tag_ids, *, scope="ids", card_ids=None, filter_params=None):
    if not isinstance(tag_ids, list) or not tag_ids:
        raise ValueError("Sélectionnez au moins une étiquette.")
    clean_tags = list(dict.fromkeys(str(t).strip() for t in tag_ids if isinstance(t, str) and t.strip()))
    if not clean_tags:
        raise ValueError("Sélectionnez au moins une étiquette.")
    now = timestamp()
    with connect(path, True) as db:
        slots = ",".join("?" for _ in clean_tags)
        found = {r["id"] for r in db.execute(f"SELECT id FROM personal_tags WHERE id IN ({slots})", clean_tags).fetchall()}
        if len(found) != len(clean_tags):
            raise DirectoryNotFoundError("Une ou plusieurs étiquettes sont introuvables.")
        resolved = _resolve_card_ids_on_db(db, scope=scope, card_ids=card_ids, filter_params=filter_params)
        if not resolved:
            raise ValueError("Aucune fiche valide sélectionnée.")
        c_slots = ",".join("?" for _ in resolved)
        cur = db.execute(
            f"DELETE FROM personal_card_tags WHERE tag_id IN ({slots}) AND card_id IN ({c_slots})",
            (*clean_tags, *resolved),
        )
        removed = int(cur.rowcount or 0)
        if removed > 0:
            db.execute(
                f"UPDATE personal_tags SET revision=revision+1, updated_at=? WHERE id IN ({slots})",
                (now, *clean_tags),
            )
    return {"selected_count": len(resolved), "tag_ids": clean_tags, "removed_links": removed}


def load_cards_for_campaign(path, *, scope="ids", card_ids=None, filter_params=None):
    """Read selected local cards strictly for draft campaign preparation (read-only)."""
    with connect(path) as db:
        resolved = _resolve_card_ids_on_db(db, scope=scope, card_ids=card_ids, filter_params=filter_params)
        if not resolved:
            return []
        slots = ",".join("?" for _ in resolved)
        rows = db.execute(f"SELECT * FROM cards WHERE id IN ({slots}) ORDER BY company, id", resolved).fetchall()
    return [
        {
            **unpack(record),
            "id": record["id"],
            "state": record["contact_state"],
            "source": record["source"],
            "updated": record["updated"],
        }
        for record in rows
    ]


# ── Mission 21C: Advanced Measured-Coverage Filters & Private Saved Searches ──────────────

SENIORITY_VALUES = ("executive", "manager", "specialist")
DEPARTMENT_VALUES = ("hr", "maintenance", "production", "purchasing", "sales", "finance", "executive")
SIZE_BAND_VALUES = ("1-10", "11-50", "51-200", "201-1000", "1000+")
FRESHNESS_DAYS_VALUES = (30, 90, 180, 365)
SAVED_SEARCH_SCOPES = ("local", "catalog")
SAVED_SEARCH_TABLES = ("saved_searches",)


def _classify_seniority(role_folded):
    r = fold(role_folded or "")
    if not r:
        return ""
    exec_terms = tuple(fold(t) for t in (
        "directeur general", "directrice generale", "ceo", "pdg", "president",
        "cfo", "cto", "coo", "chro", "drh", "daf", "vp ", "vice president",
        "director", "directeur", "directrice", "head of", "مدير", "المدير العام",
    ))
    mgr_terms = tuple(fold(t) for t in (
        "responsable", "manager", "chef ", "lead ", "supervisor", "superviseur",
        "team lead", "مسؤول",
    ))
    if any(t in r for t in exec_terms):
        return "executive"
    if any(t in r for t in mgr_terms):
        return "manager"
    return "specialist"


def _classify_department(role_folded):
    r = fold(role_folded or "")
    if not r:
        return ""
    if any(fold(t) in r for t in ("rh", "drh", "ressources humaines", "human resources", "hr ", " hr", "talent", "recrut", "الموارد البشرية")) or r == "hr":
        return "hr"
    if any(fold(t) in r for t in ("maintenance", "technique", "technical", "methodes", "hse", "qhse", "travaux", "الصيانة", "تقني")):
        return "maintenance"
    if any(fold(t) in r for t in ("production", "usine", "plant", "industriel", "exploitation", "qualite", "quality", "الإنتاج", "مصنع")):
        return "production"
    if any(fold(t) in r for t in ("achat", "purchas", "procure", "supply", "logist", "المشتريات")):
        return "purchasing"
    if any(fold(t) in r for t in ("commercial", "sales", "vente", "business dev", "account ", "تجاري")):
        return "sales"
    if any(fold(t) in r for t in ("financ", "cfo", "daf", "comptab", "controlleur", "المالية")):
        return "finance"
    if any(fold(t) in r for t in ("directeur general", "directrice generale", "ceo", "pdg", "president", "المدير العام")):
        return "executive"
    return ""


def _size_bucket(size_str):
    raw = str(size_str or "").strip()
    if not raw:
        return ""
    nums = [int(n) for n in re.findall(r"\d+", raw.replace(" ", "").replace("\u202f", ""))]
    if not nums:
        return ""
    val = nums[0] if len(nums) == 1 else (nums[0] + nums[1]) / 2.0
    if val <= 10:
        return "1-10"
    if val <= 50:
        return "11-50"
    if val <= 200:
        return "51-200"
    if val <= 1000:
        return "201-1000"
    return "1000+"


def migrate_saved_searches(path):
    """Idempotent migration for private saved searches (Mission 21C)."""
    with connect(path, True) as db:
        count = db.execute("SELECT count(*) FROM saved_searches").fetchone()[0]
        cards = db.execute("SELECT count(*) FROM cards").fetchone()[0]
        lists = db.execute("SELECT count(*) FROM personal_lists").fetchone()[0]
        tags = db.execute("SELECT count(*) FROM personal_tags").fetchone()[0]
    return {"saved_searches": int(count), "cards": int(cards), "personal_lists": int(lists), "personal_tags": int(tags)}


def rollback_saved_searches(path):
    """Reversibly drop only saved_searches. Preserves all 0.5.38 and 21B tables untouched."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        for tbl in SAVED_SEARCH_TABLES:
            db.execute(f"DROP TABLE IF EXISTS {tbl}")
    return {"dropped": list(SAVED_SEARCH_TABLES)}


def _saved_search_row_to_dict(row):
    try:
        criteria = json.loads(row["criteria_json"] or "{}")
    except (TypeError, ValueError):
        criteria = {}
    try:
        snap = json.loads(row["last_snapshot_json"] or "{}")
    except (TypeError, ValueError):
        snap = {}
    return {
        "id": row["id"],
        "scope": row["scope"],
        "name": row["name"],
        "criteria": criteria if isinstance(criteria, dict) else {},
        "revision": int(row["revision"]),
        "last_run_at": row["last_run_at"] or "",
        "last_total": int(row["last_total"] or 0),
        "snapshot_size": len(snap) if isinstance(snap, dict) else 0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_saved_searches(path, scope=None):
    """Read-only listing of saved searches. Never triggers any search or network call."""
    with connect(path) as db:
        if scope in SAVED_SEARCH_SCOPES:
            rows = db.execute(
                "SELECT * FROM saved_searches WHERE scope=? ORDER BY updated_at DESC, name_norm",
                (scope,),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM saved_searches ORDER BY scope, updated_at DESC, name_norm"
            ).fetchall()
    return {"searches": [_saved_search_row_to_dict(r) for r in rows]}


def create_saved_search(path, *, scope, name, criteria):
    if scope not in SAVED_SEARCH_SCOPES:
        raise ValueError("Périmètre de recherche invalide.")
    cleaned, norm = _clean_label(name, kind="tag")
    if not isinstance(criteria, dict):
        raise ValueError("Critères de recherche invalides.")
    now = timestamp()
    sid = f"ssrch-{secrets.token_hex(6)}"
    criteria_json = json.dumps(criteria, ensure_ascii=False, sort_keys=True)
    with connect(path, True) as db:
        dup = db.execute(
            "SELECT id FROM saved_searches WHERE scope=? AND name_norm=?", (scope, norm)
        ).fetchone()
        if dup:
            raise DirectoryConflictError("Une recherche enregistrée portant ce nom existe déjà.")
        db.execute(
            "INSERT INTO saved_searches(id, scope, name, name_norm, criteria_json, revision, "
            "last_run_at, last_total, last_snapshot_json, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 1, '', 0, '{}', ?, ?)",
            (sid, scope, cleaned, norm, criteria_json, now, now),
        )
        row = db.execute("SELECT * FROM saved_searches WHERE id=?", (sid,)).fetchone()
    return {"search": _saved_search_row_to_dict(row)}


def rename_saved_search(path, search_id, name, revision=None):
    if not isinstance(search_id, str) or not search_id.strip():
        raise ValueError("Identifiant de recherche invalide.")
    search_id = search_id.strip()
    cleaned, norm = _clean_label(name, kind="tag")
    now = timestamp()
    with connect(path, True) as db:
        cur = db.execute("SELECT * FROM saved_searches WHERE id=?", (search_id,)).fetchone()
        if not cur:
            raise DirectoryNotFoundError("Recherche enregistrée introuvable.")
        if revision is not None and (type(revision) is not int or int(cur["revision"]) != revision):
            raise DirectoryConflictError("Cette recherche a été modifiée ailleurs. Rechargez la liste.")
        dup = db.execute(
            "SELECT id FROM saved_searches WHERE scope=? AND name_norm=? AND id<>?",
            (cur["scope"], norm, search_id),
        ).fetchone()
        if dup:
            raise DirectoryConflictError("Une autre recherche enregistrée porte déjà ce nom.")
        new_rev = int(cur["revision"]) + 1
        db.execute(
            "UPDATE saved_searches SET name=?, name_norm=?, revision=?, updated_at=? WHERE id=?",
            (cleaned, norm, new_rev, now, search_id),
        )
        row = db.execute("SELECT * FROM saved_searches WHERE id=?", (search_id,)).fetchone()
    return {"search": _saved_search_row_to_dict(row)}


def delete_saved_search(path, search_id, revision=None):
    if not isinstance(search_id, str) or not search_id.strip():
        raise ValueError("Identifiant de recherche invalide.")
    search_id = search_id.strip()
    with connect(path, True) as db:
        cur = db.execute("SELECT * FROM saved_searches WHERE id=?", (search_id,)).fetchone()
        if not cur:
            raise DirectoryNotFoundError("Recherche enregistrée introuvable.")
        if revision is not None and (type(revision) is not int or int(cur["revision"]) != revision):
            raise DirectoryConflictError("Cette recherche a été modifiée ailleurs. Rechargez la liste.")
        db.execute("DELETE FROM saved_searches WHERE id=?", (search_id,))
    return {"deleted_id": search_id}


def _snapshot_for_items(scope, items):
    snap = {}
    if not isinstance(items, list):
        return snap
    for it in items:
        if not isinstance(it, dict):
            continue
        if scope == "local":
            key = str(it.get("id") or "").strip()
            if not key:
                continue
            material = {
                "name": it.get("name") or "",
                "title": it.get("title") or "",
                "company": it.get("company") or "",
                "city": it.get("city") or "",
                "country": it.get("country") or "",
                "industry": it.get("industry") or "",
                "email": it.get("email") or "",
                "email_quality": it.get("email_quality") or "",
                "updated": it.get("updated") or "",
            }
        else:
            key = str(it.get("person_id") or it.get("company_id") or it.get("selection_ref") or "").strip()
            if not key:
                continue
            material = {
                "full_name": it.get("full_name") or it.get("company_name") or "",
                "title": it.get("title") or "",
                "company_name": it.get("company_name") or "",
                "work_city": it.get("work_city") or it.get("establishment_city") or "",
                "work_country": it.get("work_country") or it.get("establishment_country") or "",
                "shared_emails": it.get("shared_emails") or it.get("generic_emails") or [],
                "updated_at": it.get("updated_at") or it.get("verified_at") or "",
            }
        digest = hashlib.sha256(json.dumps(material, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        snap[key] = digest
    return snap


def record_saved_search_run(path, search_id, *, items, total=None):
    """Compare an explicit successful search run against its previous snapshot and persist it."""
    if not isinstance(search_id, str) or not search_id.strip():
        raise ValueError("Identifiant de recherche invalide.")
    search_id = search_id.strip()
    now = timestamp()
    with connect(path, True) as db:
        cur = db.execute("SELECT * FROM saved_searches WHERE id=?", (search_id,)).fetchone()
        if not cur:
            raise DirectoryNotFoundError("Recherche enregistrée introuvable.")
        scope = cur["scope"]
        prev_run_at = cur["last_run_at"] or ""
        try:
            prev_snap = json.loads(cur["last_snapshot_json"] or "{}")
            if not isinstance(prev_snap, dict):
                prev_snap = {}
        except (TypeError, ValueError):
            prev_snap = {}
        current_snap = _snapshot_for_items(scope, items)
        is_first = not prev_run_at
        if is_first:
            new_ids = []
            updated_ids = []
            unchanged_count = len(current_snap)
        else:
            new_ids = [k for k in current_snap if k not in prev_snap]
            updated_ids = [k for k, v in current_snap.items() if k in prev_snap and prev_snap[k] != v]
            unchanged_count = len(current_snap) - len(new_ids) - len(updated_ids)
        eff_total = int(total) if isinstance(total, int) and total >= 0 else len(current_snap)
        db.execute(
            "UPDATE saved_searches SET last_run_at=?, last_total=?, last_snapshot_json=?, "
            "revision=revision+1, updated_at=? WHERE id=?",
            (now, eff_total, json.dumps(current_snap, sort_keys=True), now, search_id),
        )
        row = db.execute("SELECT * FROM saved_searches WHERE id=?", (search_id,)).fetchone()
    return {
        "search": _saved_search_row_to_dict(row),
        "is_first_run": is_first,
        "previous_run_at": prev_run_at,
        "new_ids": new_ids,
        "updated_ids": updated_ids,
        "new_count": len(new_ids),
        "updated_count": len(updated_ids),
        "unchanged_count": unchanged_count,
    }
