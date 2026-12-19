#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
בוט ידיעות לענייני ערבים.
כל הרצה: מושך ידיעות טריות מכל המקורות -> מסנן ידיעות שכבר נשלחו -> שולח למודל AI
לסינון ותרגום לעברית -> שולח מייל אם יש משהו חשוב. בשעות קבועות שולח גם סיכום.

MODE (משתנה סביבה):
  normal  - הרצה רגילה (ברירת מחדל)
  health  - בדיקת מקורות: שולח מייל עם רשימת המקורות שעובדים ושלא עובדים
  summary - שולח עכשיו סיכום של השעות האחרונות
"""
import concurrent.futures as cf
import datetime as dt
import hashlib
import html
import json
import os
import re
import smtplib
import ssl
import sys
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

import feedparser
import requests
from bs4 import BeautifulSoup

import sources

TZ = ZoneInfo("Asia/Jerusalem")
UTC = dt.timezone.utc
ROOT = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.path.join(ROOT, "state")
SEEN_PATH = os.path.join(STATE_DIR, "seen.json")
LOG_PATH = os.path.join(STATE_DIR, "log.json")
META_PATH = os.path.join(STATE_DIR, "meta.json")

MAX_AGE_HOURS = float(os.getenv("MAX_AGE_HOURS", "3"))
SEEN_KEEP_HOURS = 8  # מספיק: ידיעות בנות יותר מ-MAX_AGE_HOURS ממילא לא נכנסות
LOG_KEEP_HOURS = 30
CHUNK = 120
SUMMARY_HOURS = [int(h) for h in os.getenv("SUMMARY_HOURS", "8,14,20").split(",") if h.strip()]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

CATEGORIES = [
    "תקיפות ואירועים חריגים",
    "דיפלומטיה ישראל-ערב",
    "הצהרות וראיונות של בכירים",
    "דיווחים בלעדיים ומקורות",
    "היום שאחרי בעזה",
    "שטח וכלכלה בעזה",
    "איראן",
    "רשת, תרבות וסלבס",
    "אחר",
]


# ---------------------------------------------------------------- utils
def now():
    return dt.datetime.now(UTC)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def make_id(*parts):
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def norm_title(t):
    t = re.sub(r"[\u064B-\u0652\u0640]", "", t)  # ערבית: ניקוד ותטוויל
    return re.sub(r"\W+", "", t).lower()[:80]


def local(ts_iso):
    return dt.datetime.fromisoformat(ts_iso).astimezone(TZ)


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- fetchers
EDITIONS = {"ar": ("ar", "EG", "EG:ar"), "fa": ("fa", "IR", "IR:fa"), "en": ("en-US", "US", "US:en")}


def gnews_url(query, lang):
    hl, gl, ceid = EDITIONS[lang]
    return (f"https://news.google.com/rss/search?q={quote_plus(query)}"
            f"&hl={hl}&gl={gl}&ceid={ceid}")


def http_get(url):
    r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "ar,en;q=0.8"}, timeout=25)
    r.raise_for_status()
    return r


def parse_rss(content, label, is_gnews=False):
    feed = feedparser.parse(content)
    out = []
    for e in feed.entries:
        p = e.get("published_parsed") or e.get("updated_parsed")
        ts = dt.datetime(*p[:6], tzinfo=UTC) if p else now()
        title = (e.get("title") or "").strip()
        src = label
        if is_gnews:
            gsrc = (e.get("source") or {}).get("title")
            if gsrc:
                src = gsrc
                if title.endswith(" - " + gsrc):
                    title = title[: -len(gsrc) - 3]
            text = ""
        else:
            text = BeautifulSoup(e.get("summary", ""), "html.parser").get_text(" ", strip=True)[:500]
        if not title:
            continue
        out.append({"source": src, "title": title, "text": text,
                    "link": e.get("link", ""), "ts": ts.isoformat()})
    return out


def parse_telegram(page_html, label, handle):
    soup = BeautifulSoup(page_html, "html.parser")
    msgs = soup.select(".tgme_widget_message")
    if not msgs:
        raise ValueError("אין הודעות ציבוריות (שם ערוץ שגוי או ערוץ פרטי)")
    out = []
    for m in msgs:
        post = m.get("data-post") or ""
        body = m.select_one(".tgme_widget_message_text")
        text = body.get_text("\n", strip=True) if body else ""
        if not text:
            continue
        t = m.select_one("time[datetime]")
        ts = dt.datetime.fromisoformat(t["datetime"]) if t else now()
        first_line = text.split("\n", 1)[0][:200]
        out.append({"source": f"{label} (טלגרם)", "title": first_line, "text": text[:700],
                    "link": f"https://t.me/{post}" if post else f"https://t.me/s/{handle}",
                    "ts": ts.astimezone(UTC).isoformat()})
    return out


def build_jobs():
    jobs = []
    for g in sources.GOOGLE_NEWS_SITES:
        q = "(" + " OR ".join("site:" + s for s in g["sites"]) + ")"
        if g.get("extra"):
            q += " " + g["extra"]
        q += " when:1h"
        jobs.append(("gnews", g["name"], gnews_url(q, g["lang"])))
    for t in sources.GOOGLE_NEWS_TOPICS:
        jobs.append(("gnews", t["name"], gnews_url(t["query"] + " when:1h", t["lang"])))
    for c in sources.TELEGRAM_CHANNELS:
        jobs.append(("tg", c["name"], c["handle"]))
    for f in sources.RSS_FEEDS:
        jobs.append(("rss", f["name"], f["url"]))
    return jobs


def run_job(job):
    kind, name, target = job
    if kind == "tg":
        r = http_get(f"https://t.me/s/{target}")
        return parse_telegram(r.text, name, target)
    r = http_get(target)
    return parse_rss(r.content, name, is_gnews=(kind == "gnews"))


def fetch_all():
    items, status = [], {}
    jobs = build_jobs()
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(run_job, j): j for j in jobs}
        for fut in cf.as_completed(futs):
            kind, name, _ = futs[fut]
            try:
                got = fut.result()
                items.extend(got)
                status[f"{name} [{kind}]"] = f"OK ({len(got)})"
            except Exception as e:  # noqa
                status[f"{name} [{kind}]"] = f"נכשל: {str(e)[:120]}"
    cutoff = now() - dt.timedelta(hours=MAX_AGE_HOURS)
    fresh = [i for i in items if dt.datetime.fromisoformat(i["ts"]) >= cutoff]
    for i in fresh:
        i["id"] = make_id(i["link"] or i["title"])
        i["tkey"] = make_id(norm_title(i["title"]))
    return fresh, status


# ---------------------------------------------------------------- LLM
def extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    a, b = text.find("{"), text.rfind("}")
    return json.loads(text[a:b + 1])


def gemini_models(key):
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                     params={"key": key, "pageSize": 200}, timeout=30)
    r.raise_for_status()
    names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]

    def rank(n):
        v = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        ver = float(v.group(1)) if v else 0
        lite = "flash-lite" in n
        flash = "flash" in n
        bad = any(x in n for x in ("preview", "exp", "image", "tts", "audio", "live", "thinking"))
        return (not bad, lite, flash, ver)

    cands = sorted([n for n in names if n.startswith("gemini") and "flash" in n], key=rank, reverse=True)
    return cands


def call_gemini(system, user, meta):
    key = os.environ["GEMINI_API_KEY"]
    preferred = os.getenv("GEMINI_MODEL") or meta.get("gemini_model")
    tried = []
    models = [preferred] if preferred else []
    for attempt in range(4):
        if not models:
            models = [m for m in gemini_models(key) if m not in tried][:3]
            if not models:
                raise RuntimeError("לא נמצא מודל Gemini זמין")
        model = models[0]
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json={"systemInstruction": {"parts": [{"text": system}]},
                  "contents": [{"role": "user", "parts": [{"text": user}]}],
                  "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}},
            timeout=180)
        if r.status_code in (429, 500, 503):
            log(f"Gemini {model}: {r.status_code}, ממתין...")
            time.sleep(25)
            continue
        if r.status_code in (400, 403, 404) and "model" in r.text.lower():
            log(f"Gemini {model} לא זמין, מחפש מודל אחר")
            tried.append(model)
            models.pop(0)
            meta.pop("gemini_model", None)
            continue
        r.raise_for_status()
        meta["gemini_model"] = model
        parts = r.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    raise RuntimeError("Gemini לא הגיב אחרי כמה ניסיונות")


def call_claude(system, user):
    for attempt in range(3):
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                     "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": os.getenv("CLAUDE_MODEL", "claude-haiku-5-5"), "max_tokens": 8000,
                  "system": system, "messages": [{"role": "user", "content": user}]},
            timeout=180)
        if r.status_code in (429, 529, 500, 503):
            time.sleep(20)
            continue
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])
    raise RuntimeError("Claude לא הגיב")


def llm(system, user, meta):
    if os.getenv("GEMINI_API_KEY"):
        return call_gemini(system, user, meta)
    if os.getenv("ANTHROPIC_API_KEY"):
        return call_claude(system, user)
    raise RuntimeError("אין מפתח AI")


TRIAGE_FORMAT = """
## פורמט התשובה
החזר JSON בלבד, בדיוק במבנה הזה:
{"items": [{"refs": [מספרי הידיעות מהרשימה], "urgency": "flash|important|regular",
 "category": "אחת מהקטגוריות", "headline": "כותרת בעברית", "summary": "תקציר בעברית"}]}
הקטגוריות האפשריות: """ + " / ".join(CATEGORIES) + """
אם אין שום ידיעה ששווה לשלוח, החזר {"items": []}. עדיף מעט ידיעות חשובות מאשר הרבה רעש.
"""


def triage(items, meta):
    with open(os.path.join(ROOT, "prompt.md"), encoding="utf-8") as f:
        system = f.read() + TRIAGE_FORMAT
    picked = []
    for start in range(0, len(items), CHUNK):
        chunk = items[start:start + CHUNK]
        lines = []
        for n, it in enumerate(chunk):
            body = it["text"] if it["text"] and it["text"] != it["title"] else ""
            lines.append(f"[{n}] ({it['source']}, {local(it['ts']):%H:%M}) {it['title']}"
                         + (f"\n    {body}" if body else ""))
        user = "ידיעות חדשות מהדקות האחרונות:\n\n" + "\n".join(lines)
        res = extract_json(llm(system, user, meta))
        for p in res.get("items", []):
            refs = [chunk[r] for r in p.get("refs", []) if isinstance(r, int) and 0 <= r < len(chunk)]
            if not refs:
                continue
            p["sources"] = [{"source": r["source"], "link": r["link"]} for r in refs]
            p["ts"] = min(r["ts"] for r in refs)
            picked.append(p)
        if start + CHUNK < len(items):
            time.sleep(13)  # מגבלת קצב במסלול החינמי
    return picked


AR_KEYWORDS = ["إسرائيل", "الاحتلال", "غارة", "اغتيال", "حزب الله", "حماس", "قاسم", "الحوثي", "غزة",
               "إيران", "الحرس الثوري", "مجلس السلام", "عاجل", "اسرائیل", "سپاه", "Israel", "Hezbollah"]


def triage_keywords(items):
    out = []
    for it in items:
        hay = it["title"] + " " + it["text"]
        if any(k in hay for k in AR_KEYWORDS):
            out.append({"urgency": "regular", "category": "אחר", "headline": it["title"],
                        "summary": it["text"][:300] if it["text"] != it["title"] else "",
                        "sources": [{"source": it["source"], "link": it["link"]}], "ts": it["ts"]})
    return out


# ---------------------------------------------------------------- email
CSS = """body{font-family:Arial,Helvetica,sans-serif;direction:rtl;text-align:right;color:#111;
max-width:720px;margin:auto} h2{font-size:17px;border-bottom:2px solid #c00;padding-bottom:4px;margin-top:22px}
.it{margin:10px 0 14px} .h{font-weight:bold;font-size:15px} .s{font-size:14px;margin:3px 0;color:#333}
.m{font-size:12px;color:#777} .m a{color:#1a5fb4} .flash{background:#fff0f0;border-right:4px solid #c00;
padding:6px 10px} .imp .h:before{content:'● ';color:#e67e00} small{color:#888}"""


def render_items(picked):
    order = {c: i for i, c in enumerate(CATEGORIES)}
    picked = sorted(picked, key=lambda p: ({"flash": 0, "important": 1}.get(p.get("urgency"), 2),
                                           order.get(p.get("category"), 99)))
    flashes = [p for p in picked if p.get("urgency") == "flash"]
    rest = [p for p in picked if p.get("urgency") != "flash"]
    out = []

    def one(p, cls=""):
        src = " · ".join(f'<a href="{html.escape(s["link"])}">{html.escape(s["source"])}</a>'
                         for s in p["sources"][:5])
        return (f'<div class="it {cls}"><div class="h">{html.escape(p.get("headline", ""))}</div>'
                f'<div class="s">{html.escape(p.get("summary", ""))}</div>'
                f'<div class="m">{local(p["ts"]):%H:%M} · {src}</div></div>')

    if flashes:
        out.append("<h2>🔴 מבזקים</h2>")
        out += [one(p, "flash") for p in flashes]
    cats = {}
    for p in rest:
        cats.setdefault(p.get("category") or "אחר", []).append(p)
    for c in sorted(cats, key=lambda c: order.get(c, 99)):
        out.append(f"<h2>{html.escape(c)}</h2>")
        out += [one(p, "imp" if p.get("urgency") == "important" else "") for p in cats[c]]
    return "\n".join(out)


def send_mail(subject, body_html):
    user, pw = os.getenv("GMAIL_USER"), os.getenv("GMAIL_APP_PASSWORD")
    to = os.getenv("EMAIL_TO") or user
    page = f'<html><head><meta charset="utf-8"><style>{CSS}</style></head><body dir="rtl">{body_html}</body></html>'
    if not (user and pw):
        path = os.path.join(ROOT, "last_email.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        log(f"[אין פרטי מייל] נשמר ל-{path}: {subject}")
        return
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    msg.attach(MIMEText(page, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as s:
        s.login(user, pw.replace(" ", ""))
        s.sendmail(user, [a.strip() for a in to.split(",")], msg.as_string())
    log("נשלח מייל:", subject)


def status_html(status):
    bad = {k: v for k, v in status.items() if not v.startswith("OK")}
    ok = {k: v for k, v in status.items() if v.startswith("OK")}
    rows = "".join(f"<li><b>{html.escape(k)}</b>: {html.escape(v)}</li>" for k, v in sorted(bad.items()))
    rows_ok = "".join(f"<li>{html.escape(k)}: {html.escape(v)}</li>" for k, v in sorted(ok.items()))
    return (f"<h2>מקורות שלא עובדים ({len(bad)})</h2><ul>{rows or '<li>הכול עובד</li>'}</ul>"
            f"<h2>מקורות שעובדים ({len(ok)})</h2><ul class='m'>{rows_ok}</ul>")


# ---------------------------------------------------------------- summary
SUMMARY_PROMPT = """אתה עורך דסק בחדשות 13. לפניך כל הידיעות החשובות שנאספו בשעות האחרונות (כבר בעברית).
כתוב סיכום תמציתי לכתבת לענייני ערבים:
- לכל זירה (עזה, לבנון, סוריה, תימן, איראן, הגדה, מדינות ערב וכו') שהיה בה משהו: תקיפות, הרוגים ונפגעים (רק מספרים שמופיעים בידיעות, עם שם המקור), והתפתחויות עיקריות.
- בסוף: 3-5 הדברים הכי חשובים שקרו.
החזר JSON בלבד: {"sections": [{"title": "כותרת הזירה", "bullets": ["...", "..."]}], "top": ["...", "..."]}
אל תמציא מידע שלא מופיע בידיעות."""


def send_summary(meta, status):
    logd = load_json(LOG_PATH, [])
    since = meta.get("last_summary")
    since_dt = dt.datetime.fromisoformat(since) if since else now() - dt.timedelta(hours=8)
    since_dt = max(since_dt, now() - dt.timedelta(hours=14))
    rows = [r for r in logd if dt.datetime.fromisoformat(r.get("logged", r["ts"])) >= since_dt]
    meta["last_summary"] = now().isoformat()
    if not rows:
        log("אין ידיעות לסיכום")
        return
    text = "\n".join(f"- ({local(r['ts']):%H:%M}, {r['category']}) {r['headline']}: {r['summary']} "
                     f"[{', '.join(r['srcs'])}]" for r in rows)
    res = extract_json(llm(SUMMARY_PROMPT, text, meta))
    body = [f"<p><small>סיכום {local(since_dt.isoformat()):%H:%M}–{now().astimezone(TZ):%H:%M} · "
            f"{len(rows)} ידיעות</small></p>"]
    if res.get("top"):
        body.append("<h2>הכי חשוב</h2><ul>" + "".join(f"<li>{html.escape(t)}</li>" for t in res["top"]) + "</ul>")
    for s in res.get("sections", []):
        body.append(f"<h2>{html.escape(s.get('title', ''))}</h2><ul>"
                    + "".join(f"<li>{html.escape(b)}</li>" for b in s.get("bullets", [])) + "</ul>")
    bad = [k for k, v in status.items() if not v.startswith("OK")]
    if bad:
        body.append(f"<p class='m'>מקורות שלא עבדו בהרצה הזו: {html.escape(', '.join(sorted(bad)))}</p>")
    send_mail(f"📋 סיכום ערבים {now().astimezone(TZ):%H:%M}", "\n".join(body))


def summary_due(meta):
    t = now().astimezone(TZ)
    if t.hour not in SUMMARY_HOURS:
        return False
    last = meta.get("last_summary")
    return not last or now() - dt.datetime.fromisoformat(last) > dt.timedelta(minutes=70)


# ---------------------------------------------------------------- main
def main():
    mode = (os.getenv("MODE") or "normal").strip().lower()
    seen = load_json(SEEN_PATH, None)
    first_run = seen is None
    seen = seen or {}
    meta = load_json(META_PATH, {})

    items, status = fetch_all()
    log(f"נמשכו {len(items)} ידיעות טריות מ-{len(status)} מקורות")
    for k, v in sorted(status.items()):
        log(f"  {k}: {v}")

    # ידיעות חדשות בלבד (לפי קישור ולפי כותרת)
    seen_keys = set(seen)
    new, batch_keys = [], set()
    for it in sorted(items, key=lambda i: i["ts"]):
        if it["id"] in seen_keys or it["tkey"] in seen_keys or it["tkey"] in batch_keys:
            continue
        batch_keys.add(it["tkey"])
        new.append(it)
    stamp = now().isoformat()
    for it in items:
        seen[it["id"]] = stamp
        seen[it["tkey"]] = stamp
    log(f"חדשות: {len(new)}")

    if mode == "health" or first_run:
        intro = ("<p>הבוט הופעל בהצלחה. מעכשיו יגיעו מיילים רק כשיש ידיעות חשובות.</p>" if first_run
                 else "<p>בדיקת מקורות.</p>")
        ai = "Gemini" if os.getenv("GEMINI_API_KEY") else ("Claude" if os.getenv("ANTHROPIC_API_KEY")
                                                          else "אין מפתח AI - סינון לפי מילות מפתח בלבד")
        send_mail("✅ בוט הערבים: בדיקת מקורות",
                  intro + f"<p class='m'>מנוע סינון: {ai} · {len(items)} ידיעות טריות נמשכו</p>" + status_html(status))
        new = [] if first_run else new

    if new and mode != "summary":
        if os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY"):
            try:
                picked = triage(new, meta)
            except Exception as e:  # noqa
                log("שגיאת AI:", e)
                for it in new:  # לא לסמן כנקרא, כדי לנסות שוב בהרצה הבאה
                    seen.pop(it["id"], None)
                    seen.pop(it["tkey"], None)
                picked = None
        else:
            picked = triage_keywords(new)
        if picked:
            flashes = [p for p in picked if p.get("urgency") == "flash"]
            t = now().astimezone(TZ)
            subject = (f"🔴 {flashes[0]['headline']}" + (f" (+{len(picked) - 1})" if len(picked) > 1 else "")
                       if flashes else f"עדכון ערבים {t:%H:%M} · {len(picked)} ידיעות")
            send_mail(subject, render_items(picked))
            logd = load_json(LOG_PATH, [])
            for p in picked:
                logd.append({"ts": p["ts"], "logged": now().isoformat(), "category": p.get("category", ""), "headline": p.get("headline", ""),
                             "summary": p.get("summary", ""), "srcs": [s["source"] for s in p["sources"]]})
            cutoff = now() - dt.timedelta(hours=LOG_KEEP_HOURS)
            save_json(LOG_PATH, [r for r in logd if dt.datetime.fromisoformat(r.get("logged", r["ts"])) >= cutoff])
        elif picked is not None:
            log("אין ידיעות ששוות שליחה")

    if mode == "summary" or (summary_due(meta) and not first_run):
        if os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY"):
            try:
                send_summary(meta, status)
            except Exception as e:  # noqa
                log("שגיאה בסיכום:", e)

    cutoff = (now() - dt.timedelta(hours=SEEN_KEEP_HOURS)).isoformat()
    save_json(SEEN_PATH, {k: v for k, v in seen.items() if v >= cutoff})
    save_json(META_PATH, meta)


if __name__ == "__main__":
    sys.exit(main())
