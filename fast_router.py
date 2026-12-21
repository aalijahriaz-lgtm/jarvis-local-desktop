"""Anchored, deterministic English/Urdu/Roman Urdu routes; no LLM request."""
from __future__ import annotations
import re
from datetime import datetime

# Fixed public landing pages only, never user-supplied URLs or queries.
SITES = {
    "youtube": "https://www.youtube.com/",
    "instagram": "https://www.instagram.com/",
    "google": "https://www.google.com/",
    "github": "https://github.com/",
    "facebook": "https://www.facebook.com/",
    "gmail": "https://mail.google.com/",
    "whatsapp": "https://web.whatsapp.com/",
    "tradingview": "https://www.tradingview.com/",
}


def wake_match(text, wake_word="Jarvis"):
    """Recognize common Whisper spellings while requiring a word boundary."""
    names = [wake_word, "Jarvis", "Jarves", "Jervis", "Jarviz", "Jarviss", "Jarvice", "Jharvis", "HRVs", "HR Vis", "جارویس", "جارویز", "جاروس", "جا رویس", "جاروسہ"]
    aliases = "|".join(re.escape(n) for n in sorted(set(names), key=len, reverse=True))
    return re.match(rf"(?i)^\s*(?:(?:hey|hi|hello|ہائے|ہے)\s+)?(?:{aliases})(?=$|[\s,.:؛،!?؟-])[\s,.:؛،!?؟-]*(.*)$", text)


def website_plan(text):
    """Exact benign website intents. Other multi-step work goes to Gemini."""
    cmd = normalize(text)
    # Whisper sometimes writes brand names in Urdu script.
    for word, brand in (("یوٹیوب", "youtube"), ("یو ٹیوب", "youtube"), ("کروم", "chrome"), ("انسٹاگرام", "instagram"), ("گوگل", "google"), ("واٹس ایپ", "whatsapp"), ("گٹ ہب", "github"), ("فیس بک", "facebook"), ("جی میل", "gmail")):
        cmd = cmd.replace(word, brand)
    for word, equivalent in (("کھولو", "kholo"), ("کھول دو", "kholo"), ("اوپن کرو", "open karo"), ("چلاؤ", "chalao"), ("اور", "aur"), ("اس میں", "us mein"), ("میں", "mein"), ("پر", "par")):
        cmd = cmd.replace(word, equivalent)
    site = "(?:" + "|".join(SITES) + ")"
    browser = r"(?:google )?chrome"
    action = r"(?:open(?: kar(?:o| do))?|kholo|khol do|chalao|chala do)"
    simple = [rf"(?:open|launch) (?P<site>{site})", rf"(?P<site>{site}) {action}", rf"(?:kholo|chalao) (?P<site>{site})"]
    for pattern in simple:
        m = re.fullmatch(pattern, cmd)
        if m:
            return m.group("site"), ""
    in_chrome = [
        rf"{browser} (?:ma|me|mai|main|mein|men|may|m|par|pe|in) (?P<site>{site}) {action}",
        rf"(?P<site>{site}) {action} (?:in|on) {browser}",
        rf"(?:open|launch) (?P<site>{site}) (?:in|on) {browser}",
        rf"{browser} {action} (?:aur|or|and|then|phir)(?: phir| then)?(?: (?:us|os|is) ?(?:ma|me|mai|main|mein|men|may|m|par|pe))? (?P<site>{site}) {action}",
        rf"(?:open|launch) {browser} (?:and|then|and then) (?:open|launch|go to|navigate to) (?P<site>{site})",
    ]
    for pattern in in_chrome:
        m = re.fullmatch(pattern, cmd)
        if m:
            return m.group("site"), "chrome"
    return None



def urdu_script(text):
    return bool(re.search(r"[\u0600-\u06ff]", text))


def roman_urdu(text):
    return bool(re.search(r"\b(kya|karo|kholo|band|mujhe|mera|meri|mere|hai|hain|hua|waqt|batao|chalao|kitna|suno|kar do|karna|theek|abhi|mat|awala|awaaz)\b", text.casefold()))


def bilingual(text, english, roman, urdu):
    return urdu if urdu_script(text) else roman if roman_urdu(text) else english


def normalize(text):
    return re.sub(r"\s+", " ", text.strip().casefold().rstrip(".!?۔"))


def route(text, tools):
    """Return None for general requests; handle only exact, allowlisted intents."""
    wake_word = getattr(getattr(tools, "cfg", None), "wake_word", "Jarvis")
    matched = wake_match(text, wake_word if isinstance(wake_word, str) else "Jarvis")
    if matched:
        text = matched.group(1).strip()
    cmd = normalize(text)
    plan = website_plan(text)
    if plan:
        site, browser = plan
        tools.open_known_site(site, browser)
        target = " in Chrome" if browser else ""
        return bilingual(text, f"Opening {site.title()}{target}.", f"{site.title()} {'Chrome mein ' if browser else ''}khol raha hoon.", f"{site.title()} {'کروم میں ' if browser else ''}کھول رہا ہوں۔")
    if cmd in {"time", "what time is it", "current time", "time kya hua hai", "waqt kya hai", "time batao", "کتنا وقت ہوا ہے", "وقت کیا ہوا ہے"}:
        now = datetime.now().strftime("%I:%M %p").lstrip("0")
        return bilingual(text, f"It is {now}.", f"Abhi {now} hain.", f"ابھی {now} ہیں۔")
    if cmd in {"date", "what is today's date", "aaj ki date", "aaj date kya hai", "آج کیا تاریخ ہے"}:
        now = datetime.now().strftime("%d %B %Y")
        return bilingual(text, f"Today is {now}.", f"Aaj {now} hai.", f"آج {now} ہے۔")
    media = {
        "volume up":"volume_up", "volume down":"volume_down", "mute":"mute", "unmute":"unmute",
        "volume barhao":"volume_up", "volume barha do":"volume_up", "awaaz barhao":"volume_up",
        "volume kam karo":"volume_down", "awaaz kam karo":"volume_down",
        "mute karo":"mute", "awaaz band karo":"mute_on", "unmute karo":"unmute",
        "آواز بڑھاؤ":"volume_up", "آواز کم کرو":"volume_down", "آواز بند کرو":"mute_on",
        "play pause":"play_pause", "next song":"next_track", "previous song":"previous_track"
    }
    if cmd in media:
        tools.media(media[cmd])
        return bilingual(text, "Done.", "Ho gaya.", "ہو گیا۔")
    m = re.fullmatch(r"(?:set volume to|volume) (\d{1,3})(?: percent|%)?", cmd)
    if m and 0 <= int(m.group(1)) <= 100:
        tools.media("set_volume", int(m.group(1)))
        return f"Volume set to {m.group(1)} percent."
    if cmd in {"screenshot", "take screenshot", "take a screenshot", "screenshot lo", "screenshot le lo", "اسکرین شاٹ لو"}:
        result = tools.screenshot()
        return bilingual(text, f"Screenshot saved: {result['screenshot_saved']}", f"Screenshot save ho gaya: {result['screenshot_saved']}", f"اسکرین شاٹ محفوظ ہو گیا: {result['screenshot_saved']}")
    if cmd in {"lock screen", "lock computer", "screen lock karo", "pc lock karo", "اسکرین لاک کرو"}:
        tools.system_control("lock")
        return bilingual(text, "Screen locked.", "Screen lock ho gayi.", "اسکرین لاک ہو گئی۔")
    # Only common benign built-in app names. Unrecognized names and multi-step
    # commands go through Gemini instead of a broad executable regex.
    m = re.fullmatch(r"(?:open (chrome|notepad|calculator|file explorer|vs code)|(chrome|notepad|calculator|file explorer|vs code) (?:kholo|open karo|khol do))", cmd)
    urdu_app = {"کروم کھولو":"chrome", "کروم اوپن کرو":"chrome", "نوٹ پیڈ کھولو":"notepad", "کیلکولیٹر کھولو":"calculator"}.get(cmd)
    if urdu_app:
        tools.app_control("launch", urdu_app)
        return f"{urdu_app} کھول رہا ہوں۔"
    if m:
        name = next(x for x in m.groups() if x)
        tools.app_control("launch", name)
        return bilingual(text, f"Opening {name}.", f"{name} khol raha hoon.", f"{name} کھول رہا ہوں۔")
    return None
