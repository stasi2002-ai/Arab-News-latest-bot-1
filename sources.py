# -*- coding: utf-8 -*-
"""
רשימת המקורות של הבוט. אפשר לערוך את הקובץ הזה ישירות ב-GitHub (אייקון העיפרון).

שלושה סוגי מקורות:
1. GOOGLE_NEWS_SITES  - אתרי חדשות. הבוט מושך מ-Google News את כל מה שהאתרים האלה פרסמו בשעה האחרונה.
                        להוספת אתר: מוסיפים את הדומיין שלו (בלי https://) לקבוצה בשפה המתאימה.
2. GOOGLE_NEWS_TOPICS - חיפושי נושא (בלי קשר לאתר מסוים), למשל "מועצת השלום".
3. TELEGRAM_CHANNELS  - ערוצי טלגרם ציבוריים. כותבים את שם הערוץ כפי שהוא מופיע בקישור t.me/שם_הערוץ
                        (עובד רק עם ערוצים ציבוריים, לא עם קבוצות סגורות).
4. RSS_FEEDS          - קישורי RSS ישירים, אם יש.

מייל הבדיקה (MODE=health) מראה אילו מקורות לא עובדים.
"""

# ---------- 1. אתרים דרך Google News ----------
# lang: ar = ערבית, fa = פרסית, en = אנגלית
# extra: מילות חיפוש שמצמצמות את התוצאות (משמש לעיתונים הבינלאומיים, כדי לא לקבל ספורט ובורסה)

EN_TOPIC = ('(Israel OR Gaza OR Hamas OR Hezbollah OR Lebanon OR Syria OR Iran OR Houthi OR Houthis '
            'OR Yemen OR "West Bank" OR Palestinian OR Egypt OR Jordan OR Saudi OR Qatar OR UAE OR Iraq)')

GOOGLE_NEWS_SITES = [
    # --- פלסטינים ---
    {"name": "פלסטינים", "lang": "ar",
     "sites": ["alquds.com", "shehabnews.com", "wafa.ps", "safa.ps"]},
    # --- ערוצים פאן-ערביים ---
    {"name": "פאן-ערבי 1", "lang": "ar",
     "sites": ["alhadath.net", "alarabiya.net", "aljazeera.net", "skynewsarabia.com"]},
    {"name": "פאן-ערבי 2", "lang": "ar",
     "sites": ["alaraby.com", "alaraby.co.uk", "aawsat.com", "alquds.co.uk"]},
    # --- לבנון ---
    {"name": "לבנון 1", "lang": "ar",
     "sites": ["al-akhbar.com", "almayadeen.net", "nidaalwatan.com", "almodon.com"]},
    {"name": "לבנון 2", "lang": "ar",
     "sites": ["aljadeed.tv", "lbcgroup.tv", "mtv.com.lb", "bintjbeil.org"]},
    # --- תימן ---
    {"name": "תימן", "lang": "ar",
     "sites": ["almasirah.net"]},
    # --- מרוקו והמפרץ ---
    {"name": "מרוקו ואמירויות", "lang": "ar",
     "sites": ["hespress.com", "wam.ae", "albayan.ae", "aletihad.ae", "al-ain.com", "eremnews.com"]},
    {"name": "בחריין וסעודיה", "lang": "ar",
     "sites": ["alayam.com", "alwatannews.net", "akhbar-alkhaleej.com", "okaz.com.sa", "asharq.com", "majalla.com"]},
    # --- סוריה ---
    {"name": "סוריה", "lang": "ar",
     "sites": ["syria.tv", "alikhbariah.com", "alwatan.sy", "thawra.sy", "enabbaladi.net"]},
    # --- ירדן ---
    {"name": "ירדן", "lang": "ar",
     "sites": ["almamlakatv.com", "royanews.tv", "alrai.com", "alghad.com", "addustour.com"]},
    # --- מצרים ---
    {"name": "מצרים", "lang": "ar",
     "sites": ["alqaheranews.net", "ahram.org.eg", "almasryalyoum.com", "youm7.com", "akhbarelyom.com", "masrawy.com"]},
    # --- עיראק ---
    {"name": "עיראק", "lang": "ar",
     "sites": ["alsumaria.tv", "alrabiaa.tv", "dijlah.tv"]},
    # --- איראן (פרסית) ---
    {"name": "איראן - משטר", "lang": "fa",
     "sites": ["irna.ir", "tasnimnews.com", "farsnews.ir", "mehrnews.com", "nournews.ir", "iribnews.ir"]},
    {"name": "איראן - אופוזיציה", "lang": "fa",
     "sites": ["iranintl.com", "iranwire.com"]},
    # --- איראן (אנגלית) ---
    {"name": "איראן - אנגלית", "lang": "en",
     "sites": ["en.irna.ir", "tasnimnews.com", "presstv.ir", "iranintl.com", "iranwire.com"]},
    # --- בינלאומי ---
    {"name": "בינלאומי", "lang": "en", "extra": EN_TOPIC,
     "sites": ["reuters.com", "apnews.com", "nytimes.com", "washingtonpost.com", "wsj.com"]},
]

# ---------- 2. חיפושי נושא ----------
GOOGLE_NEWS_TOPICS = [
    {"name": "מועצת השלום", "lang": "ar", "query": '"مجلس السلام" غزة'},
    {"name": "ועדת הטכנוקרטים", "lang": "ar", "query": '"لجنة التكنوقراط" OR "اللجنة الإدارية" غزة'},
    {"name": "מיליציות בעזה", "lang": "ar", "query": 'غزة (ميليشيا OR "أبو شباب" OR عشائر OR "القوات الشعبية")'},
    {"name": "מחירים בעזה", "lang": "ar", "query": 'غزة (أسعار OR الأسعار OR غلاء)'},
    {"name": "Board of Peace", "lang": "en", "query": '"Board of Peace" Gaza'},
    {"name": "פיירוז ותרבות", "lang": "ar", "query": 'فيروز OR "وفاة الفنان" OR "وفاة الفنانة"'},
]

# ---------- 3. ערוצי טלגרם ציבוריים ----------
# שם הערוץ בלבד, כמו בקישור t.me/<שם>. למשל הקישור t.me/vahidonline -> "vahidonline"
TELEGRAM_CHANNELS = [
    # --- עזה ופלסטינים ---
    {"name": "חמזה אל-מסרי", "handle": "hamza20300"},
    {"name": "נוסייראת אל-אח'באריה", "handle": "Nuseirat1"},
    {"name": "שיהאב", "handle": "ShehabTelegram"},
    {"name": "סאפא", "handle": "SafaPs"},
    # --- לבנון וחיזבאללה ---
    {"name": "אל-אעלאם אל-חרבי", "handle": "mmirleb"},
    {"name": "סאברין", "handle": "SabrenNewss"},
    {"name": "בינת ג'בייל", "handle": "bintjbeilnews"},
    {"name": "אל-מיאדין", "handle": "almayadeennews"},
    # --- פאן-ערבי ---
    {"name": "אל-ג'זירה", "handle": "AjaNews"},
    {"name": "אל-חדת'", "handle": "alhadath"},
    # --- תימן ועיראק ---
    {"name": "ימן נט", "handle": "ALYEMENNET"},
    {"name": "אל-עהד", "handle": "alahadtvofficial"},
    # --- איראן ---
    {"name": "Ali BK", "handle": "Alibk3"},
    {"name": "Vahid Online", "handle": "vahidonline"},
    {"name": "תסנים", "handle": "tasnimnews"},
    {"name": "פארס", "handle": "farsna"},
    {"name": "איראן אינטרנשיונל", "handle": "iranintltv"},
]

# ---------- 4. RSS ישיר (לא חובה) ----------
# דוגמה: {"name": "שם", "url": "https://example.com/rss"}
RSS_FEEDS = [
]
