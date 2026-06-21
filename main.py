import hashlib
import json
import os
import re
import smtplib
from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed

import dateparser
import feedparser
import pytz
import requests
import yaml
from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HEADERS = {"User-Agent": "OvertimeEventRadar/3.0 (+local marketing command center)"}
DATA_DIR = Path("data")
POSTER_DIR = Path("output/posters")
SENT_LOG_PATH = DATA_DIR / "sent_events.json"
DASHBOARD_PATH = Path("output/dashboard.html")

@dataclass
class EventItem:
    title: str
    source: str
    url: str
    event_dt: Optional[datetime]
    local_time: Optional[str]
    tags: List[str]
    event_id: str = ""
    score: int = 0
    why: str = ""
    recommendation: str = ""
    conflict_note: str = ""
    facebook_post: str = ""
    flyer_prompt: str = ""
    poster_path: str = ""
    poster_cid: str = ""
    revenue_lift: str = ""
    staffing_forecast: str = ""
    purchasing_forecast: str = ""
    weather_play: str = ""
    competitor_alert: str = ""
    sponsorship_angle: str = ""
    influencer_angle: str = ""
    sms_alert: str = ""
    tv_screen_copy: str = ""
    story_post: str = ""


def load_yaml(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:260]


def event_key(title: str, source: str, event_dt: Optional[datetime], url: str) -> str:
    date_part = event_dt.strftime("%Y-%m-%d-%H") if event_dt else "undated"
    raw = f"{source}|{date_part}|{title.lower().strip()}|{url.split('?')[0]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:18]


def load_sent_log() -> Dict[str, Any]:
    DATA_DIR.mkdir(exist_ok=True)
    if not SENT_LOG_PATH.exists():
        return {"sent": {}}
    try:
        return json.loads(SENT_LOG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"sent": {}}


def save_sent_log(log: Dict[str, Any]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    SENT_LOG_PATH.write_text(json.dumps(log, indent=2, sort_keys=True), encoding="utf-8")


def purge_old_sent(log: Dict[str, Any], now: datetime, keep_days: int = 90) -> Dict[str, Any]:
    cutoff = now - timedelta(days=keep_days)
    cleaned = {}
    for k, v in log.get("sent", {}).items():
        sent_at = dateparser.parse(v.get("sent_at", "")) if isinstance(v, dict) else None
        if sent_at and sent_at.replace(tzinfo=now.tzinfo) >= cutoff:
            cleaned[k] = v
    return {"sent": cleaned}


def has_date_hint(text: str) -> bool:
    t = text.lower()
    if re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|monday|tuesday|wednesday|thursday|friday|saturday|sunday|tonight|tomorrow)\b", t):
        return True
    if re.search(r"\b\d{1,2}[/-]\d{1,2}\b", t):
        return True
    if re.search(r"\b\d{1,2}:\d{2}\s*(am|pm)?\b", t):
        return True
    return False


def parse_dates_from_text(text: str, tz_name: str) -> Optional[datetime]:
    if not has_date_hint(text):
        return None
    from dateparser.search import search_dates
    settings = {"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": True, "TIMEZONE": tz_name, "TO_TIMEZONE": tz_name}
    try:
        found = search_dates(text[:220], settings=settings)
        return found[0][1] if found else None
    except Exception:
        return None


def fetch_webpage(source: Dict[str, Any], tz_name: str) -> List[EventItem]:
    events: List[EventItem] = []
    try:
        r = requests.get(source["url"], headers=HEADERS, timeout=10)
        r.raise_for_status()
    except Exception as exc:
        return [EventItem(title=f"Could not fetch source: {exc}", source=source["name"], url=source["url"], event_dt=None, local_time=None, tags=source.get("tags", []) + ["fetch_error"])]

    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    keywords = ["event", "calendar", "race", "ufc", "fight", "boxing", "coffee", "festival", "tournament", "game", "schedule", "community", "june", "july", "august", "september", "october", "november", "december", "friday", "saturday", "sunday", "live", "music", "special", "fundraiser", "school", "rodeo", "breakfast"]
    candidates: List[Tuple[str, str]] = []
    for elem in soup.find_all(["h1", "h2", "h3", "h4", "a", "li", "p", "span"]):
        text = clean_text(elem.get_text(" "))
        if len(text) < 8:
            continue
        if any(k in text.lower() for k in keywords):
            link = elem.get("href") if elem.name == "a" else None
            url = requests.compat.urljoin(source["url"], link) if link else source["url"]
            candidates.append((text, url))

    seen = set()
    for text, url in candidates[:45]:
        key = text.lower()[:140]
        if key in seen:
            continue
        seen.add(key)
        dt = parse_dates_from_text(text, tz_name)
        local_time = dt.strftime("%a %b %-d, %-I:%M %p %Z") if dt else None
        e = EventItem(title=text, source=source["name"], url=url, event_dt=dt, local_time=local_time, tags=source.get("tags", []))
        e.event_id = event_key(e.title, e.source, e.event_dt, e.url)
        events.append(e)
    return events


def fetch_rss(source: Dict[str, Any], tz_name: str) -> List[EventItem]:
    feed = feedparser.parse(source["url"])
    events = []
    for entry in feed.entries[:30]:
        title = clean_text(entry.get("title", "Untitled"))
        text = title + " " + clean_text(entry.get("summary", ""))
        dt = parse_dates_from_text(text, tz_name)
        local_time = dt.strftime("%a %b %-d, %-I:%M %p %Z") if dt else None
        e = EventItem(title=title, source=source["name"], url=entry.get("link", source["url"]), event_dt=dt, local_time=local_time, tags=source.get("tags", []))
        e.event_id = event_key(e.title, e.source, e.event_dt, e.url)
        events.append(e)
    return events



def fetch_source_safe(src: Dict[str, Any], tz_name: str) -> List[EventItem]:
    if src["type"] in ["webpage", "facebook_public"]:
        return fetch_webpage(src, tz_name)
    if src["type"] == "rss":
        return fetch_rss(src, tz_name)
    return []


def fetch_sources_concurrent(source_list: List[Dict[str, Any]], tz_name: str, per_source_timeout: int = 16) -> List[EventItem]:
    events: List[EventItem] = []
    executor = ThreadPoolExecutor(max_workers=min(8, max(1, len(source_list))))
    futures = {executor.submit(fetch_source_safe, src, tz_name): src for src in source_list}
    try:
        for fut in as_completed(futures, timeout=per_source_timeout * 2):
            src = futures[fut]
            try:
                events.extend(fut.result(timeout=1))
            except Exception as exc:
                events.append(EventItem(title=f"Could not fetch source: {exc}", source=src["name"], url=src["url"], event_dt=None, local_time=None, tags=src.get("tags", []) + ["fetch_error"]))
    except Exception:
        for fut, src in futures.items():
            if not fut.done():
                events.append(EventItem(title="Source timed out and was skipped today", source=src["name"], url=src["url"], event_dt=None, local_time=None, tags=src.get("tags", []) + ["fetch_timeout"]))
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return events

def weather_snapshot(settings: Dict[str, Any]) -> Dict[str, Any]:
    lat, lon = settings["business"]["latitude"], settings["business"]["longitude"]
    out = {"summary": "Weather unavailable; check manually before final post.", "bad_weather": False, "hot": False, "cold": False, "wind": False}
    try:
        points = requests.get(f"https://api.weather.gov/points/{lat},{lon}", headers=HEADERS, timeout=8).json()
        forecast_url = points["properties"]["forecast"]
        periods = requests.get(forecast_url, headers=HEADERS, timeout=8).json()["properties"]["periods"][:8]
        bits = []
        for p in periods[:4]:
            bits.append(f"{p['name']}: {p['shortForecast']}, {p['temperature']}°{p['temperatureUnit']}")
            temp = int(p.get("temperature", 0))
            text = (p.get("shortForecast", "") + " " + p.get("detailedForecast", "")).lower()
            if temp >= 95: out["hot"] = True
            if temp <= 25: out["cold"] = True
            if any(x in text for x in ["snow", "storm", "thunder", "rain", "wind"]): out["bad_weather"] = True
            if "wind" in text: out["wind"] = True
        out["summary"] = "; ".join(bits)
    except Exception:
        pass
    return out


def revenue_lift(score: int) -> str:
    if score >= 90: return "Very High: possible +$5,000+ if promoted well and staffed correctly"
    if score >= 78: return "High: possible +$2,000-$5,000 revenue lift"
    if score >= 60: return "Medium: possible +$800-$2,000 revenue lift"
    if score >= 40: return "Low/Medium: possible +$300-$800 revenue lift"
    return "Low: use as a light social/community post"


def staffing_forecast(e: EventItem) -> str:
    t = (e.title + " " + " ".join(e.tags)).lower()
    if e.score >= 90 or "raceway" in t or "ufc" in t:
        return "Recommended: 3 servers, 2 bartenders, 3 cooks, 1 manager/runner. Prep extra wings, fries, burger patties, and beer buckets."
    if e.score >= 75:
        return "Recommended: 2-3 servers, 1-2 bartenders, 2 cooks, 1 manager check-in during peak."
    if e.score >= 55:
        return "Recommended: 2 servers, 1 bartender, 2 cooks. Keep one on-call backup if event overlaps dinner."
    return "Normal staffing should work; use this mostly as a marketing tie-in."


def purchasing_forecast(e: EventItem) -> str:
    t = (e.title + " " + " ".join(e.tags)).lower()
    if "raceway" in t or e.score >= 90:
        return "Buy/prep estimate: wings 100-140 lb, fries 60-80 lb, burger patties +30%, prime rib/feature item 40-60 servings, beer inventory +25%, disposable menus/napkins stocked."
    if "ufc" in t or "fight" in t or "boxing" in t:
        return "Buy/prep estimate: wings 80-120 lb, fries 50-70 lb, beer buckets/kegs +20%, late-night appetizers +25%, extra ranch/wing sauce."
    if "school" in t or "family" in t:
        return "Buy/prep estimate: kids/family meals +20%, burgers/chicken tenders/fries +20%, non-alcoholic drinks stocked, desserts if available."
    return "Buy/prep estimate: normal inventory plus +10-15% for promoted appetizers and beer if posted on Facebook."


def weather_play(weather: Dict[str, Any]) -> str:
    if weather.get("hot"):
        return "Weather play: Beat-the-heat post, cold beer buckets, iced drinks, light appetizers, and shaded/cool indoor big-screen messaging."
    if weather.get("cold") or weather.get("bad_weather"):
        return "Weather play: Comfort-food push, delivery/takeout messaging, hot specials, and 'stay warm inside with the game' angle."
    if weather.get("wind"):
        return "Weather play: Windy-day indoor hangout angle: big screens, hot food, and cold drinks without sitting outside."
    return "Weather play: normal event promo; no major weather angle detected."


def competitor_scan(sources: Dict[str, Any], tz_name: str) -> List[str]:
    if os.environ.get("ENABLE_COMPETITOR_SCAN", "0") != "1":
        return ["Competitor monitoring is installed but paused by default. Set ENABLE_COMPETITOR_SCAN=1 after adding exact public competitor URLs in config/sources.yml."]
    alerts = []
    items = fetch_sources_concurrent(sources.get("competitor_sources", [])[:6], tz_name, per_source_timeout=8)
    by_source: Dict[str, List[str]] = {}
    for item in items:
        by_source.setdefault(item.source, []).append(item.title)
    for source, titles in by_source.items():
        text = " ".join(titles[:8]).lower()
        if any(k in text for k in ["live music", "ufc", "fight", "special", "karaoke", "event"]):
            alerts.append(f"{source}: possible competitor promo signal. Check link before final pricing/posting.")
    return alerts[:5]


def influencer_opportunities(e: EventItem) -> str:
    t = (e.title + " " + " ".join(e.tags)).lower()
    if "raceway" in t or "race" in t:
        return "Partner idea: ask Raceway page/photographers/teams to share an Overtime afterparty post; offer winner/crew food special."
    if "school" in t or "bmhs" in t:
        return "Partner idea: create a family-friendly dinner post supporting BMHS/Lander County students; avoid alcohol-forward messaging for school posts."
    if "chamber" in t or "community" in t:
        return "Partner idea: tag Chamber/community pages and position Overtime as the local meetup spot after the event."
    return "Partner idea: tag local pages connected to this event and ask staff/customers to share the post."


def sponsorship_angle(e: EventItem) -> str:
    t = (e.title + " " + " ".join(e.tags)).lower()
    if any(x in t for x in ["fundraiser", "school", "community", "chamber", "fire", "county"]):
        return "Community angle: make this a 'Overtime proudly supports local Battle Mountain events' post. Consider donating a small gift card or meal voucher if appropriate."
    return "Community angle: light local-pride mention; no direct sponsorship needed unless organizer is open to cross-promotion."


def conflict_note(e: EventItem, all_events: List[EventItem]) -> str:
    if not e.event_dt:
        return "Date/time not confidently detected; verify manually."
    conflicts = [x for x in all_events if x.event_id != e.event_id and x.event_dt and abs((x.event_dt - e.event_dt).total_seconds()) <= 7200]
    if not conflicts:
        return "No obvious same-time conflict found by this scanner."
    names = "; ".join([c.title[:80] for c in conflicts[:3]])
    return f"Possible conflict/stacking opportunity around the same time: {names}. Consider combining into a pregame/afterparty or split-screen plan."


def score_event(e: EventItem, settings: Dict[str, Any], all_events: List[EventItem], weather: Dict[str, Any], competitor_alerts: List[str]) -> EventItem:
    weights = settings["revenue_weights"]
    score, why = 0, []
    text = (e.title + " " + " ".join(e.tags)).lower()
    if "local" in e.tags or "battle mountain" in text or "lander" in text:
        score += weights["local_event"]; why.append("local relevance")
    if "race" in text or "raceway" in text:
        score += weights["raceway"]; why.append("raceway crowd potential")
    if "school" in text or "bmhs" in text or "family" in text:
        score += weights["school_or_family"]; why.append("family/school traffic")
    if "ufc" in text or "fight" in text or "boxing" in text:
        score += weights["ufc_or_boxing"]; why.append("fight-night bar draw")
    if any(x in text for x in ["nfl", "mlb", "nba", "nhl", "final", "playoff", "championship"]):
        score += weights.get("major_sports", 24); why.append("major sports draw")
    if weather.get("hot") or weather.get("cold") or weather.get("bad_weather"):
        score += weights["bad_weather"]; why.append("weather can push indoor traffic")

    if e.event_dt:
        if e.event_dt.weekday() in [4, 5, 6]:
            score += weights["weekend"]; why.append("weekend timing")
        if 17 <= e.event_dt.hour <= 22:
            score += weights["prime_time"]; why.append("prime-time")
        if "Possible conflict" in conflict_note(e, all_events):
            score += weights["competing_event_penalty"]
    else:
        score -= 8

    e.score = max(0, min(100, score))
    e.why = ", ".join(why) if why else "weak signal; review manually"
    e.conflict_note = conflict_note(e, all_events)
    e.revenue_lift = revenue_lift(e.score)
    e.staffing_forecast = staffing_forecast(e)
    e.purchasing_forecast = purchasing_forecast(e)
    e.weather_play = weather_play(weather)
    e.competitor_alert = " | ".join(competitor_alerts) if competitor_alerts else "No competitor promo signal detected by configured public sources today."
    e.sponsorship_angle = sponsorship_angle(e)
    e.influencer_angle = influencer_opportunities(e)
    e.recommendation = recommendation_for(e)
    e.facebook_post = facebook_post_for(e, settings)
    e.story_post = story_post_for(e, settings)
    e.tv_screen_copy = tv_screen_copy_for(e, settings)
    e.flyer_prompt = flyer_prompt_for(e, settings)
    e.sms_alert = f"Overtime alert: {e.title[:70]} score {e.score}/100. {e.revenue_lift}. {e.staffing_forecast[:90]}"
    return e


def recommendation_for(e: EventItem) -> str:
    t = (e.title + " " + " ".join(e.tags)).lower()
    if "ufc" in t or "fight" in t or "boxing" in t:
        return "Stream on biggest screens, post table-reservation angle, run wings + beer bucket + late-night slots promo. Verify commercial licensing first."
    if "race" in t:
        return "Post a race-weekend pregame/afterparty special. Target racers, crews, and families with burgers, wings, cold beer, and late-night hangout messaging."
    if "school" in t or "family" in t:
        return "Run an early family dinner special before/after the event, then transition to adults-only sports/slots energy later."
    if "coffee" in t or "community" in t or "chamber" in t:
        return "Use a local-pride soft post: lunch special, business-owner meetup, or 'stop by after the community event.'"
    return "Create a general local-event tie-in post and test a food/drink special."


def facebook_post_for(e: EventItem, settings: Dict[str, Any]) -> str:
    name, city = settings["business"]["name"], settings["business"]["city"]
    time = e.local_time or "date/time TBA"
    return (f"🔥 {city}, this one should be on your radar! 🔥\n\n{e.title}\n📅 {time}\n\nMake {name} your before-and-after spot — big screens, cold drinks, hot food, wings, burgers, and local energy.\n\nBring the crew, grab a table, and let’s make it a night at Overtime.")


def story_post_for(e: EventItem, settings: Dict[str, Any]) -> str:
    return f"TONIGHT / COMING UP: {e.title}\nBig screens. Hot food. Cold drinks.\nOvertime Sports Bar & Grill — Battle Mountain"


def tv_screen_copy_for(e: EventItem, settings: Dict[str, Any]) -> str:
    return f"WATCH / PREGAME / AFTERPARTY HERE\n{e.title}\n{e.local_time or 'TIME TBA'}\nAsk about today’s special"


def flyer_prompt_for(e: EventItem, settings: Dict[str, Any]) -> str:
    return (f"Create a premium Facebook square poster for {settings['business']['name']} in Battle Mountain, Nevada. Event theme: {e.title}. Date/time: {e.local_time or 'TBA'}. Use a high-end sports bar style: dark background, dramatic lights, bold readable text, big screen TVs, wings, burgers, cold drinks, energetic local crowd. Include headline, date/time, 'Watch / Pregame / Afterparty at Overtime', and 'Battle Mountain, NV'. Size 1080x1080.")


def slow_day_ideas(settings: Dict[str, Any], weather: Dict[str, Any]) -> List[Dict[str, str]]:
    ideas = [
        {"title": "Locals Night", "post": "Battle Mountain locals — tonight is for you. Come by Overtime for food, drinks, big screens, and a relaxed weekday hangout."},
        {"title": "Wings + Beer Bucket Special", "post": "No big event tonight? Make your own. Wings, cold beer, big screens, and good company at Overtime."},
        {"title": "Trivia / Game Night Test", "post": "Thinking about a Battle Mountain trivia night at Overtime — bring a team, grab dinner, and compete for bragging rights."},
        {"title": "Slots + Late Night Appetizers", "post": "Keep the night going at Overtime with late-night appetizers, cold drinks, and slots."},
    ]
    if weather.get("hot"):
        ideas.insert(0, {"title": "Beat the Heat", "post": "Too hot outside? Cool off at Overtime with cold drinks, big screens, and easy dinner."})
    return ideas[:4]


def monthly_planner(now: datetime) -> List[str]:
    return [
        "Weekly: Monday slow-day special, Tuesday tacos/trivia, Wednesday wings, Thursday locals night, Friday/Saturday event push.",
        "Monthly: build one raceway/community afterparty, one fight-night promotion, one family dinner/community support post, and one staff-picked menu item post.",
        "Seasonal: track NFL, UFC PPV, NBA/NHL playoffs, MLB postseason, BMHS sports, Raceway weekends, Chamber events, rodeo/community fundraisers.",
        f"Next 30 days from {now.strftime('%b %-d')}: reuse this dashboard weekly and schedule posts 7-14 days before high-score events."
    ]


def review_recovery(settings: Dict[str, Any]) -> Dict[str, str]:
    link = settings.get("marketing", {}).get("review_links", {}).get("google_business_profile", "")
    return {
        "summary": "Google review API is not enabled in this free starter. The dashboard includes a review-check link and response templates. For automation, connect Google Business Profile API later.",
        "link": link,
        "five_star_template": "Thank you for supporting Overtime! We’re glad you had a great time — hope to see you again soon.",
        "low_star_template": "Thank you for the feedback. We’re sorry your visit wasn’t perfect. Please message us so we can learn more and make it right."
    }


def send_sms_if_enabled(events: List[EventItem], settings: Dict[str, Any]) -> None:
    if not settings.get("operations", {}).get("enable_sms_alerts", False):
        return
    # Optional Twilio support. Add secrets: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM, SMS_TO.
    try:
        from twilio.rest import Client
        sid, token, from_num, to_num = os.environ.get("TWILIO_ACCOUNT_SID"), os.environ.get("TWILIO_AUTH_TOKEN"), os.environ.get("TWILIO_FROM"), os.environ.get("SMS_TO")
        if not all([sid, token, from_num, to_num]):
            return
        client = Client(sid, token)
        min_score = settings.get("operations", {}).get("sms_min_score", 85)
        for e in events:
            if e.score >= min_score:
                client.messages.create(body=e.sms_alert[:1500], from_=from_num, to=to_num)
    except Exception as exc:
        print(f"SMS skipped/failed: {exc}")


def load_font(size: int, bold: bool = False):
    candidates = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"]
    for c in candidates:
        if Path(c).exists(): return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> List[str]:
    words, lines, cur = text.split(), [], ""
    for word in words:
        test = (cur + " " + word).strip()
        if draw.textbbox((0, 0), test, font=font)[2] <= max_width:
            cur = test
        else:
            if cur: lines.append(cur)
            cur = word
    if cur: lines.append(cur)
    return lines


def generate_poster(e: EventItem, settings: Dict[str, Any], index: int) -> EventItem:
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    W = H = 1080
    img = Image.new("RGB", (W, H), (12, 14, 18))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        shade = int(12 + (y / H) * 32)
        draw.line([(0, y), (W, y)], fill=(shade, shade + 2, shade + 8))
    for x in range(-200, W, 160):
        draw.line([(x, 0), (x + 500, H)], fill=(42, 42, 48), width=3)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow); g.ellipse((90, 80, 990, 980), fill=(130, 32, 20, 80))
    img = Image.alpha_composite(img.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(80))).convert("RGB")
    draw = ImageDraw.Draw(img)
    title_font, sub_font, body_font, small_font = load_font(70, True), load_font(43, True), load_font(34, False), load_font(28, False)
    draw.rounded_rectangle((55, 55, 1025, 1025), radius=42, outline=(230, 185, 80), width=5)
    draw.text((85, 85), settings["business"]["name"].upper(), font=small_font, fill=(255, 230, 150))
    draw.text((85, 132), "BATTLE MOUNTAIN, NV", font=small_font, fill=(230, 230, 230))
    y = 245
    for line in wrap(draw, re.sub(r"\s+", " ", e.title).strip(), title_font, 900)[:5]:
        draw.text((85, y), line.upper(), font=title_font, fill=(255, 255, 255)); y += 82
    y += 20
    draw.rounded_rectangle((85, y, 995, y + 96), radius=24, fill=(215, 45, 35))
    draw.text((120, y + 24), f"{e.local_time or 'DATE / TIME TBA'}", font=sub_font, fill=(255, 255, 255))
    y += 145
    draw.text((85, y), "WATCH • PREGAME • AFTERPARTY", font=sub_font, fill=(255, 230, 150)); y += 70
    for line in wrap(draw, "Big screens • cold drinks • wings • burgers • local crowd energy", body_font, 900)[:2]:
        draw.text((85, y), line, font=body_font, fill=(235, 235, 235)); y += 45
    draw.rounded_rectangle((85, 895, 995, 970), radius=22, fill=(255, 255, 255))
    draw.text((120, 914), "MAKE IT A NIGHT AT OVERTIME", font=sub_font, fill=(20, 20, 24))
    safe_name = re.sub(r"[^a-zA-Z0-9]+", "_", e.title.lower()).strip("_")[:45] or f"event_{index}"
    path = POSTER_DIR / f"{index:02d}_{safe_name}_{e.event_id}.png"
    img.save(path, quality=95)
    e.poster_path, e.poster_cid = str(path), f"poster_{e.event_id}"
    return e


def render_templates(settings, now, top_events, weather, slow_ideas, monthly, review, no_events_message):
    env = Environment(loader=FileSystemLoader("templates"))
    template = env.get_template("email.html")
    context = dict(
        business_name=settings["business"]["name"], run_date=now.strftime("%a %b %-d, %Y"), lookahead_days=settings["scan"]["lookahead_days"],
        top_events=[asdict(e) for e in top_events], weather=weather["summary"], weather_flags=weather, no_events_message=no_events_message,
        slow_ideas=slow_ideas, monthly_planner=monthly, review=review
    )
    html = template.render(**context)
    Path("output").mkdir(exist_ok=True)
    DASHBOARD_PATH.write_text(html, encoding="utf-8")
    return html


def send_email(html: str, subject: str, poster_paths: List[Tuple[str, str]]) -> bool:
    to_addr, from_addr, password = os.environ.get("EMAIL_TO"), os.environ.get("EMAIL_FROM"), os.environ.get("EMAIL_APP_PASSWORD")
    smtp_host, smtp_port = os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "587"))
    if not (to_addr and from_addr and password):
        Path("output/report.html").write_text(html, encoding="utf-8")
        print("EMAIL_TO, EMAIL_FROM, or EMAIL_APP_PASSWORD missing. Saved output/report.html and dashboard.html instead.")
        return True
    msg = MIMEMultipart("related"); msg["Subject"] = subject; msg["From"] = from_addr; msg["To"] = to_addr
    alt = MIMEMultipart("alternative"); alt.attach(MIMEText(html, "html")); msg.attach(alt)
    for path, cid in poster_paths:
        try:
            with open(path, "rb") as f: img = MIMEImage(f.read(), _subtype="png")
            img.add_header("Content-ID", f"<{cid}>"); img.add_header("Content-Disposition", "inline", filename=Path(path).name); msg.attach(img)
        except Exception as exc:
            print(f"Could not attach poster {path}: {exc}")
    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls(); server.login(from_addr, password); server.sendmail(from_addr, [to_addr], msg.as_string())
    return True


def main():
    settings, sources = load_yaml("config/settings.yml"), load_yaml("config/sources.yml")
    tz_name = settings["business"]["timezone"]; tz = pytz.timezone(tz_name); now = datetime.now(tz)
    end = now + timedelta(days=settings["scan"]["lookahead_days"])
    sent_log = purge_old_sent(load_sent_log(), now); sent_ids = set(sent_log.get("sent", {}).keys())
    weather = weather_snapshot(settings)
    competitor_alerts = competitor_scan(sources, tz_name)

    all_sources = sources.get("local_sources", []) + sources.get("major_sports_sources", [])
    events: List[EventItem] = fetch_sources_concurrent(all_sources, tz_name, per_source_timeout=16)

    filtered = []
    for e in events:
        if not e.event_id: e.event_id = event_key(e.title, e.source, e.event_dt, e.url)
        if e.event_id in sent_ids: continue
        if e.event_dt and now - timedelta(days=1) <= e.event_dt <= end:
            filtered.append(e)
        elif not e.event_dt and settings["scan"].get("include_undated_leads", False) and any(tag in e.tags for tag in ["local", "facebook", "chamber", "raceway"]):
            filtered.append(e)

    scored = [score_event(e, settings, filtered, weather, competitor_alerts) for e in filtered]
    scored.sort(key=lambda x: x.score, reverse=True)
    top_events = [e for e in scored if e.score >= settings["scan"]["min_score_to_email"]][:settings["scan"]["max_events_per_email"]]
    for i, e in enumerate(top_events, 1): generate_poster(e, settings, i)

    no_events_message = "No upcoming events in the next two weeks" if not top_events else ""
    html = render_templates(settings, now, top_events, weather, slow_day_ideas(settings, weather), monthly_planner(now), review_recovery(settings), no_events_message)
    subject = f"{settings['email']['subject_prefix']} — {now.strftime('%a %b %-d')}" if top_events else f"{settings['email']['subject_prefix']} — No upcoming events"
    poster_paths = [(e.poster_path, e.poster_cid) for e in top_events if e.poster_path]
    if send_email(html, subject, poster_paths):
        send_sms_if_enabled(top_events, settings)
        for e in top_events:
            sent_log["sent"][e.event_id] = {"title": e.title, "source": e.source, "url": e.url, "event_time": e.local_time, "sent_at": now.isoformat(), "score": e.score}
        save_sent_log(sent_log)

if __name__ == "__main__":
    main()
