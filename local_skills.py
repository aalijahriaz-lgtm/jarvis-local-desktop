"""Deterministic Windows skills before any model; never run a partial compound."""
from __future__ import annotations
import re
from pathlib import Path
from urllib.parse import quote_plus
import webbrowser
from fast_router import route, website_plan, wake_match, normalize, SITES, bilingual
from safety import safe_text

APPS = {
    "chrome":"chrome", "google chrome":"chrome","notepad":"notepad","calculator":"calculator",
    "vs code":"vs code","vscode":"vs code","visual studio code":"vs code","file explorer":"file explorer",
    "explorer":"file explorer","edge":"edge","microsoft edge":"edge","terminal":"terminal",
    "powershell":"powershell","paint":"mspaint","task manager":"taskmgr","whatsapp":"WhatsApp",
}
FOLDERS = {"downloads":"Downloads","documents":"Documents","desktop":"Desktop","pictures":"Pictures",
           "music":"Music","videos":"Videos"}
ACTION = r"(?:open|launch|start|kholo|khol do|open karo|chalao|chala do)"
EN_CLOSE = r"(?:close|band karo|band kar do)"

def clean_text(text):
    m = wake_match(text)
    if m:
        text = m.group(1)
    return text.strip()

def normalized(text):
    s=normalize(clean_text(text))
    for a,b in (
        ("یو ٹیوب","youtube"),("یوٹیوب","youtube"),("کروم","chrome"),
        ("انسٹاگرام","instagram"),("گوگل","google"),("واٹس ایپ","whatsapp"),
        ("ڈاؤن لوڈز","downloads"),("فولڈر","folder"),("نوٹ پیڈ","notepad"),
        ("وی ایس کوڈ","vs code"),("کھولو","kholo"),("کھول دو","kholo"),
        ("اوپن کرو","open karo"),("چلاؤ","chalao"),("بند کرو","band karo"),
        ("اور","aur"),("پھر","phir"),("اس میں","us mein"),("میں","mein"),("سرچ کرو","search karo"),
    ):
        s=s.replace(a,b)
    return s

def plan(text):
    """A pure parser for exact user requests. Return None without side effects."""
    raw=clean_text(text)
    cmd=normalized(raw)
    site=website_plan(cmd)
    if site:
        return [("site", site)]
    key = "|".join(re.escape(x) for x in sorted(APPS,key=len,reverse=True))
    m=re.fullmatch(rf"{ACTION} (?P<n>{key})|(?P<m>{key}) {ACTION}",cmd)
    if m:
        return [("app",("launch",APPS[m.group("n") or m.group("m")]))]
    m=re.fullmatch(rf"{EN_CLOSE} (?P<n>{key})|(?P<m>{key}) {EN_CLOSE}",cmd)
    if m:
        return [("app",("close",APPS[m.group("n") or m.group("m")]))]
    folder="|".join(FOLDERS)
    m=re.fullmatch(rf"{ACTION} (?:my |mera |meri )?(?P<n>{folder})(?: folder)?|(?:mera |meri |my )?(?P<m>{folder})(?: folder)? {ACTION}",cmd)
    if m:
        return [("folder",(FOLDERS[m.group("n") or m.group("m")],))]
    m=re.fullmatch(r"(?:search (?:for )?(.+?) on (youtube|google)|(?:youtube|google) (?:ma|mein|me|par|pe|in) (.+?) (?:search karo|search kar do|search)|(?:youtube|google) search (.+))",cmd)
    if m:
        n = m.group(2) or ("youtube" if cmd.startswith("youtube") else "google")
        q = m.group(1) or m.group(3) or m.group(4)
        # Preserve query content, including Urdu; don't swallow subsequent instructions.
        if re.search(r"\b(?:and then|aur phir|then|phir|aur|or)\b", q) or not q.strip():
            return None
        return [("search",(n,q))]
    # Preserve file/folder spelling and note text as originally requested.
    m=re.fullmatch(r"(?:create|make) (?:a )?folder(?: named| called)? (.+)",raw,re.I)
    if not m:
        m=re.fullmatch(r"(.+?) (?:naam ka |name ka )?folder (?:banao|bana do)",raw,re.I)
    if m:
        name=m.group(1).strip().strip('"')
        if re.fullmatch(r"[^/\\:*?<>|]{1,100}",name) and name not in {".",".."} and not re.search(r"(?i)\b(?:and then|aur phir|then|phir|aur|or)\b",name):
            return [("mkdir",(name,))]
    m=re.fullmatch(r"(?:save (?:a )?note|add (?:a )?note|note)\s*:\s*(.+)",raw,re.I)
    if m:
        return [("note",(m.group(1),))]
    m=re.fullmatch(r"(?:add task|task)\s*:\s*(.+)",raw,re.I)
    if m:
        return [("task",(m.group(1),))]
    m=re.fullmatch(r"remind me in (\d{1,6}) minutes? (?:to )?(.+)",raw,re.I)
    if m and 0<int(m.group(1))<=525600:
        return [("reminder",(m.group(2),int(m.group(1))))]
    if cmd in {"list notes","show notes","my notes","list tasks","show tasks","my tasks","list reminders","show reminders"}:
        return [("organizer_list",(cmd.split()[-1],))]
    if cmd in {"battery","battery status","battery kitni hai","system status","cpu usage","ram usage","system stats","battery batao"}:
        return [("stats",())]
    # Exact repeatable compounds only; if any clause is unknown, do not run any.
    parts=re.split(r"\s+(?:and then|aur phir|or phir|and|aur|or|phir|then)\s+",cmd)
    if 2<=len(parts)<=4:
        result=[]
        for part in parts:
            # Pronoun pointing to Chrome from previous clause.
            if result and result[-1]==("app",("launch","chrome")):
                part=re.sub(r"^(?:us|os|is)\s*(?:mein|main|ma|me|m)\s+", "chrome mein ",part)
            p=plan(part)
            if not p:
                return None
            result.extend(p)
        return result
    return None

def execute(text, tools, progress=lambda _:None):
    p=plan(text)
    if p is None:
        return route(clean_text(text),tools)
    results=[]
    for name,args in p:
        tools.safety.check()
        if name=="site":
            site,browser=args
            progress(f"Opening {site}"+(" in Chrome" if browser else ""))
            value=tools.open_known_site(site,browser)
        elif name=="app":
            action,app=args
            progress(f"{action.title()} {app}")
            value=tools.app_control(action,app)
        elif name=="folder":
            progress(f"Opening {args[0]}")
            value=tools.open_path(str(Path.home()/args[0]))
        elif name=="search":
            service,query=args
            safe_text(query,500)
            progress(f"Searching {service}")
            tools.safety.check()
            url=("https://www.youtube.com/results?search_query=" if service=="youtube" else "https://www.google.com/search?q=")+quote_plus(query)
            if not webbrowser.open(url,new=2):
                raise RuntimeError("Could not open the browser.")
            value={"opened":url}
        elif name=="mkdir":
            progress("Creating folder "+args[0])
            value=tools.file_action("mkdir",args[0])
        elif name in {"note","task","reminder"}:
            kind={"note":"notes","task":"tasks","reminder":"reminders"}[name]
            value=tools.memory.add_item(kind,args[0],args[1] if name=="reminder" else 0)
            progress(kind.title()+": saved")
        elif name=="organizer_list":
            value=tools.memory.list_items(args[0])
        elif name=="stats":
            progress("Checking system statistics")
            value=tools.system_stats()
        else:
            raise ValueError("Unknown local skill.")
        results.append(value)
        tools.safety.check()
    if len(results)==1 and p[0][0] in {"stats","mkdir","organizer_list","note","task","reminder"}:
        import json
        return json.dumps(results[0],ensure_ascii=False)
    if len(p)==1 and p[0][0]=="site":
        site,browser=p[0][1]
        target=" in Chrome" if browser else ""
        label={"youtube":"YouTube","github":"GitHub","whatsapp":"WhatsApp","gmail":"Gmail","tradingview":"TradingView"}.get(site,site.title())
        return bilingual(text,f"Opening {label}{target}.",f"{label} {'Chrome mein ' if browser else ''}khol raha hoon.",f"{label} کھول رہا ہوں۔")
    return bilingual(text, "Requested action completed.", "Kaam ho gaya.", "کام ہو گیا۔")
