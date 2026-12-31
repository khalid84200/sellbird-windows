"""Safe stdlib-only parser for CSV, delimited TXT, and XLSX files (Mission 10).

Design constraints:
- Uses ONLY Python standard library (`csv`, `io`, `re`, `zipfile`, `xml.etree.ElementTree`, `unicodedata`)
  so ZERO heavy third-party packages are added to the Sellbird Windows client wheel or installer.
- Preserves accents, Arabic script, `+` international phone numbers, and leading-zero identifiers
  (e.g. `001234567890123`) as exact text strings.
- Enforces strict file-size and XLSX decompression caps (zip-bomb defense) and performs zero disk writes
  during parsing (in-memory only).
- Neutralizes spreadsheet formula injection (`=`, `+`, `-`, `@`, `\t`, `\r`) when exporting/restituting CSVs,
  and neutralizes formula payloads on import (while preserving legitimate `+` phone numbers).
- Auto-detects Apollo, Snov.io, Explee, and generic FR/EN column headers.
- Generates blank CSV and XLSX templates (headers only, zero contact data).
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from typing import Any

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB raw upload cap
MAX_XLSX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024  # 32 MB zip-bomb decompression cap
MAX_XLSX_SHEETS = 30
MAX_XLSX_ENTRIES = 250
MAX_XLSX_COMPRESSION_RATIO = 100
MAX_XLSX_TOTAL_CELLS = 300_000
MAX_CELL_CHARS = 4000
MAX_PARSED_ROWS = 5000
MAX_COLUMNS = 120

_DANGEROUS_BINARY_MAGICS: tuple[tuple[bytes, str], ...] = (
    (b"MZ", "Exécutable Windows détecté"),
    (b"\x7fELF", "Exécutable Linux détecté"),
    (b"\xfe\xed\xfa\xce", "Binaire exécutable détecté"),
    (b"\xfe\xed\xfa\xcf", "Binaire exécutable détecté"),
    (b"\xcf\xfa\xed\xfe", "Binaire exécutable détecté"),
    (b"%PDF-", "Fichier PDF détecté"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "Ancien format binaire Office (.xls/.doc) non pris en charge — enregistrez en .xlsx"),
    (b"Rar!\x1a\x07", "Archive RAR non prise en charge"),
    (b"7z\xbc\xaf\x27\x1c", "Archive 7z non prise en charge"),
    (b"\x1f\x8b", "Archive compressée GZIP non prise en charge"),
    (b"\x89PNG\r\n\x1a\n", "Image PNG détectée"),
    (b"\xff\xd8\xff", "Image JPEG détectée"),
    (b"GIF87a", "Image GIF détectée"),
    (b"GIF89a", "Image GIF détectée"),
)
_XLSX_FORBIDDEN_PART_MARKERS = (
    "vbaproject.bin",
    "macrosheets/",
    "dialogsheets/",
    "activex/",
    "embeddings/",
    "externallinks/",
)
_XML_DANGEROUS_RE = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_TEXT_MARKUP_START_RE = re.compile(r"^\s*(?:<!doctype|<html|<script|<svg|<\?xml)\b", re.IGNORECASE)


def _sniff_and_reject_dangerous_bytes(file_name: str, raw_bytes: bytes) -> None:
    """Reject disguised executables, archives, media, HTML/XML scripts, and binary blobs before parsing."""
    if not raw_bytes:
        raise ValueError("Le fichier est vide.")
    lower = (file_name or "").strip().lower()
    head = raw_bytes[:16]
    for magic, reason in _DANGEROUS_BINARY_MAGICS:
        if head.startswith(magic):
            raise ValueError(f"Fichier refusé ({reason}). Utilisez un fichier CSV, XLSX, TSV ou TXT authentique.")
    if head.startswith(b"RIFF") and raw_bytes[8:12] == b"WEBP":
        raise ValueError("Fichier refusé (image WEBP détectée). Utilisez un fichier CSV, XLSX, TSV ou TXT authentique.")

    if lower.endswith(".xlsx"):
        if not (head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06")):
            raise ValueError("Fichier XLSX invalide ou corrompu (signature Excel absente / extension trompeuse).")
        return

    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        raise ValueError("Fichier texte refusé : il s’agit d’une archive ZIP/Excel déguisée. Renommez-la en .xlsx si c’est un classeur Excel.")
    if b"\x00" in raw_bytes[:65536]:
        raise ValueError("Fichier texte refusé : contenu binaire détecté.")
    sample_b = raw_bytes[:65536]
    ctrl_count = sum(1 for b in sample_b if (b < 32 and b not in (9, 10, 13)))
    if sample_b and (ctrl_count / len(sample_b)) > 0.01:
        raise ValueError("Fichier texte refusé : trop de caractères de contrôle non imprimables.")
    probe = raw_bytes[:2048].lstrip(b"\xef\xbb\xbf").decode("latin-1", errors="ignore")
    if _TEXT_MARKUP_START_RE.match(probe):
        raise ValueError("Fichier texte refusé : contenu HTML/XML ou script détecté.")

_PHONE_PLUS_RE = re.compile(r"^\+\d[\d\s().\-/]{5,}$")
_FORMULA_PREFIXES = ("=", "@", "\t", "\r")
_DANGEROUS_MINUS_RE = re.compile(r"^-[A-Za-z0-9(=]")
_DANGEROUS_PLUS_RE = re.compile(r"^\+[A-Za-z(=]")
_CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")

# Canonical import target fields supported by the 6-step wizard
TARGET_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("ignore", "Ignorer cette colonne", "none"),
    ("company_name", "Entreprise (nom)", "shared"),
    ("domain", "Domaine entreprise", "shared"),
    ("website", "Site web", "shared"),
    ("hq_country", "Pays du siège", "shared"),
    ("registry_scheme", "Type identifiant légal (ICE/BCE/SIREN/IDE)", "shared"),
    ("registry_id", "Identifiant légal (ICE, RC, SIREN, BCE, IDE)", "shared"),
    ("industry", "Secteur d'activité", "shared"),
    ("work_country", "Pays du lieu de travail", "shared"),
    ("work_city", "Ville du lieu de travail", "shared"),
    ("address", "Adresse établissement", "shared"),
    ("company_phone", "Standard entreprise", "shared"),
    ("corporate_phone", "Standard entreprise (Corporate Phone)", "shared"),
    ("company_city", "Ville du siège entreprise", "shared"),
    ("company_size", "Effectif entreprise", "shared"),
    ("full_name", "Nom complet du décideur", "shared"),
    ("first_name", "Prénom", "shared"),
    ("last_name", "Nom de famille", "shared"),
    ("title", "Poste / Fonction", "shared"),
    ("email", "E-mail professionnel", "shared"),
    ("email_status", "Qualité e-mail (source)", "shared"),
    ("email_verified_at", "Date vérification e-mail (source)", "shared"),
    ("linkedin", "Profil LinkedIn", "shared"),
    ("phone", "Téléphone direct (privé équipe)", "private"),
    ("mobile_phone", "Téléphone mobile (privé équipe)", "private"),
    ("source_contact_id", "Identifiant contact source", "private"),
    ("source_account_id", "Identifiant entreprise source", "private"),
    ("do_not_call", "Ne pas appeler", "private"),
    ("unsubscribed", "Désinscrit / Opposition", "private"),
    ("bounced", "Rebond e-mail", "private"),
    ("replied", "Réponse reçue", "private"),
    ("observed_at", "Date de relevé", "shared"),
    ("notes", "Notes privées (équipe)", "private"),
    ("custom_private", "Champ personnalisé privé (équipe)", "private"),
)

VALID_TARGET_KEYS = frozenset(k for k, _, _ in TARGET_FIELDS)


def _fold_header(text: str) -> str:
    norm = unicodedata.normalize("NFKD", (text or "").strip())
    stripped = "".join(ch for ch in norm if not unicodedata.combining(ch))
    stripped = stripped.replace("’", "'").replace("_", " ").replace("-", " ")
    return re.sub(r"\s+", " ", stripped).strip().lower()


def sanitize_imported_cell(value: Any, *, field_hint: str = "") -> str:
    """Clean cell text while preserving accents, Arabic, leading zeros, and `+` phones.

    Neutralizes spreadsheet formula injection (`=CMD|...`, `@SUM(...)`, `+CMD|...`, `-1+1`).
    """
    if value is None:
        return ""
    s = str(value).strip()
    if not s:
        return ""
    if s.startswith(_FORMULA_PREFIXES):
        return "'" + s
    if s.startswith("+"):
        if field_hint in ("phone", "mobile_phone", "company_phone", "corporate_phone") or _PHONE_PLUS_RE.match(s):
            return s
        if _DANGEROUS_PLUS_RE.match(s):
            return "'" + s
    if s.startswith("-") and _DANGEROUS_MINUS_RE.match(s):
        return "'" + s
    return s


def neutralize_csv_export_cell(value: Any) -> str:
    """Defend Excel/Calc users against CSV formula injection on team-original restitution exports."""
    if value is None:
        return ""
    s = str(value)
    if not s:
        return ""
    # Preserve international phone numbers like +212... when purely phone digits, otherwise prefix '
    if s[0] in ("=", "@", "\t", "\r"):
        return "'" + s
    if s[0] == "+" and not _PHONE_PLUS_RE.match(s):
        return "'" + s
    if s[0] == "-":
        return "'" + s
    return s


# ── Header Alias Dictionary & Source Presets (Apollo, Snov.io, Explee, Generic) ──

_HEADER_ALIASES: dict[str, str] = {
    # Company name
    "company": "company_name",
    "company name": "company_name",
    "company name for emails": "company_name",
    "organization": "company_name",
    "organization name": "company_name",
    "account name": "company_name",
    "entreprise": "company_name",
    "societe": "company_name",
    "nom entreprise": "company_name",
    "nom de l'entreprise": "company_name",
    "raison sociale": "company_name",
    "etablissement": "company_name",
    # Domain / Website
    "domain": "domain",
    "company domain": "domain",
    "company website": "website",
    "website": "website",
    "website url": "website",
    "company url": "website",
    "site web": "website",
    "site internet": "website",
    "domaine": "domain",
    # Industry
    "industry": "industry",
    "company industry": "industry",
    "secteur": "industry",
    "secteur d'activite": "industry",
    "activite": "industry",
    "naf": "industry",
    # Legal registry ID (ICE, SIREN, SIRET, BCE, IDE, RC)
    "ice": "registry_id",
    "siren": "registry_id",
    "siret": "registry_id",
    "bce": "registry_id",
    "ide": "registry_id",
    "rc": "registry_id",
    "identifiant legal": "registry_id",
    "identifiant": "registry_id",
    "registration id": "registry_id",
    "company id": "registry_id",
    "vat": "registry_id",
    "registry id": "registry_id",
    "registry scheme": "registry_scheme",
    "type identifiant": "registry_scheme",
    # Countries & Cities (distinguish work location vs HQ)
    "country": "work_country",
    "work country": "work_country",
    "pays": "work_country",
    "pays de travail": "work_country",
    "pays etablissement": "work_country",
    "company country": "hq_country",
    "hq country": "hq_country",
    "headquarters country": "hq_country",
    "pays siege": "hq_country",
    "pays du siege": "hq_country",
    "city": "work_city",
    "work city": "work_city",
    "person city": "work_city",
    # A company's city need not be the contact's workplace. There is no shared HQ city target.
    "company city": "ignore",
    "ville": "work_city",
    "ville de travail": "work_city",
    "ville etablissement": "work_city",
    "localite": "work_city",
    "location": "work_city",
    "address": "address",
    "company address": "address",
    "adresse": "address",
    # Company switchboard phone (keep Corporate Phone distinct for batch comparison)
    "corporate phone": "corporate_phone",
    "company phone": "company_phone",
    "standard": "company_phone",
    "standard entreprise": "company_phone",
    "telephone entreprise": "company_phone",
    "switchboard": "company_phone",
    "main phone": "company_phone",
    # Company size
    "# employees": "company_size",
    "employees": "company_size",
    "company size": "company_size",
    "effectif": "company_size",
    "taille": "company_size",
    "tranche effectif": "company_size",
    # Person identity
    "full name": "full_name",
    "name": "full_name",
    "contact name": "full_name",
    "prospect name": "full_name",
    "nom complet": "full_name",
    "decideur": "full_name",
    "contact": "full_name",
    "first name": "first_name",
    "prenom": "first_name",
    "last name": "last_name",
    "nom": "last_name",
    "nom de famille": "last_name",
    # Role / Title
    "title": "title",
    "job title": "title",
    "position": "title",
    "role": "title",
    "poste": "title",
    "fonction": "title",
    "intitule de poste": "title",
    "intitule": "title",
    # Email
    "email": "email",
    "email address": "email",
    "work email": "email",
    "business email": "email",
    "e mail": "email",
    "adresse e mail": "email",
    "adresse email": "email",
    "courriel": "email",
    "mail": "email",
    # LinkedIn
    "person linkedin url": "linkedin",
    "linkedin": "linkedin",
    "linkedin url": "linkedin",
    "linkedin profile": "linkedin",
    "social url": "linkedin",
    "profil linkedin": "linkedin",
    "lien linkedin": "linkedin",
    # Direct & mobile phones (private team_only by default, kept separate)
    "phone": "phone",
    "direct phone": "phone",
    "work direct phone": "phone",
    "home phone": "phone",
    "other phone": "phone",
    "telephone": "phone",
    "telephone direct": "phone",
    "tel": "phone",
    "mobile phone": "mobile_phone",
    "mobile": "mobile_phone",
    "portable": "mobile_phone",
    # Source identifiers & email quality / flags
    "apollo contact id": "source_contact_id",
    "contact id": "source_contact_id",
    "person id": "source_contact_id",
    "prospect id": "source_contact_id",
    "apollo account id": "source_account_id",
    "account id": "source_account_id",
    "email status": "email_status",
    "qualite e mail": "email_status",
    "statut e mail": "email_status",
    "email verification": "email_status",
    "primary email last verified at": "email_verified_at",
    "email verified at": "email_verified_at",
    "verified at": "email_verified_at",
    "do not call": "do_not_call",
    "ne pas appeler": "do_not_call",
    "unsubscribed": "unsubscribed",
    "desinscrit": "unsubscribed",
    "opt out": "unsubscribed",
    "opted out": "unsubscribed",
    "bounced": "bounced",
    "email bounced": "bounced",
    "rebond": "bounced",
    "replied": "replied",
    "reponse recu": "replied",
    "reponse recue": "replied",
    "updated at": "observed_at",
    "last updated at": "observed_at",
    "date de releve": "observed_at",
    # Private Notes
    "notes": "notes",
    "note": "notes",
    "notes privees": "notes",
    "commentaire": "notes",
    "commentaires": "notes",
    "remarques": "notes",
}

# Fingerprints for automatic preset recognition (Apollo, Snov.io, Explee)
_APOLLO_FINGERPRINTS = frozenset(
    {
        "company name for emails",
        "person linkedin url",
        "work direct phone",
        "corporate phone",
        "apollo contact id",
        "apollo account id",
        "email status",
        "seniority",
    }
)
_SNOV_FINGERPRINTS = frozenset(
    {
        "user social",
        "social url",
        "company url",
        "company size",
        "add date",
        "prospect status",
        "snov",
        "position",
    }
)
_EXPLEE_FINGERPRINTS = frozenset(
    {
        "raison sociale",
        "siren",
        "siret",
        "code naf",
        "intitule de poste",
        "linkedin profil",
        "explee",
        "tranche effectif",
    }
)


def detect_source_preset(headers: list[str]) -> tuple[str, str]:
    """Return `(preset_key, recommended_source_code)` by matching Apollo, Snov.io, or Explee headers."""
    folded = {_fold_header(h) for h in headers if (h or "").strip()}
    apollo_hits = len(folded & _APOLLO_FINGERPRINTS)
    snov_hits = len(folded & _SNOV_FINGERPRINTS)
    explee_hits = len(folded & _EXPLEE_FINGERPRINTS)

    if apollo_hits >= 2 or "person linkedin url" in folded or "company name for emails" in folded:
        return "apollo", "user_import_apollo"
    if explee_hits >= 2 or ("raison sociale" in folded and ("siren" in folded or "siret" in folded)):
        return "explee", "user_import_explee"
    if snov_hits >= 2 or ("social url" in folded and "position" in folded):
        return "snov", "user_import_snov"
    return "generic", "user_import_generic"


def infer_column_mapping(headers: list[str]) -> dict[str, str]:
    """Auto-map source column names to canonical target fields; unmapped columns default to `ignore`."""
    mapping: dict[str, str] = {}
    used_targets: set[str] = set()
    for header in headers:
        raw = (header or "").strip()
        if not raw:
            continue
        folded = _fold_header(raw)
        target = _HEADER_ALIASES.get(folded)
        # Additional partial heuristics for Apollo / Snov.io / Explee variants
        if target is None:
            if "linkedin" in folded and "company" not in folded:
                target = "linkedin"
            elif "email" in folded or "e mail" in folded or "courriel" in folded:
                if "status" not in folded and "confidence" not in folded and "verified" not in folded:
                    target = "email"
            elif "siren" in folded or "siret" in folded or folded == "ice" or "identifiant" in folded:
                target = "registry_id"
            elif "note" in folded or "comment" in folded:
                target = "notes"
        if target and target != "custom_private" and target not in used_targets:
            mapping[raw] = target
            used_targets.add(target)
        else:
            mapping[raw] = "ignore"
    return mapping


def infer_registry_scheme(headers: list[str], mapping: dict[str, str]) -> str | None:
    """If a column named ICE/SIREN/SIRET/BCE/IDE/RC is mapped to registry_id, infer scheme automatically."""
    for col, target in mapping.items():
        if target == "registry_id":
            f = _fold_header(col)
            for scheme in ("ice", "siren", "siret", "bce", "ide", "rc"):
                if scheme in f.split():
                    return scheme.upper()
    return None


# ── Delimited Text (CSV / TXT) Decoding & Parsing ─────────────────────────────


def decode_text_bytes(raw_bytes: bytes) -> str:
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Fichier trop volumineux ({len(raw_bytes)} octets, maximum {MAX_UPLOAD_BYTES // (1024 * 1024)} Mo).")
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Impossible de décoder ce fichier texte (utilisez UTF-8 ou Windows-1252).")


def detect_delimiter(sample_text: str) -> str:
    lines = [ln for ln in sample_text.splitlines()[:20] if ln.strip()]
    if not lines:
        return ";"
    scores: dict[str, int] = {}
    for sep in (";", ",", "\t"):
        counts = [ln.count(sep) for ln in lines[:10]]
        if counts and min(counts) > 0:
            # Prefer consistent column count across lines
            consistency = 10 if len(set(counts)) == 1 else 1
            scores[sep] = sum(counts) * consistency
    if not scores:
        return ";"
    return max(scores.items(), key=lambda kv: kv[1])[0]


def _parse_delimited_grid(raw_bytes: bytes, *, delimiter: str | None = None) -> tuple[list[list[str]], str]:
    text = decode_text_bytes(raw_bytes)
    chosen = delimiter if delimiter in (",", ";", "\t") else detect_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=chosen)
    grid: list[list[str]] = []
    for row in reader:
        if len(grid) >= MAX_PARSED_ROWS + 20:
            raise ValueError("Fichier trop long. Divisez-le en lots de 5 000 lignes maximum.")
        grid.append([cell[:MAX_CELL_CHARS] for cell in row[:MAX_COLUMNS]])
    return grid, chosen


# ── Stdlib XLSX Reader (Multi-Sheet, Safe Zip-Bomb Cap, Exact Text) ──────────


def _col_letters_to_index(letters: str) -> int:
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _read_zip_member_capped(zf: zipfile.ZipFile, name: str, budget: list[int]) -> bytes:
    info = zf.getinfo(name)
    if info.file_size > MAX_XLSX_UNCOMPRESSED_BYTES or budget[0] + info.file_size > MAX_XLSX_UNCOMPRESSED_BYTES:
        raise ValueError("Le fichier Excel dépasse la limite de taille décompressée autorisée (32 Mo).")
    if info.file_size > 1_000_000 and info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_XLSX_COMPRESSION_RATIO:
        raise ValueError("Fichier XLSX refusé : taux de compression anormalement élevé (protection anti-bombe ZIP).")
    chunks: list[bytes] = []
    read_total = 0
    with zf.open(name, "r") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            read_total += len(chunk)
            budget[0] += len(chunk)
            if read_total > MAX_XLSX_UNCOMPRESSED_BYTES or budget[0] > MAX_XLSX_UNCOMPRESSED_BYTES:
                raise ValueError("Le fichier Excel dépasse la limite de taille décompressée autorisée (32 Mo).")
            chunks.append(chunk)
    return b"".join(chunks)


def _safe_parse_xml(xml_bytes: bytes) -> ET.Element:
    if _XML_DANGEROUS_RE.search(xml_bytes):
        raise ValueError("Fichier XLSX refusé : déclaration XML dangereuse (DOCTYPE/ENTITY).")
    return ET.fromstring(xml_bytes)


def _parse_xlsx_sheets(raw_bytes: bytes, *, sheet_name: str | None = None) -> tuple[list[str], str, list[list[str]]]:
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Fichier Excel trop volumineux (maximum {MAX_UPLOAD_BYTES // (1024 * 1024)} Mo).")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("Fichier XLSX invalide ou corrompu.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_XLSX_ENTRIES:
            raise ValueError("Fichier XLSX refusé : trop d’entrées internes dans le classeur.")
        budget = [0]
        total_declared = 0
        for info in infos:
            entry_lower = info.filename.lower().replace("\\", "/")
            if any(marker in entry_lower for marker in _XLSX_FORBIDDEN_PART_MARKERS) or (
                entry_lower.startswith("xl/") and entry_lower.endswith(".bin")
            ):
                raise ValueError("Fichier XLSX refusé : macros, objets intégrés ou liaisons externes détectés.")
            if info.file_size > 1_000_000 and info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_XLSX_COMPRESSION_RATIO:
                raise ValueError("Fichier XLSX refusé : taux de compression anormalement élevé (protection anti-bombe ZIP).")
            total_declared += max(0, info.file_size)
        if total_declared > MAX_XLSX_UNCOMPRESSED_BYTES:
            raise ValueError("Fichier XLSX refusé : taille décompressée excessive (protection anti-bombe ZIP).")

        names_set = set(zf.namelist())
        if "xl/workbook.xml" not in names_set:
            raise ValueError("Structure XLSX incomplète (xl/workbook.xml absent).")

        # Read workbook sheet list + relationship targets
        wb_root = _safe_parse_xml(_read_zip_member_capped(zf, "xl/workbook.xml", budget))
        rels_map: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names_set:
            rels_root = _safe_parse_xml(_read_zip_member_capped(zf, "xl/_rels/workbook.xml.rels", budget))
            for rel in rels_root:
                if _strip_ns(rel.tag) == "Relationship":
                    # Never follow external relationships
                    if str(rel.attrib.get("TargetMode") or "").strip().lower() == "external":
                        continue
                    rid = rel.attrib.get("Id", "")
                    target = rel.attrib.get("Target", "").lstrip("/")
                    if rid and target and ".." not in target:
                        if not target.startswith("xl/"):
                            target = "xl/" + target
                        rels_map[rid] = target

        sheets: list[tuple[str, str]] = []
        for elem in wb_root.iter():
            if _strip_ns(elem.tag) == "sheet":
                sname = elem.attrib.get("name", f"Feuille {len(sheets) + 1}")
                rid = ""
                for ak, av in elem.attrib.items():
                    if _strip_ns(ak) == "id":
                        rid = av
                        break
                target = rels_map.get(rid) or f"xl/worksheets/sheet{len(sheets) + 1}.xml"
                if target in names_set:
                    sheets.append((sname, target))
                    if len(sheets) > MAX_XLSX_SHEETS:
                        raise ValueError(f"Fichier XLSX refusé : trop de feuilles (maximum {MAX_XLSX_SHEETS}).")

        if not sheets:
            raise ValueError("Aucune feuille exploitable trouvée dans le classeur Excel.")

        sheet_names = [s[0] for s in sheets]
        chosen_name, chosen_target = sheets[0]
        if sheet_name:
            for sname, starget in sheets:
                if sname == sheet_name:
                    chosen_name, chosen_target = sname, starget
                    break

        # Read sharedStrings if present
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names_set:
            ss_root = _safe_parse_xml(_read_zip_member_capped(zf, "xl/sharedStrings.xml", budget))
            for si in ss_root:
                if _strip_ns(si.tag) == "si":
                    parts = [t.text or "" for t in si.iter() if _strip_ns(t.tag) == "t"]
                    shared_strings.append("".join(parts)[:MAX_CELL_CHARS])

        # Parse chosen worksheet (never evaluate <f> formula elements)
        ws_root = _safe_parse_xml(_read_zip_member_capped(zf, chosen_target, budget))
        grid: list[list[str]] = []
        cells_seen = 0
        for row_el in ws_root.iter():
            if _strip_ns(row_el.tag) != "row":
                continue
            if len(grid) >= MAX_PARSED_ROWS + 20:
                raise ValueError("Feuille trop longue. Divisez-la en lots de 5 000 lignes maximum.")
            physical_row = row_el.attrib.get("r", "")
            if physical_row.isdecimal():
                if int(physical_row) > MAX_PARSED_ROWS + 20:
                    raise ValueError("Feuille trop longue. Supprimez les lignes vides ou divisez le fichier.")
                while len(grid) < int(physical_row) - 1:
                    grid.append([])
            row_cells: dict[int, str] = {}
            max_col = -1
            for c_el in row_el:
                if _strip_ns(c_el.tag) != "c":
                    continue
                cells_seen += 1
                if cells_seen > MAX_XLSX_TOTAL_CELLS:
                    raise ValueError("Feuille Excel refusée : nombre excessif de cellules.")
                ref = c_el.attrib.get("r", "")
                m = _CELL_REF_RE.match(ref)
                col_idx = _col_letters_to_index(m.group(1)) if m else (max_col + 1)
                if col_idx >= MAX_COLUMNS:
                    continue
                max_col = max(max_col, col_idx)
                ctype = c_el.attrib.get("t", "")
                val = ""
                if ctype == "s":
                    v_el = next((x for x in c_el if _strip_ns(x.tag) == "v"), None)
                    if v_el is not None and v_el.text is not None:
                        try:
                            val = shared_strings[int(v_el.text)]
                        except (ValueError, IndexError):
                            val = ""
                elif ctype == "inlineStr":
                    parts = [t.text or "" for t in c_el.iter() if _strip_ns(t.tag) == "t"]
                    val = "".join(parts)
                elif ctype == "b":
                    v_el = next((x for x in c_el if _strip_ns(x.tag) == "v"), None)
                    val = "oui" if (v_el is not None and v_el.text == "1") else "non"
                else:
                    v_el = next((x for x in c_el if _strip_ns(x.tag) == "v"), None)
                    if v_el is not None and v_el.text is not None:
                        val = v_el.text
                row_cells[col_idx] = val[:MAX_CELL_CHARS]
            if max_col >= 0:
                grid.append([row_cells.get(i, "") for i in range(max_col + 1)])
            else:
                grid.append([])

        return sheet_names, chosen_name, grid


# ── Unified Parse & Row Mapping API ──────────────────────────────────────────


@dataclass
class ParsedImportFile:
    file_name: str
    file_format: str  # csv | xlsx | txt
    sheets: list[str]
    selected_sheet: str | None
    delimiter: str | None
    header_row: int  # 1-based
    headers: list[str]
    raw_preview_rows: list[list[str]]  # first 6 raw rows of sheet (so user can spot title banner)
    sample_records: list[dict[str, str]]  # first 8 records after header_row
    total_data_rows: int
    detected_preset: str
    recommended_source_code: str
    suggested_mapping: dict[str, str]
    all_rows: list[tuple[int, dict[str, str]]]  # (1-based source row number, {header: value})


def _auto_detect_header_row(grid: list[list[str]]) -> int:
    """Detect whether row 1 is a single-cell banner/title before the real header row."""
    if not grid:
        return 1
    non_empty_counts = [sum(1 for c in r if (c or "").strip()) for r in grid[:5]]
    if len(non_empty_counts) >= 2 and non_empty_counts[0] <= 1 and non_empty_counts[1] >= 2:
        return 2
    if len(non_empty_counts) >= 3 and non_empty_counts[0] <= 1 and non_empty_counts[1] <= 1 and non_empty_counts[2] >= 2:
        return 3
    return 1


def parse_import_file(
    *,
    file_name: str,
    raw_bytes: bytes,
    sheet_name: str | None = None,
    delimiter: str | None = None,
    header_row: int | None = None,
) -> ParsedImportFile:
    """Parse CSV, delimited TXT, or XLSX safely into headers, preview, and structured records."""
    lower = (file_name or "").strip().lower()
    if lower.endswith(".xlsx"):
        fmt = "xlsx"
        _sniff_and_reject_dangerous_bytes(file_name, raw_bytes)
        sheets, selected_sheet, grid = _parse_xlsx_sheets(raw_bytes, sheet_name=sheet_name)
        used_delimiter = None
    elif lower.endswith(".txt") or lower.endswith(".tsv"):
        fmt = "txt"
        _sniff_and_reject_dangerous_bytes(file_name, raw_bytes)
        sheets, selected_sheet = [], None
        grid, used_delimiter = _parse_delimited_grid(raw_bytes, delimiter=delimiter)
    elif lower.endswith(".csv"):
        fmt = "csv"
        _sniff_and_reject_dangerous_bytes(file_name, raw_bytes)
        sheets, selected_sheet = [], None
        grid, used_delimiter = _parse_delimited_grid(raw_bytes, delimiter=delimiter)
    else:
        raise ValueError("Format non pris en charge. Utilisez un fichier CSV, XLSX ou TXT délimité.")

    if not grid:
        raise ValueError("Le fichier est vide.")

    resolved_header_row = header_row if (header_row is not None and header_row >= 1) else _auto_detect_header_row(grid)
    if resolved_header_row > len(grid):
        raise ValueError(f"La ligne d'en-tête {resolved_header_row} dépasse le nombre de lignes du fichier ({len(grid)}).")

    raw_headers = grid[resolved_header_row - 1]
    headers: list[str] = []
    seen_counts: dict[str, int] = {}
    for idx, h in enumerate(raw_headers, start=1):
        base = (h or "").strip() or f"Colonne {idx}"
        count = seen_counts.get(base, 0)
        seen_counts[base] = count + 1
        headers.append(base if count == 0 else f"{base} ({count + 1})")

    all_rows: list[tuple[int, dict[str, str]]] = []
    for row_idx in range(resolved_header_row, len(grid)):
        cells = grid[row_idx]
        if not any((c or "").strip() for c in cells):
            continue
        record: dict[str, str] = {}
        for col_i, hname in enumerate(headers):
            val = cells[col_i] if col_i < len(cells) else ""
            record[hname] = val.strip() if isinstance(val, str) else str(val)
        all_rows.append((row_idx + 1, record))
        if len(all_rows) > MAX_PARSED_ROWS:
            raise ValueError("Divisez le fichier en lots de 5 000 lignes maximum.")

    preset, rec_source = detect_source_preset(headers)
    suggested = infer_column_mapping(headers)

    return ParsedImportFile(
        file_name=file_name,
        file_format=fmt,
        sheets=sheets,
        selected_sheet=selected_sheet,
        delimiter=used_delimiter,
        header_row=resolved_header_row,
        headers=headers,
        raw_preview_rows=grid[:min(len(grid), max(6, resolved_header_row + 2))],
        sample_records=[rec for _, rec in all_rows[:8]],
        total_data_rows=len(all_rows),
        detected_preset=preset,
        recommended_source_code=rec_source,
        suggested_mapping=suggested,
        all_rows=all_rows,
    )


def detect_repeated_headers(raw_headers: list[str]) -> list[dict[str, Any]]:
    """Detect repeated raw column headers (case/whitespace-insensitive) and their positions.

    Returns a list of groups with `raw_label`, `normalized`, `positions` (1-based),
    and `headers` (deduplicated header keys produced by `parse_import_file`).
    """
    groups: dict[str, dict[str, Any]] = {}
    seen_counts: dict[str, int] = {}
    for idx, h in enumerate(raw_headers, start=1):
        base = (h or "").strip() or f"Colonne {idx}"
        count = seen_counts.get(base, 0)
        seen_counts[base] = count + 1
        dedup_key = base if count == 0 else f"{base} ({count + 1})"
        norm = _fold_header(base)
        entry = groups.setdefault(
            norm,
            {"raw_label": base, "normalized": norm, "positions": [], "headers": []},
        )
        entry["positions"].append(idx)
        entry["headers"].append(dedup_key)
    return [g for g in groups.values() if len(g["positions"]) > 1]


def validate_column_mapping(
    headers: list[str],
    mapping: dict[str, str],
    *,
    raw_headers: list[str] | None = None,
    sample_records: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Validate a column mapping to prevent silent loss, duplicate targets, or incompatible fields.

    Returns `{ok, errors, warnings, repeated_headers, duplicate_targets, incompatible_groups, ignored_non_empty}`.
    """
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    target_to_cols: dict[str, list[str]] = {}
    mapped_count = 0

    for col in headers:
        target = mapping.get(col, "ignore") or "ignore"
        if target == "ignore" or target not in VALID_TARGET_KEYS:
            continue
        mapped_count += 1
        target_to_cols.setdefault(target, []).append(col)

    duplicate_targets: dict[str, list[str]] = {}
    for target, cols in target_to_cols.items():
        if target == "custom_private":
            continue
        if len(cols) > 1:
            duplicate_targets[target] = cols
            errors.append(
                {
                    "code": "duplicate_target",
                    "target": target,
                    "columns": cols,
                    "message": (
                        f"Plusieurs colonnes ({', '.join(cols)}) pointent vers le champ « {target} ». "
                        "Choisissez une seule colonne ou sélectionnez Ignorer."
                    ),
                }
            )

    incompatible_groups: list[dict[str, Any]] = []
    has_full = "full_name" in target_to_cols
    has_parts = "first_name" in target_to_cols or "last_name" in target_to_cols
    if has_full and has_parts:
        cols = list(target_to_cols.get("full_name", []))
        cols.extend(target_to_cols.get("first_name", []))
        cols.extend(target_to_cols.get("last_name", []))
        group = {
            "code": "full_name_split_conflict",
            "columns": cols,
            "message": (
                "Conflit de correspondance : « Nom complet » ne peut pas être combiné avec « Prénom » ou « Nom ». "
                "Choisissez soit le nom complet, soit prénom/nom séparés."
            ),
        }
        incompatible_groups.append(group)
        errors.append(group)

    if mapped_count == 0:
        errors.append(
            {
                "code": "no_mapped_columns",
                "columns": [],
                "message": "Aucune colonne exploitable n’est sélectionnée. Associez au moins un champ avant de continuer.",
            }
        )

    repeated_headers = detect_repeated_headers(raw_headers) if raw_headers is not None else []
    if repeated_headers:
        for grp in repeated_headers:
            warnings.append(
                {
                    "code": "repeated_header",
                    "columns": grp["headers"],
                    "positions": grp["positions"],
                    "raw_label": grp["raw_label"],
                    "message": (
                        f"En-tête répété « {grp['raw_label']} » aux colonnes "
                        f"{', '.join(str(p) for p in grp['positions'])}. Vérifiez l’affectation de chaque colonne."
                    ),
                }
            )

    ignored_non_empty: list[str] = []
    if sample_records:
        for col in headers:
            if (mapping.get(col, "ignore") or "ignore") != "ignore":
                continue
            if any(str(rec.get(col, "")).strip() for rec in sample_records):
                ignored_non_empty.append(col)
        if ignored_non_empty:
            warnings.append(
                {
                    "code": "ignored_non_empty",
                    "columns": ignored_non_empty,
                    "message": (
                        f"Colonnes non vides ignorées ({len(ignored_non_empty)}) : "
                        f"{', '.join(ignored_non_empty)}."
                    ),
                }
            )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "repeated_headers": repeated_headers,
        "duplicate_targets": duplicate_targets,
        "incompatible_groups": incompatible_groups,
        "ignored_non_empty": ignored_non_empty,
    }


def apply_mapping_to_rows(
    parsed: ParsedImportFile,
    mapping: dict[str, str],
    *,
    excluded_row_numbers: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Transform parsed file rows into server-ready `ImportRowInput` dicts with formula sanitization."""
    excluded = {int(r) for r in excluded_row_numbers} if excluded_row_numbers else set()
    inferred_scheme = infer_registry_scheme(parsed.headers, mapping)
    out: list[dict[str, Any]] = []
    for row_num, rec in parsed.all_rows:
        if row_num in excluded:
            continue
        item: dict[str, Any] = {"row_number": row_num, "custom_fields": {}, "phone_private": True}
        for col_name, target in mapping.items():
            if target == "ignore" or target not in VALID_TARGET_KEYS:
                continue
            raw_val = rec.get(col_name, "")
            cleaned = sanitize_imported_cell(raw_val, field_hint=target)
            if not cleaned:
                continue
            if target == "custom_private":
                item["custom_fields"][col_name] = cleaned
            else:
                item[target] = cleaned
        if item.get("registry_id") and not item.get("registry_scheme") and inferred_scheme:
            item["registry_scheme"] = inferred_scheme
        out.append(item)
    return out


# ── Blank Template Generators (Zero Contact Data!) ────────────────────────────


BLANK_TEMPLATE_HEADERS: dict[str, list[str]] = {
    "mixed": [
        "Entreprise",
        "Domaine",
        "Secteur",
        "Pays siège",
        "Identifiant légal",
        "Pays de travail",
        "Ville de travail",
        "Standard entreprise",
        "Prénom",
        "Nom",
        "Poste",
        "E-mail professionnel",
        "LinkedIn",
        "Téléphone direct",
        "Notes privées",
    ],
    "companies": [
        "Entreprise",
        "Domaine",
        "Site web",
        "Secteur",
        "Pays siège",
        "Identifiant légal",
        "Pays de travail",
        "Ville de travail",
        "Adresse",
        "Standard entreprise",
        "Notes privées",
    ],
    "contacts": [
        "Prénom",
        "Nom",
        "Poste",
        "Entreprise",
        "Domaine",
        "Pays de travail",
        "Ville de travail",
        "E-mail professionnel",
        "LinkedIn",
        "Téléphone direct",
        "Notes privées",
    ],
}


def generate_blank_csv_template(kind: str = "mixed") -> bytes:
    """Return a UTF-8-BOM semicolon CSV blank template with headers ONLY (zero contact rows)."""
    cols = BLANK_TEMPLATE_HEADERS.get(kind, BLANK_TEMPLATE_HEADERS["mixed"])
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(cols)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _col_index_to_letters(idx: int) -> str:
    letters = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def generate_blank_xlsx_template(kind: str = "mixed") -> bytes:
    """Return a minimal valid `.xlsx` workbook containing ONLY the header row (zero contact data)."""
    cols = BLANK_TEMPLATE_HEADERS.get(kind, BLANK_TEMPLATE_HEADERS["mixed"])
    return build_xlsx_bytes({"Modele": [cols]})


def build_xlsx_bytes(sheets: dict[str, list[list[str]]]) -> bytes:
    """Build a minimal valid multi-sheet `.xlsx` file using Python stdlib only (no openpyxl needed)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        sheet_items = list(sheets.items())
        # [Content_Types].xml
        ct_overrides = [
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        ]
        wb_sheets = []
        wb_rels = []
        for idx, (sname, rows) in enumerate(sheet_items, start=1):
            ct_overrides.append(
                f'<Override PartName="/xl/worksheets/sheet{idx}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            wb_sheets.append(f'<sheet name="{_xml_escape(sname)}" sheetId="{idx}" r:id="rId{idx}"/>')
            wb_rels.append(
                f'<Relationship Id="rId{idx}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{idx}.xml"/>'
            )
            row_xml_parts = []
            for r_idx, row in enumerate(rows, start=1):
                cells_xml = []
                for c_idx, val in enumerate(row):
                    ref = f"{_col_index_to_letters(c_idx)}{r_idx}"
                    cells_xml.append(
                        f'<c r="{ref}" t="inlineStr"><is><t>{_xml_escape(str(val))}</t></is></c>'
                    )
                row_xml_parts.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')
            ws_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
                "</worksheet>"
            )
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", ws_xml.encode("utf-8"))

        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'{"".join(ct_overrides)}'
            "</Types>"
        )
        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            "</Relationships>"
        )
        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{"".join(wb_sheets)}</sheets>'
            "</workbook>"
        )
        workbook_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(wb_rels)}'
            "</Relationships>"
        )
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", root_rels.encode("utf-8"))
        zf.writestr("xl/workbook.xml", workbook_xml.encode("utf-8"))
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels.encode("utf-8"))
    return buf.getvalue()
