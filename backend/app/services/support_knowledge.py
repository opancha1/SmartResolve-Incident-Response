from collections import Counter
from difflib import get_close_matches
import json
import math
from pathlib import Path
import re

from app.services.locations import BUILDINGS
from app.services.support_providers import generated_plan, supplemental_sources

DATA = json.loads((Path(__file__).resolve().parents[1] / "data" / "support_knowledge.json").read_text())
ARTICLES = {article["id"]: {**article, "source_links": [DATA["sources"][key] for key in article["sources"]]}
            for article in DATA["articles"]}
STOP = set("a an my the and or i im is in it of on to for can cant cannot does doesnt dont not working work issue problem please help trying get do during shows show with keep keeps says no only how when using".split())
SYNONYMS = {
    "wi fi": "wifi", "wireless connection": "wifi", "web cam": "webcam", "webcam": "camera",
    "external cam": "external camera", "mic": "microphone", "usbc": "usb c",
    "dock": "docking station", "microsoft teams": "teams", "log into": "login",
    "log in": "login", "sign in": "login", "black video during meetings": "black video camera", "video is black during meetings": "black video camera",
}
APPS = {"zoom": "Zoom", "teams": "Microsoft Teams", "canvas": "Canvas",
        "lockdown": "LockDown Browser", "respondus": "LockDown Browser", "chrome": "Chrome", "duo": "Duo"}
DEVICES = (
    (r"\bexternal camera\b", "External webcam"),
    (r"\b(?:document camera|doc cam)\b", "Document camera"),
    (r"\b(?:webcam|camera)\b", "Camera"),
    (r"\b(?:microphone|lavalier)\b", "Microphone"),
    (r"\bprojector\b", "Projector"),
    (r"\b(?:docking station|dock)\b", "Docking station"),
    (r"\b(?:printer|print queue)\b", "Printer or print queue"),
    (r"\b(?:display|monitor)\b", "Display"),
)
LOCATIONS = {alias.casefold(): name for name, aliases in BUILDINGS.items() for alias in (name, *aliases)}
LOCATION_PATTERN = re.compile(r"\b(" + "|".join(re.escape(alias) for alias in sorted(LOCATIONS, key=len, reverse=True)) +
                              r")\b(?:[ ,#-]+(?:room\s+)?(\d{1,4}[a-z]?)\b)?", re.I)
ISSUE_CUE = re.compile(r"\b(?:not|cannot|can.t|doesn.t|isn.t|won.t|fail\w*|broken|missing|stuck|offline|black|blank|lockout|error|slow|disconnect\w*|flicker\w*|suspicious|phishing|silent|echo\w*)\b", re.I)
ATTEMPT = re.compile(r"\b(?:i tried|already tried|i (?:unplugged|replugged|restarted|checked|selected|reconnected|tested)|"
                     r"restarted|reconnected|still fails after|still not working after)\b", re.I)


def normalize(text):
    text = " ".join(re.findall(r"[a-z0-9]+", text.casefold().replace("'", "").replace("’", "")))
    for original, replacement in SYNONYMS.items():
        text = re.sub(r"\b" + original + r"\b", replacement, text)
    return text


def terms(text):
    return {word for word in text.split() if word not in STOP and not word.isdigit()}


PHRASES = {key: [normalize(item) for item in [*row["keywords"], row["title"]]] for key, row in ARTICLES.items()}
INDEX = {key: set().union(*(terms(item) for item in phrases)) for key, phrases in PHRASES.items()}
VOCAB = sorted(set().union(*INDEX.values()))
FREQUENCY = Counter(token for tokens in INDEX.values() for token in tokens)


def retrieve(text):
    normalized = normalize(text)
    words = normalized.split()
    for index, word in enumerate(words):
        if len(word) >= 4 and word not in FREQUENCY and word not in STOP:
            similar = get_close_matches(word, VOCAB, n=1, cutoff=.82)
            if similar:
                words[index] = similar[0]
    tokens = terms(" ".join(words))
    # Keep literal phrase fidelity separate from the typo-tolerant token score.
    normalized = " ".join(words)
    scores = []
    for key, phrases in PHRASES.items():
        exact = max((len(phrase.split()) for phrase in phrases if f" {phrase} " in f" {normalized} "), default=0)
        overlap = INDEX[key] & tokens
        if not exact and len(overlap) < 2:
            continue
        score = 3 * exact + sum(math.log1p(len(ARTICLES) / FREQUENCY[word]) for word in overlap)
        if any(app in tokens and app in terms(normalize(ARTICLES[key]["title"])) for app in APPS):
            score += 8
        if "classroom" in tokens and ARTICLES[key]["category"] == "Classroom Technology":
            score += 6
        if score >= 5:
            scores.append((score, key))
    return [ARTICLES[key] for _, key in sorted(scores, reverse=True)]


def facts_for(text, previous):
    facts = dict(previous)
    match = LOCATION_PATTERN.search(text)
    if match:
        building = LOCATIONS[match[1].casefold()]
        if building != facts.get("building"):
            facts.pop("room", None)
        facts["building"] = building
        if match[2]:
            facts["room"] = match[2].upper()
    room = re.search(r"\broom\s+(\d{1,4}[a-z]?)\b", text, re.I)
    if room:
        facts["room"] = room[1].upper()
    count = re.search(r"\b(\d{1,4})\s+(?:users|students|people|participants|devices)\b", text, re.I)
    if count and int(count[1]) > 0:
        facts["affected_users"] = int(count[1])
    platform = re.search(r"\b(windows|macos|macbook|mac|chromeos|android|iphone|ios)\b", text, re.I)
    if platform:
        token = platform[1].casefold()
        facts["platform"] = {"mac":"macOS","macbook":"macOS","macos":"macOS","iphone":"iOS",
                             "ios":"iOS","chromeos":"ChromeOS"}.get(token, token.title())
    for keyword, app in APPS.items():
        if re.search(r"\b" + keyword + r"\b", normalize(text)):
            facts["application"] = app
    for pattern, device in DEVICES:
        if re.search(pattern, normalize(text)):
            facts["device"] = device
            break
    if re.search(r"\b(urgent|emergency|exam in progress|class in progress|critical)\b", text, re.I):
        facts["urgent"] = True
    return facts


def draft_for(context):
    facts = context["facts"]
    article = ARTICLES.get(context.get("article"))
    location = facts.get("building", "")
    if facts.get("room"):
        room = f"Room {facts['room']}"
        location = f"{location}, {room}" if location else room
    impact = facts.get("affected_users", 1)
    summary = context.get("problem", "").strip()
    attempts = context.get("attempts", [])
    details = [f"Reported issue: {summary}", f"Location: {location or 'Not yet provided'}."]
    if facts.get("device"):
        details.append(f"Equipment: {facts['device']}.")
    if facts.get("application"):
        details.append(f"Application: {facts['application']}.")
    if facts.get("platform"):
        details.append(f"Platform reported: {facts['platform']}.")
    details.extend(["Troubleshooting reported by the requester: " + " | ".join(attempts)] if attempts else [])
    return {"title": article["title"] if article else summary[:120] or "IT support request",
            "description": "\n".join(details)[:5000], "location": location,
            "severity": "High" if facts.get("urgent") or impact >= 10 else "Medium",
            "affected_users": impact, "category": article["category"] if article else None}


def respond(message, previous):
    context = dict(previous)
    facts = facts_for(message, context.get("facts", {}))
    context["facts"] = facts
    attempted = bool(ATTEMPT.search(message))
    outcome_report = bool(previous.get("attempts") and re.match(
        r"^(it |that |this )?(still|now|did not|didnt|didn't|nothing)", message.casefold()))
    if attempted or outcome_report:
        context["attempts"] = [*context.get("attempts", []), message[:500]][-5:]

    parts = re.split(r"\s+and\s+(?:also\s+)?|[;\n]+", message, flags=re.I)
    matches = [result[0] for part in parts if ISSUE_CUE.search(part) and (result := retrieve(part))] if len(parts) > 1 else []
    if len({item["id"] for item in matches}) > 1:
        context.update(problem=message, article=None, attempts=[])
        facts.pop("category", None)
        titles = " and ".join(dict.fromkeys(item["title"] for item in matches[:3]))
        return context, {"reply": f"I found separate issues: {titles}. Which should we tackle first?",
                         "mode": "knowledge-based", "steps": [], "sources": []}
    ranked = retrieve(message)
    candidate = ranked[0] if ranked else None
    prior = ARTICLES.get(context.get("article"))
    app = facts.get("application")
    if prior and app and app != previous.get("facts", {}).get("application") and not attempted:
        combined = retrieve(f"{previous.get('problem', '')} {app}")
        if combined and combined[0]["id"] != prior["id"]:
            candidate = combined[0]
            prior = None
            context["problem"] = previous.get("problem", message)
    follow_up = prior and (attempted or outcome_report or not candidate or re.match(
        r"^(yes|no|still|it |i am using|i use|room\b|where|how do i check)", message.casefold()))
    article = prior if follow_up else candidate
    if not follow_up:
        if prior and candidate and prior["id"] != candidate["id"]:
            context["attempts"] = []
        if prior or not context.get("article"):
            context["problem"] = message
        context["article"] = article["id"] if article else None
    if not article:
        reply = ("I can prepare a ticket from what you’ve shared. Add the equipment or app name if you know it."
                 if context.get("asked_device") else
                 "Which device or application is affected, and what error or indicator do you see?")
        context["asked_device"] = True
        return context, {"reply": reply, "mode": "knowledge-based", "steps": [], "sources": []}

    facts["category"] = article["category"]
    facts["issue_topic"] = article["title"]
    facts["symptom"] = article["symptoms"][0]
    advice = None if follow_up else generated_plan(article, facts.get("platform"))
    sources = article["source_links"]
    extra = supplemental_sources(article) if not follow_up else []
    if follow_up:
        answered = ("I’ve added that result to the conversation." if attempted or outcome_report
                    else "I’ve kept the details you provided.")
        asked = set(context.get("asked", []))
        if not facts.get("building") and "building" not in asked:
            asked.add("building")
            follow = "Which building and room are affected, if this is an on-campus issue?"
        elif facts.get("building") and not facts.get("room") and "room" not in asked:
            asked.add("room")
            follow = "What room is affected, if there is a room number?"
        else:
            follow = "If the issue continues, I can fill the ticket form for you to review."
        context["asked"] = sorted(asked)
        requested_help = re.search(r"\b(how|where|steps|permissions|settings)\b", message, re.I)
        steps = article["steps"] if requested_help else []
        if requested_help and facts.get("platform"):
            platform_steps = [step for step in steps if facts["platform"].casefold() in step.casefold()]
            steps = platform_steps or steps
        return context, {"reply": f"{answered} {follow}", "mode": "knowledge-based", "steps": steps,
                         "sources": sources, "escalation": article["escalation_criteria"]}

    question = article["follow_up_questions"][0]
    if (facts.get("platform") and "operating system" in question.lower()) or (facts.get("application") and question.startswith("Which app")):
        question = None
    return context, {"reply": article["title"], "article_id": article["id"], "steps": advice or article["steps"],
                     "sources": sources, "supplemental_sources": extra,
                     "question": question, "escalation": article["escalation_criteria"],
                     "mode": "ai-web" if advice and extra else "ai" if advice else "knowledge-based"}
