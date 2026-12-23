"""Real local parser tests for Gemini Mission 05 (zero mocks, fictional data only)."""

import io
import zipfile

import pytest

from sellbird.import_parser import (
    apply_mapping_to_rows,
    build_xlsx_bytes,
    detect_repeated_headers,
    parse_import_file,
    sanitize_imported_cell,
    validate_column_mapping,
)


@pytest.mark.parametrize(
    "encoding,delim",
    [("utf-8-sig", ";"), ("utf-8", ","), ("cp1252", ";"), ("utf-8", "\t")],
)
def test_csv_txt_encodings_delimiters_and_accents(encoding, delim):
    header = delim.join(
        ["Entreprise", "Pays siège", "Pays de travail", "Ville de travail", "Standard entreprise", "Téléphone direct", "Notes privées", "E-mail"]
    )
    row = delim.join(
        ["Atelier Éclair", "FR", "MA", "Kénitra", "+212522112233", "+212666334455", "Note privée équipe", "salma@atelier.test"]
    )
    ext = "tsv" if delim == "\t" else "csv"
    parsed = parse_import_file(file_name=f"equipe.{ext}", raw_bytes=f"{header}\n{row}\n".encode(encoding))
    assert parsed.total_data_rows == 1
    assert parsed.suggested_mapping["Pays siège"] == "hq_country"
    assert parsed.suggested_mapping["Pays de travail"] == "work_country"
    assert parsed.suggested_mapping["Ville de travail"] == "work_city"
    assert parsed.suggested_mapping["Standard entreprise"] == "company_phone"
    assert parsed.suggested_mapping["Téléphone direct"] == "phone"
    assert parsed.suggested_mapping["Notes privées"] == "notes"

    rows = apply_mapping_to_rows(parsed, parsed.suggested_mapping)
    assert len(rows) == 1
    assert rows[0]["company_name"] == "Atelier Éclair"
    assert rows[0]["hq_country"] == "FR"
    assert rows[0]["work_country"] == "MA"
    assert rows[0]["work_city"] == "Kénitra"
    assert rows[0]["company_phone"] == "+212522112233"
    assert rows[0]["phone"] == "+212666334455"
    assert rows[0]["phone_private"] is True
    assert rows[0]["notes"] == "Note privée équipe"


def test_arabic_and_formula_neutralization_preserves_international_phone():
    raw = (
        "Entreprise;Nom complet;Téléphone direct;Notes privées\n"
        "شركة أطلس;سلمى الإدريسي;+212 6 11 22 33 44;=CMD|' /C calc'!A0\n"
        "+SUM(1,2);-2+3;+212 5 22 00 11 22;@HYPERLINK(\"http://evil.test\")\n"
    ).encode("utf-8")
    parsed = parse_import_file(file_name="arabe.csv", raw_bytes=raw)
    rows = apply_mapping_to_rows(parsed, parsed.suggested_mapping)
    assert rows[0]["company_name"] == "شركة أطلس"
    assert rows[0]["full_name"] == "سلمى الإدريسي"
    assert rows[0]["phone"] == "+212 6 11 22 33 44"
    assert rows[0]["notes"].startswith("'=")
    assert rows[1]["company_name"].startswith("'+SUM")
    assert rows[1]["full_name"].startswith("'-2+3")
    assert rows[1]["phone"] == "+212 5 22 00 11 22"
    assert rows[1]["notes"].startswith("'@HYPERLINK")
    assert sanitize_imported_cell("+212611223344", field_hint="phone") == "+212611223344"


def test_xlsx_multisheet_and_header_row_beyond_six():
    banner_rows = [[f"Titre {i}"] for i in range(1, 8)]
    headers = ["Entreprise", "Email", "ICE", "Ville de travail"]
    data = [["Atlas SA", "info@atlas.test", "001234567890123", "Tanger"]]
    xlsx = build_xlsx_bytes(
        {
            "Info": [["Ignore"]],
            "Cibles": banner_rows + [headers] + data,
        }
    )
    parsed = parse_import_file(file_name="classeur.xlsx", raw_bytes=xlsx, sheet_name="Cibles", header_row=8)
    assert parsed.selected_sheet == "Cibles"
    assert parsed.header_row == 8
    assert parsed.total_data_rows == 1
    assert len(parsed.raw_preview_rows) >= 8
    assert parsed.raw_preview_rows[7] == headers

    rows = apply_mapping_to_rows(parsed, parsed.suggested_mapping)
    assert rows[0]["registry_id"] == "001234567890123"
    assert rows[0]["registry_scheme"] == "ICE"


def test_malformed_files_are_rejected_cleanly():
    with pytest.raises(ValueError, match="Format non pris en charge"):
        parse_import_file(file_name="notes.pdf", raw_bytes=b"%PDF-1.4")
    with pytest.raises(ValueError, match="vide"):
        parse_import_file(file_name="empty.csv", raw_bytes=b"")
    with pytest.raises(ValueError, match="invalide ou corrompu"):
        parse_import_file(file_name="bad.xlsx", raw_bytes=b"not-a-zip")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", "<workbook/>")
    with pytest.raises(ValueError, match="Aucune feuille"):
        parse_import_file(file_name="nosheet.xlsx", raw_bytes=buf.getvalue())

    with pytest.raises(ValueError, match="dépasse le nombre de lignes"):
        parse_import_file(file_name="short.csv", raw_bytes=b"A;B\n1;2\n", header_row=10)


def test_repeated_headers_and_mapping_validation_prevent_silent_loss():
    raw = (
        "Entreprise;Email;email;Nom complet;Prénom;Champ Libre;Colonne Vide\n"
        "Atlas;first@atlas.test;second@atlas.test;Salma Test;Salma;Val1;\n"
    ).encode("utf-8")
    parsed = parse_import_file(file_name="dup.csv", raw_bytes=raw)
    raw_hdr = parsed.raw_preview_rows[parsed.header_row - 1]
    repeated = detect_repeated_headers(raw_hdr)
    assert len(repeated) == 1
    assert repeated[0]["positions"] == [2, 3]
    assert repeated[0]["headers"] == ["Email", "email"]

    # Default suggested mapping maps full_name + first_name -> incompatible!
    val_default = validate_column_mapping(
        parsed.headers,
        parsed.suggested_mapping,
        raw_headers=raw_hdr,
        sample_records=parsed.sample_records,
    )
    assert val_default["ok"] is False
    assert any(e["code"] == "full_name_split_conflict" for e in val_default["errors"])
    assert any(w["code"] == "repeated_header" for w in val_default["warnings"])
    assert "email" in val_default["ignored_non_empty"]
    assert "Champ Libre" in val_default["ignored_non_empty"]

    # Duplicate target (Email + email both mapped to email) must block
    dup_map = {**parsed.suggested_mapping, "email": "email", "Prénom": "ignore"}
    val_dup = validate_column_mapping(parsed.headers, dup_map, raw_headers=raw_hdr)
    assert val_dup["ok"] is False
    assert "email" in val_dup["duplicate_targets"]

    # All ignored must block
    val_none = validate_column_mapping(parsed.headers, {h: "ignore" for h in parsed.headers})
    assert val_none["ok"] is False
    assert any(e["code"] == "no_mapped_columns" for e in val_none["errors"])

    # Multiple custom_private columns are allowed together
    clean_map = {
        "Entreprise": "company_name",
        "Email": "email",
        "email": "custom_private",
        "Nom complet": "full_name",
        "Prénom": "ignore",
        "Champ Libre": "custom_private",
        "Colonne Vide": "ignore",
    }
    val_ok = validate_column_mapping(parsed.headers, clean_map, raw_headers=raw_hdr, sample_records=parsed.sample_records)
    assert val_ok["ok"] is True


def test_apply_mapping_to_rows_excludes_selected_row_numbers():
    raw = (
        "Entreprise;Email\n"
        "Alpha;a@alpha.test\n"
        "Beta;b@beta.test\n"
        "Gamma;c@gamma.test\n"
    ).encode("utf-8")
    parsed = parse_import_file(file_name="rows.csv", raw_bytes=raw)
    kept = apply_mapping_to_rows(parsed, parsed.suggested_mapping, excluded_row_numbers={3})
    assert [r["row_number"] for r in kept] == [2, 4]
    assert [r["company_name"] for r in kept] == ["Alpha", "Gamma"]
