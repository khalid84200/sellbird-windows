"""Interactive setup wizard — walks you through everything Sellbird needs."""

import asyncio
import getpass
import logging
import os
import shutil
import sys
from pathlib import Path

import yaml

from pydantic import ValidationError

from sellbird.brain import Brain
from sellbird.config import COUNTRY_ALIASES, BrainConfig, normalize_prospect_country
from sellbird.integrations.precleared import GET_KEY_URL, SENDER_COUNTRIES, create_free_key
from sellbird.native_language import native_language
from sellbird.setup_language import SETUP_FR
from sellbird.state import StateManager

logger = logging.getLogger("sellbird.setup")

from sellbird.paths import PROJECT_ROOT
from sellbird.textio import read_user_text
ENV_FILE = PROJECT_ROOT / ".env"
ENV_EXAMPLE = PROJECT_ROOT / ".env.example"
CONFIG_FILE = PROJECT_ROOT / "sellbird.yaml"


def _tr(english: str, french: str | None = None) -> str:
    if native_language() == "fr":
        return french if french is not None else SETUP_FR.get(english, english)
    return english


def _print(message: str, **kwargs):
    print(_tr(message), **kwargs)


def _print_sellbird(message: str):
    """Print a message as Sellbird."""
    if text := _tr(message):
        print(_tr("\n  Sellbird: ", "\n  Sellbird : ") + text)


def _print_step(step: int, total: int, title: str):
    """Print a step header."""
    _print(f"\n{'─'*60}")
    _print(f"  {_tr('Step', 'Étape')} {step}/{total}{_tr(': ', ' : ')}{_tr(title)}")
    _print(f"{'─'*60}")


def _ask(prompt: str, default: str = "", required: bool = True, secret: bool = False) -> str:
    """Ask the user a question. secret=True hides input (passwords, API keys)."""
    suffix = f" [{default}]" if default else ""
    reader = getpass.getpass if secret else input
    while True:
        try:
            answer = reader(f"\n  → {_tr(prompt)}{suffix}{_tr(': ', ' : ')}").strip()
        except (EOFError, KeyboardInterrupt):
            _print("\n\n  Setup cancelled.")
            raise SystemExit(1)

        if not answer and default:
            return default
        if not answer and required:
            _print("    (required — please enter a value)")
            continue
        return answer


def _ask_yes_no(prompt: str, default: bool = True) -> bool:
    """Ask a yes/no question."""
    suffix = _tr(" [Y/n]", " [O/n]") if default else _tr(" [y/N]", " [o/N]")
    try:
        answer = input(f"\n  → {_tr(prompt)}{suffix}{_tr(': ', ' : ')}").strip().lower()
    except (EOFError, KeyboardInterrupt):
        _print("\n\n  Setup cancelled.")
        raise SystemExit(1)

    if not answer:
        return default
    return answer in ("y", "yes") or (native_language() == "fr" and answer in ("o", "oui"))


def _read_env_file() -> dict[str, str]:
    """The KEY=value pairs already in .env (comments and blank lines skipped)."""
    existing: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in read_user_text(ENV_FILE).splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                existing[key.strip()] = value.strip()
    return existing


def _config_file() -> Path:
    """The config Sellbird loads: sellbird.local.yaml (what `sellbird train` writes)
    wins over sellbird.yaml when it exists, as in config._find_config_file.
    Setup reads and writes this file, so its answers are the ones Sellbird uses."""
    local = CONFIG_FILE.with_name("sellbird.local.yaml")
    return local if local.exists() else CONFIG_FILE


def _current_precleared() -> dict:
    """compliance.precleared in the file setup writes to, or {} if there is none."""
    try:
        data = yaml.safe_load(read_user_text(_config_file()))
    except (OSError, yaml.YAMLError):
        return {}
    compliance = data.get("compliance") if isinstance(data, dict) else None
    section = compliance.get("precleared") if isinstance(compliance, dict) else None
    return section if isinstance(section, dict) else {}


def _sender_country(value, strict: bool = True) -> str:
    """A typed or saved sender country as its two-letter code ("uk" -> "GB").

    With ``strict`` (saved values), anything Precleared doesn't take becomes
    "", so a stale or mistyped setting is asked again rather than offered as
    the default. Without it (typed answers), the code comes back as typed so
    the caller can tell a wrong code from a blank one.
    """
    code = str(value or "").strip().upper()
    code = COUNTRY_ALIASES.get(code, code)
    if strict and code not in SENDER_COUNTRIES:
        return ""
    return code


def _saved_timezone() -> str:
    """usage.quiet_hours.timezone in the file setup writes to, or ""."""
    try:
        data = yaml.safe_load(read_user_text(_config_file()))
    except (OSError, yaml.YAMLError):
        return ""
    usage = data.get("usage") if isinstance(data, dict) else None
    quiet = usage.get("quiet_hours") if isinstance(usage, dict) else None
    zone = quiet.get("timezone") if isinstance(quiet, dict) else None
    return str(zone or "").strip()


def _save_precleared(config: dict, answers: dict) -> None:
    """Lay the setup answers over config's compliance.precleared, keeping the rest."""
    compliance = config.get("compliance")
    if not isinstance(compliance, dict):
        compliance = config["compliance"] = {}
    section = compliance.get("precleared")
    if not isinstance(section, dict):
        section = compliance["precleared"] = {}
    section.update(answers)


def _merge_answers(existing: dict, answers: dict) -> None:
    """Lay manual setup answers over existing config, skipping blank answers so
    they never wipe values already in the file."""
    for key, value in answers.items():
        if isinstance(value, dict) and isinstance(existing.get(key), dict):
            _merge_answers(existing[key], value)
        elif value not in ("", [], {}, None):
            existing[key] = value


def _product_configured() -> bool:
    """Whether the config names a real company and product, not the shipped
    placeholders (the same test the dashboard uses)."""
    try:
        data = yaml.safe_load(read_user_text(_config_file()))
    except (OSError, yaml.YAMLError):
        return False
    if not isinstance(data, dict):
        return False
    persona = data.get("persona") if isinstance(data.get("persona"), dict) else {}
    product = data.get("product") if isinstance(data.get("product"), dict) else {}
    return (persona.get("company") not in (None, "", "Your Company")
            and product.get("name") not in (None, "", "Your Product"))


def _check_claude_cli() -> bool:
    """Check if Claude CLI is installed and accessible."""
    return shutil.which("claude") is not None


def _check_codex_cli() -> bool:
    """Check if Codex CLI is installed and accessible."""
    from sellbird.codex import find_codex

    return find_codex() is not None


async def _test_claude(brain: Brain) -> bool:
    """Test that the configured Claude or Codex CLI answers."""
    response = await brain.think(
        "Respond with exactly: SELLBIRD_READY",
        session_id="sellbird-setup-test",
    )
    return "SELLBIRD_READY" in response


def _ask_brain_config() -> BrainConfig:
    """Ask which AI provider Sellbird should use."""
    _print_sellbird("Choose the AI provider Sellbird will use:")
    _print("    antigravity — Gemini API via Google AI Studio (recommended on Windows)")
    _print("    claude      — your Claude plan, via Claude Code")
    _print("    codex       — your ChatGPT plan, via the Codex CLI")
    default_provider = "antigravity" if sys.platform == "win32" else "claude"
    while True:
        provider = _ask(
            "Which one? (antigravity/claude/codex)",
            default=default_provider,
        ).lower()
        if provider == "codex":
            from sellbird.codex import CodexError, require_supported_platform
            try:
                require_supported_platform()
            except CodexError as e:
                _print(f"    ({e})")
                continue
        if provider in ("antigravity", "claude", "codex"):
            break
        _print("    (type antigravity, claude, or codex)")
    if provider == "codex":
        from sellbird.codex import SUGGESTED_MODEL
        _print(_tr(f"    {SUGGESTED_MODEL} is the Codex model Sellbird has verified as text-only",
                   f"    Sellbird a vérifié que le modèle Codex {SUGGESTED_MODEL} fonctionne en mode texte"))
        _print("    (no code-execution tools). Press Enter to use it, or type another.")
    while True:
        if provider == "codex":
            model = _ask("Model", default=SUGGESTED_MODEL, required=False)
        else:
            model = _ask("Model (leave blank for the default)", required=False)
        try:
            return BrainConfig(provider=provider, model=model)
        except ValidationError:
            _print("    (that doesn't look like a model name — try again or leave blank)")


async def _test_instantly(api_key: str) -> bool:
    """Test the Instantly API key."""
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                "https://api.instantly.ai/api/v2/accounts",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            return resp.status_code == 200
    except Exception:
        return False


class SetupWizard:
    def __init__(self):
        self.env_vars: dict[str, str] = {}
        self.config: dict = {}
        self.brain_config = BrainConfig()
        self.antigravity_ready = False
        # compliance.precleared answers to save; None leaves the config alone.
        self.precleared: dict | None = None
        # Whether _write_config saved the config, for the summary.
        self.config_saved = False
        # True when step 5 was answered by hand: self.config then holds
        # persona/product/icp that are not in sellbird.yaml yet.
        self.manual_product = False

    async def run(self):
        """Run the full interactive setup."""
        _print(_tr("""
╔══════════════════════════════════════════════════════════╗
║                                                          ║
║   Sellbird Setup Wizard                                  ║
║   Let's get you closing deals.                           ║
║                                                          ║
╚══════════════════════════════════════════════════════════╝""", """
╔══════════════════════════════════════════════════════════╗
║                                                          ║
║   Assistant de configuration de Sellbird                ║
║                                                          ║
╚══════════════════════════════════════════════════════════╝"""))

        _print_sellbird("Hey. I'm Sellbird. Let's get me set up so I can start")
        _print_sellbird("closing deals for you. I'll walk you through everything.")
        _print_sellbird("This takes about 5 minutes.\n")

        total_steps = 7

        # Step 1: Check prerequisites
        _print_step(1, total_steps, "Checking Prerequisites")
        await self._check_prerequisites()

        # Step 2: Connect email platform
        _print_step(2, total_steps, "Email Platform (Instantly)")
        await self._setup_email_platform()

        # Step 3: LinkedIn (optional)
        _print_step(3, total_steps, "LinkedIn (Optional)")
        self._setup_linkedin()

        # Step 4: Cloudflare crawling (optional)
        _print_step(4, total_steps, "Website Crawling (Optional)")
        self._setup_cloudflare()

        # Step 5: Train on product
        _print_step(5, total_steps, "Train Sellbird on Your Product")
        await self._setup_product()

        # Step 6: Configure behavior
        _print_step(6, total_steps, "Configure Behavior")
        self._setup_behavior()

        # Step 7: Cold-email check (optional)
        _print_step(7, total_steps, "Cold-Email Check (Optional)")
        self._setup_compliance()

        # Write everything
        self._write_env()
        self._write_config()

        # Final summary
        await self._print_summary()

    async def _check_prerequisites(self):
        """Pick the brain provider and verify its CLI/SDK is installed and working."""
        self.brain_config = _ask_brain_config()
        if self.brain_config.provider == "codex":
            await self._check_codex()
        elif self.brain_config.provider == "antigravity":
            await self._check_antigravity()
        else:
            await self._check_claude()

    async def _check_antigravity(self):
        from sellbird.antigravity_provider import (
            GEMINI_CONNECTION_MESSAGES, AntigravityClient, AntigravityError, resolve_api_key,
        )

        client = AntigravityClient(self.brain_config.model)
        saved_key = resolve_api_key(ENV_FILE)
        key = saved_key or self._ask_gemini_key()
        self.antigravity_ready = False
        while key:
            _print("  Testing the Gemini connection...", end=" ", flush=True)
            try:
                await client.test_connection(api_key=key)
            except AntigravityError as error:
                _print("✗ Failed")
                _print_sellbird(GEMINI_CONNECTION_MESSAGES.get(error.kind, GEMINI_CONNECTION_MESSAGES["transient"]))
                if error.kind not in ("auth", "missing"):
                    break
                key = self._ask_gemini_key()
            else:
                self.antigravity_ready = True
                if key != saved_key:
                    self.env_vars["GEMINI_API_KEY"] = key
                _print("✓ Connected")
                break
        if not self.antigravity_ready:
            _print_sellbird("Gemini is not connected. Sellbird cannot prepare campaigns until the connection works.")
            if not _ask_yes_no("Continue anyway?", default=False):
                raise SystemExit(1)
        self._check_python_packages()

    def _ask_gemini_key(self) -> str:
        from sellbird.antigravity_provider import valid_gemini_api_key

        _print_sellbird("Get your Gemini API key from https://aistudio.google.com/apikey.")
        while True:
            key = _ask("Gemini API key (input hidden, leave blank to skip)", required=False, secret=True)
            if not key or valid_gemini_api_key(key):
                return key
            _print_sellbird("Enter a valid Gemini API key.")

    async def _check_claude(self):
        # Check Claude CLI
        _print("\n  Checking Claude Code CLI...", end=" ")
        if _check_claude_cli():
            _print("✓ Found")
        else:
            _print("✗ Not found")
            _print_sellbird("I need Claude Code CLI to think. Install it from:")
            _print("         https://claude.ai/download")
            _print("\n         After installing, run 'claude login' to authenticate,")
            _print("         then re-run this setup.")
            raise SystemExit(1)

        # Test headless mode
        _print("  Testing Claude headless mode...", end=" ", flush=True)
        state = StateManager()
        await state.init_db()
        brain = Brain(state, self.brain_config)
        if await _test_claude(brain):
            _print("✓ Working")
        else:
            _print("✗ Failed")
            _print_sellbird("Claude CLI is installed but headless mode isn't working.")
            _print_sellbird("Make sure you're logged in: run 'claude login'")
            _print("\n         Also verify your Max subscription is active.")
            if not _ask_yes_no("Continue anyway?", default=False):
                raise SystemExit(1)
        self._check_python_packages()

    async def _check_codex(self):
        from sellbird.codex import (
            CODEX_INSTALL_HINT, CodexError, check_cli_version, check_native_auth,
        )

        if sys.platform == "win32":
            from sellbird.codex import CodexClient, launch_windows_login

            try:
                try:
                    check_native_auth()
                except CodexError:
                    launch_windows_login()
                    _ask("Complete the ChatGPT sign-in in the window that opened, then press Enter",
                         required=False)
                await CodexClient(model=self.brain_config.model).preflight()
            except CodexError as error:
                _print_sellbird(str(error))
                raise SystemExit(1) from None
            _print_sellbird("Codex connection verified.")
            self._check_python_packages()
            return

        _print("\n  Checking Codex CLI...", end=" ")
        if _check_codex_cli():
            _print("✓ Found")
        else:
            _print("✗ Not found")
            _print_sellbird("I need the Codex CLI to think with your ChatGPT plan:")
            _print(f"         {CODEX_INSTALL_HINT}")
            _print("\n         Then run 'codex login', choose 'Sign in with ChatGPT',")
            _print("         and re-run this setup.")
            raise SystemExit(1)

        _print("  Checking Codex CLI version...", end=" ")
        try:
            _print(f"✓ {check_cli_version()}")
        except CodexError as e:
            _print("✗ Not supported")
            _print_sellbird(str(e))
            raise SystemExit(1)

        _print("  Checking Codex ChatGPT login...", end=" ")
        try:
            check_native_auth()
            _print("✓ Found")
        except CodexError as e:
            _print("✗ Not ready")
            _print_sellbird(str(e))
            raise SystemExit(1)

        # A real (subscription, not API-billed) call through the same
        # isolated runtime Sellbird uses for every prompt.
        _print("  Testing Codex (isolated, no tools)...", end=" ", flush=True)
        state = StateManager()
        await state.init_db()
        brain = Brain(state, self.brain_config)
        if await _test_claude(brain):
            _print("✓ Working")
        else:
            _print("✗ Failed")
            _print_sellbird("Codex is installed but the test call failed. The log")
            _print_sellbird("above says why (login, plan limits, or isolation).")
            if not _ask_yes_no("Continue anyway?", default=False):
                raise SystemExit(1)
        self._check_python_packages()

    def _check_python_packages(self):
        # Check Python packages
        _print("  Checking Python dependencies...", end=" ")
        missing = []
        for pkg in ["httpx", "aiosqlite", "yaml", "pydantic", "bs4"]:
            try:
                __import__(pkg)
            except ImportError:
                missing.append(pkg)
        if not missing:
            _print("✓ All installed")
        else:
            _print(_tr("✗ Missing: ", "✗ Manquantes : ") + ", ".join(missing))
            _print("\n  Run: pip install -r requirements.txt")
            if not _ask_yes_no("Continue anyway?", default=False):
                raise SystemExit(1)

        if self.brain_config.provider != "antigravity" or self.antigravity_ready:
            _print_sellbird("Prerequisites look good. Let's keep going.")

    async def _setup_email_platform(self):
        """Configure Instantly API."""
        _print_sellbird("I need a cold email platform to send campaigns through.")
        _print_sellbird("Right now I support Instantly (recommended) and Woodpecker.")

        has_instantly = _ask_yes_no("Do you have an Instantly account?")

        if has_instantly:
            api_key = _ask("Instantly API key (from Settings → Integrations; input hidden)", secret=True)
            self.env_vars["INSTANTLY_API_KEY"] = api_key

            # Test the key
            _print("\n  Testing API key...", end=" ", flush=True)
            if await _test_instantly(api_key):
                _print("✓ Connected")
                _print_sellbird("Perfect. I can send campaigns through Instantly now.")
            else:
                _print("✗ Failed")
                _print_sellbird("Couldn't connect. The key might be wrong, or you might")
                _print_sellbird("need the Growth plan for API access. I'll save it anyway —")
                _print_sellbird("you can fix it later in .env.")
        else:
            _print_sellbird("No problem. You'll need one eventually to send emails.")
            _print_sellbird("Sign up at https://instantly.ai (Growth plan for API access).")
            _print_sellbird("Add your API key to .env later as INSTANTLY_API_KEY.")
            self.env_vars["INSTANTLY_API_KEY"] = ""

    def _setup_linkedin(self):
        """Configure LinkedIn credentials."""
        _print_sellbird("I can search LinkedIn to find prospects matching your ICP.")
        _print_sellbird("I'll log into your LinkedIn account using a browser, with")
        _print_sellbird("conservative rate limits and human-like pacing.")
        _print("\n  ⚠  Heads up: automating LinkedIn violates their Terms of Service.")
        _print("     Accounts doing this can be restricted or banned. Only use an")
        _print("     account you're comfortable putting at risk, and keep the")
        _print("     default rate limits. This is entirely optional.")

        use_linkedin = _ask_yes_no("Set up LinkedIn prospecting anyway?", default=False)

        if use_linkedin:
            email = _ask("LinkedIn email/username")
            password = _ask("LinkedIn password (input hidden)", secret=True)
            self.env_vars["LINKEDIN_EMAIL"] = email
            self.env_vars["LINKEDIN_PASSWORD"] = password

            _print_sellbird("Got it. I'll stay well under the rate limits and behave")
            _print_sellbird("like a careful human, but the ToS risk is yours to own.")
        else:
            _print_sellbird("That's fine. I can still find prospects via Google")
            _print_sellbird("and company websites. You can add LinkedIn later.")
            self.env_vars["LINKEDIN_EMAIL"] = ""
            self.env_vars["LINKEDIN_PASSWORD"] = ""

    def _setup_cloudflare(self):
        """Configure Cloudflare Browser Rendering for deep crawling."""
        _print_sellbird("When I train on a product website, I can crawl it deeply")
        _print_sellbird("using Cloudflare's Browser Rendering API. This means I can")
        _print_sellbird("handle JavaScript-heavy sites and crawl hundreds of pages.")
        _print_sellbird("It's $5/month for ~12,000 pages. Totally optional.")

        use_cloudflare = _ask_yes_no("Set up Cloudflare crawling?", default=False)

        if use_cloudflare:
            account_id = _ask("Cloudflare Account ID")
            api_token = _ask("Cloudflare API Token (needs Browser Rendering - Edit permission; input hidden)", secret=True)
            self.env_vars["CLOUDFLARE_ACCOUNT_ID"] = account_id
            self.env_vars["CLOUDFLARE_API_TOKEN"] = api_token
            _print_sellbird("Nice. I'll use Cloudflare for deep crawling during training.")
        else:
            _print_sellbird("No problem. I'll use my built-in crawler instead. It works")
            _print_sellbird("great for most sites — just can't render JavaScript.")
            self.env_vars["CLOUDFLARE_ACCOUNT_ID"] = ""
            self.env_vars["CLOUDFLARE_API_TOKEN"] = ""

    async def _setup_product(self):
        """Train Sellbird on the product — either via URL or manual entry."""
        _print_sellbird("Now the important part — I need to learn about what you're selling.")
        if self.brain_config.provider == "antigravity" and not self.antigravity_ready:
            _print_sellbird("Website training requires a working Gemini connection. Enter your product details manually for now.")
            method = "manual"
        else:
            _print_sellbird("I can either crawl your website and figure it out myself,")
            _print_sellbird("or you can tell me the basics manually.\n")
            method = _ask(
                "Train from website URL or enter manually? (url/manual)",
                default="url",
            ).lower()

        if method in ("url", "u", "website"):
            url = _ask("Your product's website URL (e.g. https://yourcompany.com)")

            _print_sellbird(_tr(f"Give me a minute — I'm going to crawl {url}",
                                f"Sellbird va explorer {url}"))
            _print_sellbird("and learn everything I can about your product.\n")

            from sellbird.trainer import Trainer
            trainer = Trainer(brain_config=self.brain_config)
            if self.brain_config.provider == "antigravity" and (key := self.env_vars.get("GEMINI_API_KEY")):
                from sellbird.antigravity_provider import AntigravityClient
                # Training runs before the wizard commits its answers to .env.
                trainer.brain.antigravity = AntigravityClient(self.brain_config.model, api_key=key)
            self.config = await trainer.train(url, str(_config_file())) or {}

            if self.config:
                _print_sellbird("Training complete! I've got a solid understanding")
                _print_sellbird("of your product now. Check sellbird.yaml to review")
                _print_sellbird("what I learned — tweak anything that looks off.")
                return

            _print_sellbird("Hmm, had trouble with that URL. Let's do it manually.")

        # Manual entry
        _print_sellbird("I'll ask you a few questions about your product.\n")

        company = _ask("Company name")
        product = _ask("Product/service name")
        description = _ask("One-line description (what does it do, who is it for?)")
        pricing = _ask("Pricing info", default="Contact for pricing")

        _print("\n  Enter 3-5 key benefits (one per line, empty line to finish):")
        benefits = []
        while True:
            b = _ask(f"  {_tr('Benefit', 'Avantage')} {len(benefits) + 1}", required=False)
            if not b:
                break
            benefits.append(b)

        _print_sellbird("Now let's define your ideal customer.\n")

        industries = _ask("Target industries (comma-separated)").split(",")
        industries = [i.strip() for i in industries if i.strip()]

        titles = _ask("Decision-maker titles (comma-separated)").split(",")
        titles = [t.strip() for t in titles if t.strip()]

        company_size = _ask("Target company size", default="10-200 employees")
        geography = _ask(
            "Target geography (for a city, include the state/country, "
            "e.g. 'Solon, Ohio' — an unqualified city name can silently "
            "geocode to the wrong place)",
            default="United States",
        ).split(",")
        geography = [g.strip() for g in geography if g.strip()]

        _print_sellbird("Now let's talk about your offer — what happens when someone's interested?\n")

        primary_offer = _ask(
            "What's your main offer? (e.g., 'SaaS subscription at $99/mo', 'Marketing retainer')",
            required=False,
        )
        entry_offer = _ask(
            "Any low-commitment entry offer? (e.g., 'Free trial', 'Free audit', 'Sample report')",
            default="",
            required=False,
        )

        _print("\n  What's the goal when someone shows interest?")
        _print("    1. Book a call")
        _print("    2. Start a free trial")
        _print("    3. Just get a reply / start a conversation")
        goal_choice = _ask("Goal (1/2/3)", default="1")
        goal_map = {"1": "book_call", "2": "start_trial", "3": "get_reply"}
        goal = goal_map.get(goal_choice, "book_call")

        booking_method = "suggest_times"
        booking_url = ""
        meeting_duration = "15 minutes"
        meeting_owner = ""

        if goal == "book_call":
            has_calendar = _ask_yes_no("Do you have a calendar booking link (Calendly, Cal.com, etc.)?")
            if has_calendar:
                booking_url = _ask("Booking URL")
                booking_method = "calendar_link"
            else:
                _print("\n  How should Sellbird suggest meeting times?")
                _print("    1. Suggest specific times ('How about Thursday at 2pm?')")
                _print("    2. Ask for their preference ('What does your calendar look like?')")
                method_choice = _ask("Method (1/2)", default="1")
                booking_method = "suggest_times" if method_choice == "1" else "ask_preference"

            meeting_duration = _ask("How long is the call?", default="15 minutes")
            meeting_owner = _ask("Who takes the meeting? (your name or role)", required=False)

        _print_sellbird("What persona should I use for outreach?\n")

        persona_name = _ask("My name (what prospects see)", default="Alex")
        persona_email = _ask("My email address")
        persona_role = _ask("My title/role", default="Business Development")

        self.config = {
            "persona": {
                "name": persona_name,
                "company": company,
                "role": persona_role,
                "email": persona_email,
                "linkedin": "",
                "tone": "professional, consultative, confident",
            },
            "product": {
                "name": product,
                "description": description,
                "pricing": pricing,
                "key_benefits": benefits or ["Benefit 1"],
                "objection_responses": {},
                "offer": {
                    "primary": primary_offer or "",
                    "entry": entry_offer or "",
                    "goal": goal,
                    "booking_method": booking_method,
                    "booking_url": booking_url,
                    "meeting_duration": meeting_duration,
                    "meeting_owner": meeting_owner or "",
                },
            },
            "icp": {
                "industries": industries or ["Technology"],
                "company_size": company_size,
                "titles": titles or ["VP", "Director"],
                "geography": geography,
            },
            "channels": {
                "email": {
                    "enabled": True,
                    "provider": "instantly",
                    "max_daily_sends": 50,
                },
                "linkedin": {
                    "enabled": bool(self.env_vars.get("LINKEDIN_EMAIL")),
                    "max_daily_connections": 20,
                    "max_daily_messages": 10,
                },
            },
            "usage": {
                "max_daily_claude_percent": 80,
                "heartbeat_interval_minutes": 15,
                "quiet_hours": {
                    "start": "22:00",
                    "end": "07:00",
                    "timezone": "America/New_York",
                },
            },
        }

        self.manual_product = True
        _print_sellbird("Got it. I have everything I need about your product.")

    def _setup_behavior(self):
        """Configure Sellbird's operational behavior."""
        _print_sellbird("Last thing — a few settings for how I operate.\n")

        # Usage limit
        _print("  I track my own Claude usage so I don't eat your whole daily quota.")
        usage_pct = _ask(
            "Max % of daily Claude usage I can consume",
            default="80",
        )
        try:
            usage_pct = min(100.0, max(1.0, float(usage_pct)))
        except ValueError:
            _print("    (didn't catch that — using 80)")
            usage_pct = 80.0

        # Heartbeat interval
        _print("\n  I wake up on a schedule to check for work.")
        interval = _ask(
            "How often should I check for work (minutes)?",
            default="15",
        )
        try:
            interval = max(1, int(interval))
        except ValueError:
            _print("    (didn't catch that — using 15)")
            interval = 15

        # Quiet hours
        _print("\n  I won't send emails or do outreach during quiet hours.")
        quiet_start = _ask("Quiet hours start (24h format)", default="22:00")
        quiet_end = _ask("Quiet hours end (24h format)", default="07:00")
        timezone = _ask("Your timezone", default="America/New_York")

        # Daily send limit
        daily_sends = _ask(
            "Max emails to send per day",
            default="50",
        )
        try:
            daily_sends = max(1, int(daily_sends))
        except ValueError:
            _print("    (didn't catch that — using 50)")
            daily_sends = 50
        if daily_sends > 200:
            _print("\n  ⚠  200+ sends/day from a fresh domain will torch your")
            _print("     deliverability. Warm up gradually (see docs/deliverability.md).")

        # Update config
        if self.config:
            self.config["usage"] = {
                "max_daily_claude_percent": usage_pct,
                "heartbeat_interval_minutes": interval,
                "quiet_hours": {
                    "start": quiet_start,
                    "end": quiet_end,
                    "timezone": timezone,
                },
            }
            if "channels" in self.config and "email" in self.config["channels"]:
                self.config["channels"]["email"]["max_daily_sends"] = daily_sends

        _print_sellbird("Perfect. All configured.")

    def _timezone(self) -> str:
        """The timezone this run of setup chose (step 6), else the saved one."""
        usage = self.config.get("usage") if isinstance(self.config, dict) else None
        quiet = usage.get("quiet_hours") if isinstance(usage, dict) else None
        zone = quiet.get("timezone") if isinstance(quiet, dict) else None
        return str(zone or "").strip() or _saved_timezone()

    def _setup_compliance(self):
        """Offer the optional per-recipient check through Precleared.

        Off unless the user says yes. Re-running setup offers the saved
        answers as the defaults, so pressing Enter never switches it off.
        A sender in a UK timezone is told the check is recommended, and GB
        is offered as their country; the check still waits for their yes.
        """
        current = _current_precleared()
        was_on = current.get("enabled") is True
        uk_sender = self._timezone() == "Europe/London"
        _print_sellbird("Before the first email to anyone new, I can ask Precleared")
        _print_sellbird("(precleared.dev) which cold-email rules apply to them. A UK")
        _print_sellbird("sole trader needs consent where a limited company doesn't,")
        _print_sellbird("and the address alone won't tell you which. Totally optional.")
        if uk_sender:
            # Recommended, not switched on: the check stays opt-in (#93).
            _print_sellbird("Recommended for a UK sender like you: under PECR, whether a cold")
            _print_sellbird("email is allowed turns on who the recipient is (a company or a")
            _print_sellbird("sole trader), and Precleared looks each one up on Companies House.")
        _print("\n  Anything that isn't a clear yes waits in the Outbox with the reason.")
        _print("  It checks mail sent through Gmail, Microsoft 365 or SMTP, not Instantly.")
        _print("  Precleared receives each new recipient's address, your country, how")
        _print("  the address was found, your product description and the recipient's")
        _print("  country when the company's location makes it certain, else your")
        _print("  prospects' country if you set one. It also gets the company's and")
        _print("  person's names, to find a UK company on the register; it doesn't")
        _print("  store the person's name.")

        if not _ask_yes_no("Turn on the cold-email check?", default=was_on):
            # Only touch the config to switch off a check that was on.
            self.precleared = {"enabled": False} if was_on else None
            _print_sellbird("No problem. You can turn it on later under")
            config_name = _config_file().name
            _print_sellbird(_tr(f"compliance.precleared in {config_name}.",
                                f"la section compliance.precleared de {config_name}."))
            return

        saved_country = _sender_country(current.get("sender_country"))
        # A UK timezone makes GB the likely answer; Enter takes it.
        default_country = saved_country or ("GB" if uk_sender else "")
        codes = ", ".join(SENDER_COUNTRIES)
        while True:
            country = _sender_country(_ask(
                _tr("Where is your business based? (two-letter code, e.g. GB or US",
                    "Où votre entreprise est-elle établie ? (code à deux lettres, par ex. GB ou US")
                + (")" if default_country else _tr("; blank to skip)", ", laissez vide pour ignorer)")),
                default=default_country,
                required=False,
            ), strict=False)
            if country in SENDER_COUNTRIES:
                break
            if not country:
                self.precleared = {"enabled": False} if was_on else None
                _print_sellbird("Precleared takes a sender based in one of these countries:")
                _print_sellbird(_tr(f"{codes}. I'll leave the check off for now.",
                                    f"{codes}. La vérification reste désactivée."))
                return
            _print(_tr(f"    (type one of {codes}, or leave it blank to skip)",
                       f"    (saisissez l’un de ces codes : {codes}, ou laissez vide pour ignorer)"))

        try:
            saved_prospects = normalize_prospect_country(current.get("prospect_country"))
        except ValueError:
            saved_prospects = ""
        hint = (_tr("type none if not", "saisissez none si plusieurs pays sont visés") if saved_prospects
                else _tr("blank if not", "laissez vide si plusieurs pays sont visés"))
        while True:
            answer = _ask(
                _tr(f"Your prospects' country, if they're all in one (e.g. US; {hint})",
                    f"Pays de vos prospects s’ils sont tous dans le même pays (par ex. US, {hint})"),
                default=saved_prospects,
                required=False,
            )
            if answer.strip().lower() == "none":
                prospects = ""
                break
            # "no" answers "if they're all in one" but is also Norway's code.
            if answer.strip().lower() == "no" and not _ask_yes_no(
                    "NO is Norway's code. Are your prospects all in Norway?", default=False):
                prospects = ""
                break
            try:
                prospects = normalize_prospect_country(answer)
                break
            except ValueError as e:
                _print(f"    ({e})")

        self.precleared = {
            "enabled": True,
            "sender_country": country,
            "prospect_country": prospects,
        }
        self._ask_precleared_key()

    def _ask_precleared_key(self):
        """Offer a free Precleared key. Enter keeps the current one, or skips.

        Without a key, Sellbird can get a free one for the user's email address
        right here, so nobody has to leave setup for a browser.
        """
        saved_key = _read_env_file().get("PRECLEARED_API_KEY", "").strip("'\" ")
        has_key = bool(saved_key or os.getenv("PRECLEARED_API_KEY", "").strip())
        if not has_key:
            _print_sellbird("Without a key Precleared allows 10 checks a day. A free key")
            _print_sellbird("gives Sellbird 100 a day for its first 14 days, then 25 a day.")
            key = self._get_free_precleared_key()
            if key:
                self.env_vars["PRECLEARED_API_KEY"] = key
                _print_sellbird("Got your free key and saved it to .env.")
                return
        key = _ask(
            "Precleared API key (input hidden; Enter keeps your current key)" if has_key
            else "Precleared API key (input hidden; Enter to skip)",
            required=False,
            secret=True,
        )
        if key:
            self.env_vars["PRECLEARED_API_KEY"] = key
            _print_sellbird("Saved the key to .env.")
        elif has_key:
            _print_sellbird("Keeping the key you already have.")
        else:
            self.env_vars["PRECLEARED_API_KEY"] = ""
            _print_sellbird("No problem: 10 checks a day without one. Run")
            _print_sellbird("`sellbird precleared-key` whenever you'd like a free key.")

    def _get_free_precleared_key(self) -> str:
        """Offer to get a free key for an email address. Returns the key, or
        "" to fall back to pasting one. The key is never printed."""
        if not _ask_yes_no("Get a free Precleared key now? It only needs your email address"):
            return ""
        _print("\n  Precleared receives the address to make the key")
        _print("  (privacy: https://precleared.dev/privacy).")
        country = (self.precleared or {}).get("sender_country", "")
        while True:
            email = _ask("Email address for the key (Enter to skip)", required=False)
            if not email:
                return ""
            result = create_free_key(email, country=country)
            if result.key:
                return result.key
            _print_sellbird(_tr(f"Couldn't get a key: {result.error}.", f"Impossible d’obtenir une clé : {result.error}."))
            if not result.bad_email:
                _print_sellbird(_tr(f"You can paste one from {GET_KEY_URL} instead.",
                                    f"Vous pouvez obtenir une clé sur {GET_KEY_URL}, puis la coller ici."))
                return ""

    def _write_env(self):
        """Write the .env file, preserving any existing variables we didn't touch."""
        existing = _read_env_file()

        # Wizard answers win, but never blank out a previously-set value
        # (e.g. re-running setup and skipping the LinkedIn step).
        merged = dict(existing)
        for key, value in self.env_vars.items():
            if value or key not in merged:
                merged[key] = value

        lines = [f"{key}={value}" for key, value in merged.items()]
        ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            ENV_FILE.chmod(0o600)  # credentials — owner read/write only
        except OSError:
            pass
        logger.info(f"Wrote {ENV_FILE}")

    def _write_config(self):
        """Write sellbird.yaml (only if we have manual config — trainer writes its own)."""
        from sellbird.trainer import brain_section

        config_file = _config_file()
        if self.config:
            self.config["brain"] = brain_section(self.brain_config)
        if self.config and not config_file.exists():
            if self.precleared:
                _save_precleared(self.config, self.precleared)
            with open(config_file, "w", encoding="utf-8") as f:
                yaml.dump(self.config, f, default_flow_style=False, sort_keys=False)
            logger.info(f"Wrote {config_file}")
            self.config_saved = True
        elif self.config:
            # Config already exists (shipped or from trainer): update behavior
            # settings, plus product answers when they were entered by hand
            try:
                existing = yaml.safe_load(read_user_text(config_file)) or {}
                if self.manual_product:
                    for section in ("persona", "product", "icp"):
                        if section in self.config:
                            if not isinstance(existing.get(section), dict):
                                existing[section] = {}
                            _merge_answers(existing[section], self.config[section])
                existing["usage"] = self.config.get("usage", existing.get("usage", {}))
                existing["brain"] = self.config["brain"]
                if "LINKEDIN_EMAIL" in self.env_vars:
                    existing.setdefault("channels", {}).setdefault("linkedin", {})["enabled"] = bool(
                        self.env_vars["LINKEDIN_EMAIL"]
                    )
                if "channels" in self.config:
                    existing.setdefault("channels", {})
                    if "email" in self.config["channels"]:
                        existing["channels"].setdefault("email", {})
                        existing["channels"]["email"]["max_daily_sends"] = (
                            self.config["channels"]["email"].get("max_daily_sends", 50)
                        )
                if self.precleared:
                    _save_precleared(existing, self.precleared)
                text = yaml.dump(existing, default_flow_style=False, sort_keys=False)
                with open(config_file, "w", encoding="utf-8") as f:
                    f.write(text)
                self.config_saved = True
            except Exception as e:
                _print_sellbird(_tr(f"Couldn't save your settings to {config_file.name} ({e}).",
                                    f"Impossible d’enregistrer vos paramètres dans {config_file.name} ({e})."))
                _print_sellbird("Nothing in it was changed. Fix the file and re-run setup.")

    async def _print_summary(self):
        """Print final summary and next steps."""
        _print(_tr("""
╔══════════════════════════════════════════════════════════╗
║                                                          ║
║   Setup Complete!                                        ║
║                                                          ║
╚══════════════════════════════════════════════════════════╝
""", """
╔══════════════════════════════════════════════════════════╗
║                                                          ║
║   Configuration terminée                                ║
║                                                          ║
╚══════════════════════════════════════════════════════════╝
"""))

        # Show what's configured
        provider_label = {
            "codex": "Codex CLI (ChatGPT plan)",
            "antigravity": "Gemini connection",
        }.get(self.brain_config.provider, "Claude Code CLI")
        provider_ok = (
            _check_codex_cli() if self.brain_config.provider == "codex"
            else self.antigravity_ready if self.brain_config.provider == "antigravity"
            else _check_claude_cli()
        )
        checks = {
            provider_label: provider_ok,
            "Instantly API": bool(self.env_vars.get("INSTANTLY_API_KEY")),
            "LinkedIn": bool(self.env_vars.get("LINKEDIN_EMAIL")),
            "Cloudflare Crawl": bool(self.env_vars.get("CLOUDFLARE_ACCOUNT_ID")),
            "Product trained": _product_configured(),
            "Cold-email check (Precleared)": bool(
                self.config_saved and self.precleared and self.precleared.get("enabled")),
        }

        for name, ok in checks.items():
            status = "✓" if ok else "–"
            _print(f"  {status} {_tr(name)}")

        config_name = _config_file().name
        _print(_tr(f"""
  Files created:
    - .env (your credentials)
    - {config_name} (your configuration)

  To start Sellbird:
    sellbird run          (or: python -m sellbird)

  To re-train on a different product:
    sellbird train https://newproduct.com

  To re-run this setup:
    sellbird setup

  News, new releases and the roadmap go out first on X:
    https://x.com/sellbirdagent

  Before you send a single email:
    1. Use a dedicated sending domain (not your main domain) with
       SPF, DKIM, and DMARC configured.
    2. Warm it up 2-4 weeks before real volume (Instantly has warmup).
    3. Make sure your Instantly campaigns include an unsubscribe
       option and your physical mailing address (CAN-SPAM).
    See docs/deliverability.md.
""", f"""
  Fichiers créés
    - .env (identifiants)
    - {config_name} (configuration)

  Pour démarrer Sellbird
    sellbird run          (ou python -m sellbird)

  Pour analyser un autre produit
    sellbird train https://nouveauproduit.com

  Pour relancer cet assistant
    sellbird setup

  Actualités, nouvelles versions et feuille de route
    https://x.com/sellbirdagent

  Avant d’envoyer vos premiers e-mails
    1. Utilisez un domaine dédié à l’envoi avec SPF, DKIM et DMARC configurés.
    2. Augmentez progressivement les envois sur deux à quatre semaines (Instantly propose un outil de préchauffage).
    3. Vérifiez que les campagnes Instantly comprennent une option de désinscription et votre adresse postale (CAN-SPAM).
    Consultez docs/deliverability.md.
"""))
        _offer_connect()
        if self.brain_config.provider == "antigravity" and not self.antigravity_ready:
            _print_sellbird("To finish connecting Gemini, open Set up → Sending and keys in the dashboard.")
        else:
            _print_sellbird("I'm ready. Run 'sellbird run' and I'll start closing.")
            _print_sellbird("Make the first move.\n")


def _offer_connect() -> None:
    """Last step: offer to put Sellbird into the agents on this machine."""
    from sellbird import connect

    def ask_in_french(question: str) -> str:
        prefix = "Add Sellbird to "
        target = question.removeprefix(prefix).removesuffix("? [y/N] ")
        if target == "these":
            target = "ces agents"
        prompt = f"Ajouter Sellbird à {target} ? [o/N] " if question.startswith(prefix) else question
        answer = input(prompt)
        return "yes" if answer.strip().lower() in ("o", "oui") else answer

    try:
        options = {"ask": ask_in_french} if native_language() == "fr" else {}
        connect.offer(out=lambda line: _print(f"  {_tr(line)}" if line else ""), **options)
    except Exception as e:  # never let this end the wizard badly
        _print(_tr(f"  Connecting your agent didn't work ({type(e).__name__}). Run sellbird connect to try again.",
                   f"  La connexion à votre agent a échoué ({type(e).__name__}). Lancez sellbird connect pour réessayer."))


async def run_setup():
    wizard = SetupWizard()
    await wizard.run()


def main():
    asyncio.run(run_setup())


if __name__ == "__main__":
    from sellbird.textio import utf8_stdio
    utf8_stdio()
    main()
