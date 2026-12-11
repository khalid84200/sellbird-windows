from scripts import audit_windows_translations as audit


def test_reports_new_ui_messages_their_variables_and_possible_orphan(monkeypatch):
    html = "sellbird/web/index.html"
    javascript = "sellbird/web/app.js"
    python = "sellbird/integrations/smtp_mail.py"
    sources = {
        ("base", html): "<button>Old button</button>",
        ("head", html): "<button title='Delete draft'>New button</button>",
        ("head", javascript): "button.textContent = 'Send now';",
        ("head", python): "result = {'message': f'IMAP needs a password for {mailbox}'}",
    }
    monkeypatch.setattr(audit, "source_at", lambda ref, path: sources.get((ref, path), ""))
    monkeypatch.setattr(audit, "catalog_at", lambda ref: {"Old button", "New button"})
    report = audit.audit([html, javascript, python], "base", "head")
    assert f"{html}:1 — Delete draft" in report
    assert f"{javascript}:1 — Send now" in report
    assert f"{python}:1 — IMAP needs a password for {{mailbox}} (variables: {{mailbox}})" in report
    assert "New button" not in report
    assert "these removed messages" in report
    assert "Old button" in report
