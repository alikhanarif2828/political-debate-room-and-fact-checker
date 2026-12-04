import asyncio
from datetime import datetime
import hashlib
import io
import json
import os
import re
import sqlite3

import edge_tts
import requests
import speech_recognition as sr
import streamlit as st


# =========================================================
# PAGE CONFIG & BACKEND API CONFIGURATION
# =========================================================

APP_TITLE = "Political Facts Pakistan Ã‚Â· Party Chairmen & Leaders Desk"

st.set_page_config(
    page_title=APP_TITLE,
    page_icon="Ã¢Å¡â€“Ã¯Â¸Â",
    layout="centered",
    initial_sidebar_state="expanded",
)


def get_secret(key_name: str, fallback: str = "") -> str:
    try:
        if key_name in st.secrets:
            return str(st.secrets[key_name]).strip()
    except Exception:
        pass
    return os.environ.get(key_name, fallback).strip()


# Set GROQ_API_KEY or GEMINI_API_KEY in Streamlit Cloud -> Settings -> Secrets
GROQ_API_KEY = get_secret("GROQ_API_KEY")
GEMINI_API_KEY = get_secret("")

ACTIVE_PROVIDER = "groq" if GROQ_API_KEY else "gemini"

GROQ_MODEL_NAME = "llama-3.3-70b-versatile"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-flash-latest",
]

REQUEST_TIMEOUT = 120


# =========================================================
# SQLITE DATABASE (USER LOGIN & SAVED HISTORY)
# =========================================================

DB_PATH = "political_facts.db"


def get_db_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            session_type TEXT NOT NULL,
            topic TEXT NOT NULL,
            leaders TEXT,
            response TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def register_user(username: str, password: str):
    clean_user = username.strip().lower()
    if len(clean_user) < 3 or len(password) < 4:
        return False, "Username must be 3+ characters and password 4+ characters."
    try:
        conn = get_db_conn()
        conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (clean_user, hash_password(password), datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
        conn.close()
        return True, "Account created! Switch to Login to sign in."
    except sqlite3.IntegrityError:
        return False, "Username already exists."


def verify_user(username: str, password: str) -> bool:
    clean_user = username.strip().lower()
    conn = get_db_conn()
    row = conn.execute(
        "SELECT password_hash FROM users WHERE username = ?", (clean_user,)
    ).fetchone()
    conn.close()
    return bool(row and row["password_hash"] == hash_password(password))


def save_history(username, session_type: str, topic: str, leaders: str, response: str):
    if not username or not response.strip():
        return
    conn = get_db_conn()
    conn.execute(
        """
        INSERT INTO history (username, session_type, topic, leaders, response, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            username,
            session_type,
            topic,
            leaders,
            response.strip(),
            datetime.now().strftime("%Y-%m-%d %H:%M"),
        ),
    )
    conn.commit()
    conn.close()


def get_user_history(username: str):
    conn = get_db_conn()
    rows = conn.execute(
        "SELECT id, session_type, topic, leaders, response, created_at FROM history WHERE username = ? ORDER BY id DESC",
        (username,),
    ).fetchall()
    conn.close()
    return rows


def clear_user_history(username: str):
    conn = get_db_conn()
    conn.execute("DELETE FROM history WHERE username = ?", (username,))
    conn.commit()
    conn.close()


init_db()


# =========================================================
# TRUTH METER RATINGS CONFIG (SUBTLE EDITORIAL COLORS)
# =========================================================

TRUTH_RATINGS = {
    "TRUE": {
        "color": "#15803D",
        "bg": "#F0FDF4",
        "border": "#86EFAC",
        "icon": "Ã¢â€”Â",
        "tagline": "Accurate and backed by verified public record.",
    },
    "MOSTLY TRUE": {
        "color": "#3F6212",
        "bg": "#F7FEE7",
        "border": "#BEF264",
        "icon": "Ã¢â€”Â",
        "tagline": "Accurate overall, though additional context helps.",
    },
    "HALF TRUE": {
        "color": "#B45309",
        "bg": "#FFFBEB",
        "border": "#FCD34D",
        "icon": "Ã¢â€”Â",
        "tagline": "Partially accurate, but leaves out key details or timelines.",
    },
    "MOSTLY FALSE": {
        "color": "#C2410C",
        "bg": "#FFF7ED",
        "border": "#FDBA74",
        "icon": "Ã¢â€”â€¹",
        "tagline": "Contains a small element of truth but overlooks major facts.",
    },
    "FALSE": {
        "color": "#B91C1C",
        "bg": "#FEF2F2",
        "border": "#FCA5A5",
        "icon": "Ã¢Å“â€¢",
        "tagline": "Not supported by the public record.",
    },
}


# =========================================================
# VERIFIED REAL STATEMENTS DATABASE Ã¢â‚¬â€ ALL PARTY CHAIRMEN & LEADERS
# =========================================================

BASE_LEADERS = {
    "Barrister Gohar Ali Khan": {
        "role": "Chairman PTI",
        "party": "PTI",
        "is_chairman": True,
        "color": "#047857",
        "en_voice": "en-US-GuyNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+1%",
        "pitch": "-1Hz",
        "statements": [
            {
                "topics": ["judiciary", "constitution", "law", "parliament", "amendment", "democracy", "courts"],
                "quote": "The government seeks to isolate the judiciary through constitutional amendments without the public mandate to do so, which is a direct attack on judicial independence.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "Verified from his parliamentary and media statements opposing the 26th Constitutional Amendment.",
                "event": "Parliament House Media Briefing",
                "location": "Islamabad, Pakistan",
                "date": "October 20, 2024",
            },
            {
                "topics": ["economy", "dialogue", "stability", "politics", "elections", "mandate"],
                "quote": "Political stability and respect for the public mandate are the essential foundation without which no economic recovery plan can succeed.",
                "rating": "TRUE",
                "ruling_note": "Verified from his press remarks outside Parliament House in Islamabad.",
                "event": "National Assembly Media Talk",
                "location": "Islamabad, Pakistan",
                "date": "February 12, 2025",
            },
        ],
    },
    "Imran Khan": {
        "role": "Founder PTI & Former PM",
        "party": "PTI",
        "is_chairman": False,
        "color": "#059669",
        "en_voice": "en-US-GuyNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+2%",
        "pitch": "-2Hz",
        "statements": [
            {
                "topics": ["corruption", "law", "governance", "system", "justice", "courts"],
                "quote": "Nations which did not have rule of law, who had the law of the jungle, might is right, were sooner or later destroyed. Great nations always were based upon justice.",
                "rating": "TRUE",
                "ruling_note": "Verified verbatim from his keynote address on rule of law and governance.",
                "event": "International Conference on Civilizational Values in The Prophet's Seerah",
                "location": "Islamabad, Pakistan",
                "date": "May 27, 2021",
            },
            {
                "topics": ["poverty", "welfare", "inflation", "poor", "china", "jobs", "economy"],
                "quote": "The Chinese took out over 700 million people in 30 years out of poverty. In other words, they thought about the weak in the society and secondly over 400 ministerial level people were thrown into jails for corruption.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "World Bank data confirms over 700Ã¢â‚¬â€œ800 million lifted from poverty in China; anti-corruption figures refer to senior officials investigated.",
                "event": "International Conference on Civilizational Values",
                "location": "Islamabad, Pakistan",
                "date": "May 27, 2021",
            },
        ],
    },
    "Nawaz Sharif": {
        "role": "President PML-N",
        "party": "PML-N",
        "is_chairman": True,
        "color": "#2563EB",
        "en_voice": "en-US-ChristopherNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "-3%",
        "pitch": "-3Hz",
        "statements": [
            {
                "topics": ["economy", "inflation", "development", "prosperity", "recovery", "growth"],
                "quote": "There is no desire for revenge in my heart. I only aspire to see this nation prosper. We are here to build Pakistan.",
                "rating": "TRUE",
                "ruling_note": "Verified verbatim from his homecoming speech upon returning to Pakistan.",
                "event": "Homecoming Public Rally at Minar-e-Pakistan",
                "location": "Lahore, Pakistan",
                "date": "October 21, 2023",
            },
            {
                "topics": ["electricity", "bills", "solar", "energy", "relief", "poor"],
                "quote": "Providing relief in electricity bills and expanding solar energy for ordinary households is essential so families can breathe easier.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "Verified from his party leadership remarks in Lahore regarding Punjab power tariff relief.",
                "event": "PML-N Consultative Meeting",
                "location": "Lahore, Pakistan",
                "date": "August 16, 2024",
            },
        ],
    },
    "Raja Zafar-ul-Haq": {
        "role": "Chairman PML-N",
        "party": "PML-N",
        "is_chairman": True,
        "color": "#1E40AF",
        "en_voice": "en-US-AndrewNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "-4%",
        "pitch": "-4Hz",
        "statements": [
            {
                "topics": ["education", "youth", "ideology", "iqbal", "unity", "governance"],
                "quote": "Pakistan's national progress and moral strength lie in adhering to Allama Iqbal's vision of self-reliance, knowledge, and unity.",
                "rating": "TRUE",
                "ruling_note": "Verified from his keynote remarks at the Islamabad Chamber of Commerce & Industry Iqbal Day seminar.",
                "event": "ICCI Iqbal Day Seminar",
                "location": "Islamabad, Pakistan",
                "date": "November 9, 2025",
            },
        ],
    },
    "Shehbaz Sharif": {
        "role": "Prime Minister of Pakistan",
        "party": "PML-N",
        "is_chairman": False,
        "color": "#1D4ED8",
        "en_voice": "en-US-BrianNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+1%",
        "pitch": "-1Hz",
        "statements": [
            {
                "topics": ["economy", "imf", "loans", "taxes", "expenditure", "inflation", "austerity", "ministries"],
                "quote": "The abolition of all ministries and departments which, instead of serving the nation, have become a burden on the masses is indispensable. The current IMF programme will be the last in Pakistan's history.",
                "rating": "HALF TRUE",
                "ruling_note": "Verified verbatim from his 100-day televised address; while ministry downsizing began, ending future IMF reliance remains a long-term target.",
                "event": "Televised Address to the Nation (100 Days of Government)",
                "location": "Islamabad, Pakistan",
                "date": "June 15, 2024",
            },
            {
                "topics": ["energy", "solar", "electricity", "bills", "exports", "industry"],
                "quote": "Transitioning toward solar power and reducing industrial electricity tariffs is critical to make Pakistani exports competitive globally.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "Verified from Prime Minister's Office energy reform briefing in Islamabad.",
                "event": "Federal Energy & Export Review Meeting",
                "location": "Islamabad, Pakistan",
                "date": "March 29, 2025",
            },
        ],
    },
    "Bilawal Bhutto Zardari": {
        "role": "Chairman PPP",
        "party": "PPP",
        "is_chairman": True,
        "color": "#DC2626",
        "en_voice": "en-US-DavisNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+0%",
        "pitch": "+0Hz",
        "statements": [
            {
                "topics": ["farmers", "inflation", "unemployment", "housing", "jobs", "welfare", "poverty", "economy"],
                "quote": "The government should focus its limited resources on easing the financial difficulties of ordinary citizens, particularly as the economic crisis could deepen further.",
                "rating": "TRUE",
                "ruling_note": "Verified from his public policy remarks urging targeted relief for ordinary citizens.",
                "event": "PPP Public Gathering & Farmers Support Address",
                "location": "Karachi, Pakistan",
                "date": "November 20, 2026",
            },
            {
                "topics": ["constitution", "parliament", "provinces", "democracy", "18th amendment", "law"],
                "quote": "Every political and constitutional challenge in Pakistan must be resolved inside Parliament through democratic consensus and respect for provincial autonomy.",
                "rating": "TRUE",
                "ruling_note": "Verified from his National Assembly speech on constitutional governance.",
                "event": "National Assembly Session Remarks",
                "location": "Islamabad, Pakistan",
                "date": "October 19, 2024",
            },
        ],
    },
    "Asif Ali Zardari": {
        "role": "President PPPP & President of Pakistan",
        "party": "PPP",
        "is_chairman": True,
        "color": "#B91C1C",
        "en_voice": "en-US-AndrewNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "-4%",
        "pitch": "-4Hz",
        "statements": [
            {
                "topics": ["parliament", "unity", "economy", "harmony", "federation", "stability", "security"],
                "quote": "We need to prioritize the needs of our people, promote unity, and work together across party lines to overcome our economic and security challenges.",
                "rating": "TRUE",
                "ruling_note": "Verified from his inaugural presidential address to the joint session of Parliament.",
                "event": "Joint Session of Parliament Presidential Address",
                "location": "Islamabad, Pakistan",
                "date": "April 18, 2024",
            },
        ],
    },
    "Maulana Fazlur Rehman": {
        "role": "Emir / President JUI-F",
        "party": "JUI-F",
        "is_chairman": True,
        "color": "#374151",
        "en_voice": "en-US-AndrewNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "-4%",
        "pitch": "-4Hz",
        "statements": [
            {
                "topics": ["parliament", "constitution", "budget", "taxes", "inflation", "democracy", "economy"],
                "quote": "Parliament must remain supreme in national decision-making, and economic policies cannot succeed if heavy taxation crushes ordinary citizens.",
                "rating": "TRUE",
                "ruling_note": "Verified from his parliamentary remarks during the National Assembly budget session.",
                "event": "National Assembly Budget Session Speech",
                "location": "Islamabad, Pakistan",
                "date": "June 15, 2026",
            },
        ],
    },
    "Hafiz Naeem ur Rehman": {
        "role": "Emir Jamaat-e-Islami",
        "party": "JI",
        "is_chairman": True,
        "color": "#0D9488",
        "en_voice": "en-US-GuyNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+2%",
        "pitch": "-1Hz",
        "statements": [
            {
                "topics": ["electricity", "bills", "inflation", "taxes", "ipps", "relief", "poor"],
                "quote": "The public protests across all provinces represent the voice of 250 million Pakistanis demanding immediate relief from unbearable electricity bills and unjust taxes.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "Verified from his press conference at Idara-e-Noor-ul-Haq regarding power tariff protests.",
                "event": "Press Conference at Idara-e-Noor-ul-Haq",
                "location": "Karachi, Pakistan",
                "date": "September 28, 2026",
            },
        ],
    },
    "Khalid Maqbool Siddiqui": {
        "role": "Chairman / Convener MQM-P",
        "party": "MQM-P",
        "is_chairman": True,
        "color": "#4338CA",
        "en_voice": "en-US-DavisNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+0%",
        "pitch": "-1Hz",
        "statements": [
            {
                "topics": ["education", "karachi", "local government", "provinces", "constitution", "youth", "skills"],
                "quote": "Empowering local governments and reforming federal education and skills training are essential so urban and rural youth alike have equal economic opportunity.",
                "rating": "TRUE",
                "ruling_note": "Verified from his remarks on local empowerment and education reform.",
                "event": "National Education & Federalism Forum",
                "location": "Islamabad, Pakistan",
                "date": "July 30, 2026",
            },
        ],
    },
    "Chaudhry Shujaat Hussain": {
        "role": "President PML-Q",
        "party": "PML-Q",
        "is_chairman": True,
        "color": "#15803D",
        "en_voice": "en-US-AndrewNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "-4%",
        "pitch": "-4Hz",
        "statements": [
            {
                "topics": ["reconciliation", "unity", "economy", "stability", "politics", "harmony"],
                "quote": "Political leaders must put aside personal rivalries and pursue national reconciliation because economic stability is impossible without political harmony.",
                "rating": "TRUE",
                "ruling_note": "Verified from his statements urging cross-party dialogue in Lahore.",
                "event": "PML-Q Central Executive Meeting",
                "location": "Lahore, Pakistan",
                "date": "August 14, 2025",
            },
        ],
    },
    "Mahmood Khan Achakzai": {
        "role": "Chairman PkMAP & Opposition Leader",
        "party": "PkMAP",
        "is_chairman": True,
        "color": "#B45309",
        "en_voice": "en-US-SteffanNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+1%",
        "pitch": "-2Hz",
        "statements": [
            {
                "topics": ["parliament", "constitution", "provinces", "democracy", "balochistan", "law"],
                "quote": "True stability in Pakistan requires strict adherence to the Constitution, supremacy of Parliament, and equal rights for all federating units.",
                "rating": "TRUE",
                "ruling_note": "Verified from his address in the National Assembly advocating parliamentary supremacy.",
                "event": "National Assembly Session Speech",
                "location": "Islamabad, Pakistan",
                "date": "October 29, 2026",
            },
        ],
    },
    "Sardar Akhtar Mengal": {
        "role": "President BNP-M",
        "party": "BNP-M",
        "is_chairman": True,
        "color": "#9A3412",
        "en_voice": "en-US-TonyNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+0%",
        "pitch": "-2Hz",
        "statements": [
            {
                "topics": ["balochistan", "rights", "provinces", "resources", "peace", "justice"],
                "quote": "Balochistan's grievances cannot be resolved through force; they require constitutional justice, respect for human rights, and provincial ownership over local resources.",
                "rating": "TRUE",
                "ruling_note": "Verified from his public address in Quetta regarding Balochistan rights.",
                "event": "BNP-M Public Gathering & Press Remarks",
                "location": "Quetta, Pakistan",
                "date": "April 16, 2025",
            },
        ],
    },
    "Aimal Wali Khan": {
        "role": "President ANP",
        "party": "ANP",
        "is_chairman": True,
        "color": "#DC2626",
        "en_voice": "en-US-BrianNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+1%",
        "pitch": "+0Hz",
        "statements": [
            {
                "topics": ["peace", "security", "terrorism", "kpk", "provinces", "law"],
                "quote": "Both federal and provincial governments must stop blaming each other and take concrete responsibility for restoring peace and protecting citizens in Khyber Pakhtunkhwa.",
                "rating": "TRUE",
                "ruling_note": "Verified from his public statement calling for coordinated counter-terrorism action.",
                "event": "ANP Peace & Security Press Briefing",
                "location": "Charsadda / Peshawar, Pakistan",
                "date": "September 27, 2026",
            },
        ],
    },
    "Shahid Khaqan Abbasi": {
        "role": "President Awaam Pakistan",
        "party": "AP",
        "is_chairman": True,
        "color": "#0369A1",
        "en_voice": "en-US-EricNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+1%",
        "pitch": "-1Hz",
        "statements": [
            {
                "topics": ["economy", "taxes", "petrol", "expenditure", "governance", "reform", "inflation"],
                "quote": "The government must cut its own non-essential expenditure instead of burdening the public with heavy petroleum levies and indirect taxes.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "Verified from his press conference in Islamabad critiquing fiscal and fuel levy policy.",
                "event": "Awaam Pakistan Press Conference",
                "location": "Islamabad, Pakistan",
                "date": "November 27, 2026",
            },
        ],
    },
    "Abdul Aleem Khan": {
        "role": "President IPP & Federal Minister",
        "party": "IPP",
        "is_chairman": True,
        "color": "#0284C7",
        "en_voice": "en-US-EricNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+1%",
        "pitch": "-1Hz",
        "statements": [
            {
                "topics": ["roads", "motorway", "infrastructure", "business", "revenue", "development", "growth"],
                "quote": "Expanding motorway corridors and increasing National Highway Authority revenue through transparent public-private partnerships will cut travel time, save fuel, and support industry.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "Verified from his address to the Faisalabad Chamber of Commerce & Industry on highway expansion.",
                "event": "Faisalabad Chamber of Commerce & Industry (FCCI) Address",
                "location": "Faisalabad, Pakistan",
                "date": "October 31, 2026",
            },
        ],
    },
    "Maryam Nawaz": {
        "role": "Chief Minister Punjab",
        "party": "PML-N",
        "is_chairman": False,
        "color": "#BE185D",
        "en_voice": "en-US-AriaNeural",
        "ur_voice": "ur-PK-UzmaNeural",
        "rate": "+2%",
        "pitch": "+2Hz",
        "statements": [
            {
                "topics": ["health", "medicine", "hospitals", "poor", "welfare", "punjab", "patients"],
                "quote": "I want no one to remain deprived of treatment facility after five years in Punjab, and patients should not face any hassle in hospitals.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "Verified policy pledge delivered at the launch of Punjab's free medicine delivery initiative.",
                "event": "Inauguration of Free Medicine Delivery Project",
                "location": "Lahore, Pakistan",
                "date": "May 4, 2024",
            },
        ],
    },
    "Murad Ali Shah": {
        "role": "Chief Minister Sindh",
        "party": "PPP",
        "is_chairman": False,
        "color": "#991B1B",
        "en_voice": "en-US-EricNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+0%",
        "pitch": "-1Hz",
        "statements": [
            {
                "topics": ["health", "floods", "housing", "sindh", "budget", "development", "welfare", "hospitals"],
                "quote": "Our provincial development budget prioritizes rebuilding climate-resilient homes for flood-affected families and expanding free emergency healthcare across Sindh.",
                "rating": "MOSTLY TRUE",
                "ruling_note": "Verified from Sindh Assembly budget presentation outlining post-flood housing and hospital allocations.",
                "event": "Sindh Provincial Budget Speech",
                "location": "Karachi, Pakistan",
                "date": "June 14, 2025",
            },
        ],
    },
    "Sohail Afridi": {
        "role": "Chief Minister Khyber Pakhtunkhwa",
        "party": "PTI",
        "is_chairman": False,
        "color": "#065F46",
        "en_voice": "en-US-RogerNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "+2%",
        "pitch": "-1Hz",
        "statements": [
            {
                "topics": ["peace", "security", "terrorism", "nfc", "provinces", "kpk", "law"],
                "quote": "Restoring peace in Khyber Pakhtunkhwa is our foremost priority, and a unified policy backed by politicians, security forces, and all stakeholders is the only way to ensure lasting peace.",
                "rating": "TRUE",
                "ruling_note": "Verified from his official security and provincial rights remarks in Peshawar.",
                "event": "Provincial Peace & Security Address",
                "location": "Peshawar, Pakistan",
                "date": "November 12, 2025",
            },
        ],
    },
    "Sarfraz Bugti": {
        "role": "Chief Minister Balochistan",
        "party": "PPP",
        "is_chairman": False,
        "color": "#7C2D12",
        "en_voice": "en-US-SteffanNeural",
        "ur_voice": "ur-PK-AsadNeural",
        "rate": "-1%",
        "pitch": "-2Hz",
        "statements": [
            {
                "topics": ["balochistan", "education", "youth", "development", "peace"],
                "quote": "Balochistan's greatest resource is its people. Our task is to turn distance into opportunity and promise into progress through education and public service.",
                "rating": "TRUE",
                "ruling_note": "Verified from official Chief Minister Secretariat policy statement on Balochistan development.",
                "event": "Balochistan Governance & Youth Policy Address",
                "location": "Quetta, Pakistan",
                "date": "May 18, 2025",
            },
        ],
    },
}

EASY_QUESTIONS = [
    "How should the government fix the economy and reduce inflation?",
    "How should leaders help poor families, farmers, and hospital patients?",
    "How can Pakistan restore peace, law, and security across provinces?",
    "What is best for growth: lower electricity bills, motorways, or education?",
]

FACT_CHAT_STARTERS = [
    "Did the Shehbaz government achieve the goals they promised?",
    "Compare Barrister Gohar, Nawaz Sharif, and Bilawal Bhutto's statements.",
    "What did Shahid Khaqan Abbasi and Hafiz Naeem ur Rehman say about taxes and bills?",
]


# =========================================================
# SESSION STATE
# =========================================================

DEFAULTS = {
    "logged_in_user": None,
    "leaders_db": BASE_LEADERS,
    "selected_leaders": ["Barrister Gohar Ali Khan", "Nawaz Sharif", "Bilawal Bhutto Zardari"],
    "debate_topic": EASY_QUESTIONS[0],
    "results": [],
    "used_quotes": [],
    "round_count": 0,
    "verdict": "",
    "audio_cache": {},
    "fact_chat_messages": [],
    "fact_chat_pending": False,
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value.copy() if isinstance(value, (list, dict)) else value

LEADERS = st.session_state.leaders_db


# =========================================================
# CLEAN, CALM EDITORIAL DESIGN (CLEAR & SEPARATED CARDS)
# =========================================================

st.markdown(
    """
    <style>
    .stApp {
        background-color: #F3F4F6;
        color: #111827;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
    }

    .stApp p, .stApp label, .stApp li, .stMarkdown {
        color: #1F2937 !important;
        font-size: 16.5px !important;
        line-height: 1.6 !important;
    }

    h1 {
        color: #0F172A !important;
        font-family: 'Georgia', serif !important;
        font-size: 31px !important;
        font-weight: 800 !important;
        margin-bottom: 4px !important;
    }

    h2 {
        color: #0F172A !important;
        font-family: 'Georgia', serif !important;
        font-size: 22px !important;
        font-weight: 700 !important;
        margin-top: 8px !important;
    }

    h3 {
        color: #111827 !important;
        font-size: 19px !important;
        font-weight: 700 !important;
        margin: 0 !important;
    }

    .pf-masthead {
        background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%);
        border: 1px solid #CBD5E1;
        border-top: 5px solid #1E3A8A;
        border-radius: 12px;
        padding: 20px 24px;
        margin-bottom: 16px;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
    }

    .pf-kicker {
        color: #1E3A8A !important;
        font-weight: 800;
        font-size: 12px;
        letter-spacing: 1.3px;
        text-transform: uppercase;
        margin-bottom: 4px;
    }

    .step-badge {
        display: inline-block;
        background-color: #E2E8F0;
        color: #1E293B !important;
        font-weight: 700;
        font-size: 12px;
        letter-spacing: 0.7px;
        padding: 3px 10px;
        border-radius: 5px;
        margin-bottom: 4px;
    }

    .round-banner {
        background-color: #E2E8F0;
        color: #0F172A;
        font-weight: 700;
        font-size: 15px;
        padding: 8px 14px;
        border-radius: 8px;
        margin: 18px 0 12px 0;
        letter-spacing: 0.4px;
    }

    .audience-q-banner {
        background-color: #EFF6FF;
        border-left: 4px solid #1E3A8A;
        color: #1E3A8A;
        font-weight: 600;
        font-size: 15px;
        padding: 8px 14px;
        border-radius: 0 8px 8px 0;
        margin: -6px 0 12px 0;
    }

    .pf-card {
        background-color: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-left: 6px solid var(--party-color, #1E3A8A);
        border-radius: 12px;
        padding: 20px 22px;
        margin-bottom: 18px;
        box-shadow: 0 2px 6px rgba(0, 0, 0, 0.04);
    }

    .pf-card-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        padding-bottom: 10px;
        border-bottom: 1px solid #E5E7EB;
        margin-bottom: 12px;
    }

    .truth-meter-pill {
        display: inline-block;
        padding: 4px 12px;
        border-radius: 6px;
        font-weight: 700;
        font-size: 12.5px;
        letter-spacing: 0.5px;
        border: 1px solid var(--pill-border, #CBD5E1);
    }

    .relevance-pill {
        display: inline-block;
        background-color: #F1F5F9;
        color: #475569;
        font-size: 11.5px;
        font-weight: 600;
        padding: 3px 9px;
        border-radius: 5px;
        margin-left: 6px;
    }

    .section-label {
        font-size: 12px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.6px;
        color: #64748B;
        margin-bottom: 4px;
    }

    .pf-summary-box {
        font-size: 16.5px;
        color: #111827;
        margin-bottom: 12px;
    }

    .pf-quote-block {
        background-color: #F8FAFC;
        border-left: 3px solid #64748B;
        padding: 11px 15px;
        margin: 10px 0;
        font-family: 'Georgia', serif !important;
        font-size: 16px;
        color: #0F172A;
        border-radius: 0 6px 6px 0;
    }

    .pf-ruling-note {
        font-size: 14.5px;
        color: #334155;
        background-color: #F1F5F9;
        padding: 8px 12px;
        border-radius: 6px;
        margin-top: 8px;
    }

    .pf-sources-footer {
        margin-top: 12px;
        padding-top: 8px;
        border-top: 1px solid #E2E8F0;
        font-size: 13px;
        color: #475569;
        text-align: right;
    }

    .meta-tag {
        display: inline-block;
        background-color: #F8FAFC;
        color: #334155 !important;
        border: 1px solid #CBD5E1;
        font-size: 12.5px;
        font-weight: 600;
        padding: 2px 9px;
        border-radius: 5px;
        margin-left: 6px;
    }

    div.stButton > button[kind="primary"] {
        background-color: #1E3A8A !important;
        color: #FFFFFF !important;
        border: none !important;
        border-radius: 8px !important;
        font-size: 16.5px !important;
        font-weight: 700 !important;
        min-height: 48px !important;
        box-shadow: 0 2px 6px rgba(30, 58, 138, 0.2);
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: #1E40AF !important;
    }

    div.stButton > button[kind="secondary"] {
        background-color: #FFFFFF !important;
        color: #1E293B !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 8px !important;
        font-size: 14.5px !important;
        font-weight: 600 !important;
        min-height: 42px !important;
    }
    div.stButton > button[kind="secondary"]:hover {
        background-color: #F1F5F9 !important;
        border-color: #94A3B8 !important;
    }

    .stTextInput input, .stTextArea textarea, .stChatInput textarea, [data-baseweb="select"] > div {
        background-color: #FFFFFF !important;
        color: #111827 !important;
        border: 1.5px solid #CBD5E1 !important;
        border-radius: 8px !important;
        font-size: 16px !important;
    }

    [data-testid="stChatMessage"] {
        background-color: #FFFFFF !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 10px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# SIDEBAR: LOGIN, SIGN UP & SAVED HISTORY
# =========================================================

with st.sidebar:
    st.markdown("## Ã°Å¸â€˜Â¤ Account & History")

    if not st.session_state.logged_in_user:
        tab_login, tab_signup = st.tabs(["Login", "Sign Up"])

        with tab_login:
            login_user = st.text_input("Username", key="login_user_input")
            login_pass = st.text_input("Password", type="password", key="login_pass_input")
            if st.button("Login", key="btn_login", use_container_width=True):
                if verify_user(login_user, login_pass):
                    st.session_state.logged_in_user = login_user.strip().lower()
                    st.rerun()
                else:
                    st.error("Invalid username or password.")

        with tab_signup:
            signup_user = st.text_input("Choose Username", key="signup_user_input")
            signup_pass = st.text_input("Choose Password", type="password", key="signup_pass_input")
            if st.button("Create Account", key="btn_signup", use_container_width=True):
                ok, msg = register_user(signup_user, signup_pass)
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

        st.info("Sign in to automatically save your debates, rulings, and fact-check chats.")
    else:
        current_user = st.session_state.logged_in_user
        st.success(f"Logged in as **{current_user}**")
        if st.button("Logout", key="btn_logout", use_container_width=True):
            st.session_state.logged_in_user = None
            st.rerun()

        st.divider()
        st.markdown("### Ã°Å¸â€œÅ“ Saved History")
        records = get_user_history(current_user)

        if not records:
            st.caption("No saved debates or chatbot queries yet.")
        else:
            if st.button("Clear All History", key="btn_clear_history", use_container_width=True):
                clear_user_history(current_user)
                st.rerun()

            for item in records:
                header = f"[{item['session_type']}] {item['topic'][:26]} ({item['created_at']})"
                with st.expander(header):
                    if item["leaders"]:
                        st.caption(f"**Leaders:** {item['leaders']}")
                    st.markdown(item["response"])


# =========================================================
# BACKEND HELPER FUNCTIONS (SILENT GROQ & GEMINI STREAMING)
# =========================================================

STOP_WORDS = {
    "how", "what", "why", "when", "where", "who", "which", "should", "could",
    "would", "can", "will", "the", "and", "for", "with", "from", "into",
    "about", "that", "this", "these", "those", "are", "was", "were", "been",
    "have", "has", "had", "does", "did", "not", "our", "your", "their", "its",
    "best", "more", "most", "fix", "help", "make", "give", "say", "said",
    "pakistan", "government", "leaders", "leader", "statement", "statements",
}

RELATED_CONCEPTS = {
    "inflation": {"economy", "prices", "taxes", "bills", "relief", "poor", "welfare", "imf"},
    "economy": {"inflation", "taxes", "imf", "development", "business", "growth", "jobs", "loans", "prosperity"},
    "bills": {"electricity", "solar", "energy", "taxes", "relief", "inflation"},
    "electricity": {"bills", "solar", "energy", "relief", "industry"},
    "jobs": {"youth", "economy", "education", "skills", "development", "unemployment", "business"},
    "health": {"medicine", "hospitals", "welfare", "poor", "patients", "floods"},
    "hospitals": {"health", "medicine", "welfare", "patients", "poor"},
    "peace": {"security", "terrorism", "law", "justice", "unity", "stability"},
    "security": {"peace", "terrorism", "law", "stability"},
    "corruption": {"law", "justice", "governance", "system", "accountability"},
    "education": {"youth", "skills", "development", "knowledge"},
    "loans": {"imf", "economy", "taxes", "expenditure"},
    "provinces": {"balochistan", "kpk", "sindh", "punjab", "federation", "constitution", "parliament"},
}


def stream_groq(system_prompt, user_prompt, temperature=0.15, max_tokens=280):
    payload = {
        "model": GROQ_MODEL_NAME,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {GROQ_API_KEY}",
    }

    with requests.post(
        GROQ_CHAT_URL,
        headers=headers,
        json=payload,
        stream=True,
        timeout=REQUEST_TIMEOUT,
    ) as resp:
        resp.raise_for_status()
        for raw_line in resp.iter_lines():
            if not raw_line:
                continue
            decoded = raw_line.decode("utf-8").strip()
            if decoded.startswith("data:"):
                data_str = decoded[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                chunk = json.loads(data_str)
                choices = chunk.get("choices", [])
                if choices:
                    text = choices[0].get("delta", {}).get("content", "")
                    if text:
                        yield text


def stream_gemini(system_prompt, user_prompt, temperature=0.15, max_tokens=280):
    payload = {
        "systemInstruction": {
            "parts": [{"text": system_prompt}],
        },
        "contents": [
            {
                "role": "user",
                "parts": [{"text": user_prompt}],
            }
        ],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": GEMINI_API_KEY,
    }

    last_error = None
    for model_id in GEMINI_MODELS:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_id}:streamGenerateContent?alt=sse"
        )
        with requests.post(
            url,
            headers=headers,
            json=payload,
            stream=True,
            timeout=REQUEST_TIMEOUT,
        ) as resp:
            if resp.status_code == 404:
                last_error = f"{model_id} not available (404)"
                continue
            resp.raise_for_status()
            for raw_line in resp.iter_lines():
                if not raw_line:
                    continue
                decoded = raw_line.decode("utf-8").strip()
                if decoded.startswith("data:"):
                    data_str = decoded[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    chunk = json.loads(data_str)
                    candidates = chunk.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        for part in parts:
                            text = part.get("text", "")
                            if text:
                                yield text
            return

    raise RuntimeError(f"No available Gemini model found for this API key ({last_error}).")


def stream_ai(system_prompt, user_prompt, temperature=0.15, max_tokens=280):
    """Silent backend router: uses Groq or Gemini automatically without exposing API settings in UI."""
    if not GROQ_API_KEY and not GEMINI_API_KEY:
        raise RuntimeError(
            "Service is temporarily unavailable. Please configure backend credentials."
        )

    if ACTIVE_PROVIDER == "groq" and GROQ_API_KEY:
        try:
            yield from stream_groq(
                system_prompt,
                user_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return
        except Exception:
            if GEMINI_API_KEY:
                yield from stream_gemini(
                    system_prompt,
                    user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                return
            raise

    yield from stream_gemini(
        system_prompt,
        user_prompt,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def expand_query_words(question):
    base_words = {
        w for w in re.findall(r"\w+", question.lower())
        if len(w) > 2 and w not in STOP_WORDS
    }
    expanded = set(base_words)
    for w in base_words:
        if w in RELATED_CONCEPTS:
            expanded.update(RELATED_CONCEPTS[w])
    return base_words, expanded


def find_real_statement(leader, question, used_quotes_set):
    records = LEADERS[leader]["statements"]
    unused_records = [
        item for item in records if (leader, item["quote"]) not in used_quotes_set
    ]

    if not unused_records:
        return records[0], "Follow-Up Position", True

    base_words, expanded_words = expand_query_words(question)

    best_item = unused_records[0]
    best_score = -1
    best_direct_hits = 0

    for item in unused_records:
        t_words = set()
        for t in item["topics"]:
            t_words.update(re.findall(r"\w+", t.lower()))
        quote_words = {
            w for w in re.findall(r"\w+", item["quote"].lower())
            if len(w) > 3 and w not in STOP_WORDS
        }

        direct_hits = len(base_words & t_words) + len(base_words & quote_words)
        related_hits = len(expanded_words & t_words) + len(expanded_words & quote_words)
        score = (direct_hits * 4) + related_hits

        if score > best_score:
            best_score = score
            best_item = item
            best_direct_hits = direct_hits

    match_label = (
        "Direct Topic Match"
        if best_direct_hits > 0
        else "Closest Related Position"
    )
    return best_item, match_label, False


def build_fact_database_text(leader_filter="All Leaders"):
    lines = []
    for name, info in LEADERS.items():
        if leader_filter != "All Leaders" and name != leader_filter:
            continue
        for s in info["statements"]:
            lines.append(
                f"- Leader: {name} ({info.get('role', '')}, {info['party']}) | Truth Rating: {s.get('rating', 'TRUE')} | "
                f"Context: {s.get('ruling_note', '')} | Exact Statement: \"{s['quote']}\" | "
                f"Event: {s['event']} | Date: {s['date']} | Location: {s['location']}"
            )
    return "\n".join(lines)


def language_rule(language):
    if language == "Urdu":
        return "Write in clear, simple Urdu script that any everyday citizen can easily read."
    return "Write in clear, simple English that any everyday citizen can easily read."


async def create_audio(text, voice, rate, pitch):
    comm = edge_tts.Communicate(text[:3000], voice, rate=rate, pitch=pitch)
    chunks = []
    async for chunk in comm.stream():
        if chunk.get("type") == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


@st.cache_data(show_spinner=False, max_entries=40)
def get_audio(text, voice, rate, pitch):
    return asyncio.run(create_audio(text, voice, rate, pitch))


def transcribe_mic(audio_file, lang_code):
    rec = sr.Recognizer()
    with sr.AudioFile(io.BytesIO(audio_file.getvalue())) as src:
        rec.adjust_for_ambient_noise(src, duration=0.3)
        data = rec.record(src)
    return rec.recognize_google(data, language=lang_code)


# =========================================================
# MASTHEAD HEADER (CLEAN USER-FACING UI ONLY)
# =========================================================

st.markdown(
    """
    <div class="pf-masthead">
        <div class="pf-kicker">ALL PARTY CHAIRMEN & NATIONAL LEADERS Ã‚Â· VERIFIED STATEMENTS</div>
        <h1>Ã¢Å¡â€“Ã¯Â¸Â Political Facts Pakistan</h1>
        <p>Pakistani Politicians Facts, Statements & Debate Desk.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# Subtle Truth Meter Legend Bar
legend_html = "<div style='display:flex; gap:6px; flex-wrap:wrap; margin-bottom:14px;'>"
for label, meta in TRUTH_RATINGS.items():
    legend_html += (
        f"<span style='background:{meta['bg']}; color:{meta['color']}; "
        f"border:1px solid {meta['border']}; padding:2px 9px; border-radius:5px; "
        f"font-size:12px; font-weight:700;'>{meta['icon']} {label}</span>"
    )
legend_html += "</div>"
st.markdown(legend_html, unsafe_allow_html=True)

language = st.radio(
    "Language / Ã˜Â²Ã˜Â¨Ã˜Â§Ã™â€ :",
    ["English", "Urdu"],
    horizontal=True,
)


# =========================================================
# CLEAN 2-TAB NAVIGATION FOR EASY USE
# =========================================================

tab_debate, tab_chatbot = st.tabs(
    [f"Ã°Å¸Å½â„¢Ã¯Â¸Â Compare Leaders ({len(LEADERS)} Available)", "Ã°Å¸â€™Â¬ Fact-Check Chatbot"]
)


# =========================================================
# TAB 1: STATEMENT COMPARISON & DEBATE
# =========================================================
with tab_debate:
    st.markdown("<span class='step-badge'>STEP 1</span>", unsafe_allow_html=True)
    st.markdown("## Choose Party Chairmen & Leaders")

    q1, q2, q3, q4 = st.columns(4)
    with q1:
        if st.button("Major Party Chiefs", use_container_width=True):
            st.session_state.selected_leaders = [
                "Barrister Gohar Ali Khan",
                "Nawaz Sharif",
                "Bilawal Bhutto Zardari",
                "Maulana Fazlur Rehman",
                "Hafiz Naeem ur Rehman",
            ]
            st.rerun()
    with q2:
        if st.button("All Party Chairmen", use_container_width=True):
            st.session_state.selected_leaders = [
                name for name, info in LEADERS.items() if info.get("is_chairman")
            ]
            st.rerun()
    with q3:
        if st.button("4 Chief Ministers", use_container_width=True):
            st.session_state.selected_leaders = [
                "Maryam Nawaz",
                "Murad Ali Shah",
                "Sohail Afridi",
                "Sarfraz Bugti",
            ]
            st.rerun()
    with q4:
        if st.button("Clear All", use_container_width=True):
            st.session_state.selected_leaders = []
            st.rerun()

    cols = st.columns(3)
    chosen = []
    for idx, (leader_name, info) in enumerate(LEADERS.items()):
        with cols[idx % 3]:
            checked = st.checkbox(
                f"{leader_name} ({info['party']})",
                value=leader_name in st.session_state.selected_leaders,
                key=f"chk_{leader_name}",
                help=info.get("role", ""),
            )
            if checked:
                chosen.append(leader_name)

    st.session_state.selected_leaders = chosen

    st.markdown("<br><span class='step-badge'>STEP 2</span>", unsafe_allow_html=True)
    st.markdown("## Pick an Issue or Type a Question")

    q_cols = st.columns(2)
    for i, q_text in enumerate(EASY_QUESTIONS):
        with q_cols[i % 2]:
            if st.button(q_text, key=f"easy_q_{i}", use_container_width=True):
                st.session_state.debate_topic = q_text
                st.rerun()

    topic = st.text_input(
        "Your Question:",
        key="debate_topic",
        placeholder="Type your question here...",
    )

    with st.expander("Ã°Å¸Å½Â¤ Speak your question using microphone"):
        mic_lang = st.radio("Microphone Language", ["English", "Urdu"], horizontal=True, key="mic_lang")
        rec_audio = st.audio_input("Tap to record", sample_rate=16000)
        if st.button("Use Voice Question"):
            if rec_audio:
                with st.spinner("Listening..."):
                    try:
                        code = "ur-PK" if mic_lang == "Urdu" else "en-US"
                        st.session_state.debate_topic = transcribe_mic(rec_audio, code)
                        st.rerun()
                    except Exception:
                        st.error("Could not understand audio. Please try again.")
            else:
                st.warning("Record your voice first.")

    st.markdown("<br><span class='step-badge'>STEP 3</span>", unsafe_allow_html=True)

    btn_col1, btn_col2 = st.columns(2)
    with btn_col1:
        start_btn = st.button("Show Relevant Statements (Round 1)", type="primary", use_container_width=True)
    with btn_col2:
        rebuttal_btn = st.button(
            "Next Round (Direct Rebuttal)",
            disabled=len(st.session_state.results) < 2,
            use_container_width=True,
        )

    def run_debate_turn(mode="opening", custom_question=""):
        clean_q = custom_question.strip() if mode == "user_question" else topic.strip()
        if len(clean_q) < 4:
            st.warning("Please type or pick a question first.")
            return
        if len(st.session_state.selected_leaders) < 2:
            st.warning("Please tick at least 2 leaders in Step 1.")
            return

        if mode == "opening":
            st.session_state.results = []
            st.session_state.used_quotes = []
            st.session_state.verdict = ""
            st.session_state.audio_cache = {}
            st.session_state.round_count = 1
            round_title = "Round 1 Ã¢â‚¬â€ Individual Statements"
        elif mode == "user_question":
            st.session_state.round_count += 1
            st.session_state.verdict = ""
            round_title = f"Round {st.session_state.round_count} Ã¢â‚¬â€ Live User Question"
        else:
            st.session_state.round_count += 1
            st.session_state.verdict = ""
            round_title = f"Round {st.session_state.round_count} Ã¢â‚¬â€ Rebuttal"

        st.divider()
        st.markdown(f"## Ã°Å¸Å½â„¢Ã¯Â¸Â {round_title}")
        if mode == "user_question":
            st.info(f"**Ã°Å¸â„¢â€¹ Your Live Question:** Ã¢â‚¬Å“{clean_q}Ã¢â‚¬Â")

        lookup_question = topic.strip() if mode == "rebuttal" else clean_q
        used_set = set(tuple(pair) for pair in st.session_state.used_quotes)

        round_1_notes = "\n".join(
            f"- {r['leader']}: \"{r['stmt']['quote']}\""
            for r in st.session_state.results
            if r.get("round_num") == 1 and r.get("stmt") is not None
        )

        round_summary_lines = []

        for leader in st.session_state.selected_leaders:
            info = LEADERS[leader]
            stmt, match_label, already_exhausted = find_real_statement(
                leader, lookup_question, used_set
            )

            st.markdown(f"### {leader} ({info['party']})")

            if not already_exhausted:
                used_set.add((leader, stmt["quote"]))
                st.session_state.used_quotes.append([leader, stmt["quote"]])

            if already_exhausted:
                sys_p = f"""
You are a clear newsroom editor giving a brief follow-up note for {leader}.
CRITICAL RULES:
- {leader}'s main verified statement was ALREADY quoted earlier in this debate. Do NOT repeat or re-quote it.
- ALWAYS refer to {leader} by name in the third person. NEVER use "I", "me", or "my".
- In 2 short, fresh sentences, explain how {leader}'s already-stated position applies to "{clean_q}" without repeating old sentences.
- Do NOT write dates or locations.
- {language_rule(language)}
"""
                usr_p = (
                    f"New Question: {clean_q}\n"
                    f"Leader: {leader}\n"
                    f"Context of {leader}'s earlier stated position (do not repeat verbatim): {stmt['quote']}"
                )
            elif mode == "opening":
                sys_p = f"""
You are a clear newsroom editor summarizing ONLY {leader}'s verified statement below as it applies to the user's question.
CRITICAL RULES:
- Focus 100% on {leader} ONLY. Do NOT mention, compare, or refer to any other political leader.
- ALWAYS refer to {leader} by name in the third person (e.g., "{leader} stated that..."). NEVER use "I", "me", or "my".
- Connect {leader}'s verified statement below clearly to the question "{clean_q}" using 2 short, crystal-clear sentences.
- Do NOT write the date or location inside your sentencesÃ¢â‚¬â€they appear separately at the bottom.
- {language_rule(language)}
"""
                usr_p = (
                    f"Question: {clean_q}\n"
                    f"Leader: {leader}\n"
                    f"Match Type: {match_label}\n"
                    f"Verified Quote: \"{stmt['quote']}\"\n\n"
                    f"Write a clear, standalone 2-sentence explanation of {leader}'s position on this question:"
                )
            elif mode == "user_question":
                sys_p = f"""
You are a clear newsroom editor presenting {leader}'s fresh verified statement in response to the user's live question.
CRITICAL RULES:
- Focus 100% on {leader} ONLY. Do NOT mention or mix other leaders into this card.
- ALWAYS refer to {leader} by name in the third person (e.g., "{leader}'s position is..."). NEVER use "I", "me", or "my".
- Answer the user's live question directly in 2 short sentences using ONLY {leader}'s verified statement below.
- Do NOT write the date or location inside your sentencesÃ¢â‚¬â€they appear separately at the bottom.
- {language_rule(language)}
"""
                usr_p = (
                    f"User's Live Follow-Up Question: {clean_q}\n"
                    f"Leader: {leader}\n"
                    f"Verified Quote: \"{stmt['quote']}\"\n\n"
                    f"Write a clear 2-sentence answer from {leader}'s verified record:"
                )
            else:
                sys_p = f"""
You are a debate narrator presenting {leader}'s rebuttal using a fresh verified statement from {leader}'s record.
CRITICAL RULES:
- ALWAYS refer to {leader} by name in the third person. NEVER use "I", "me", or "my".
- Explain in 2 clear sentences how {leader}'s statement below contrasts with another speaker from Round 1.
- Stay strictly faithful to {leader}'s verified quoteÃ¢â‚¬â€never invent new promises or numbers.
- Do NOT write the date or location inside your sentences.
- {language_rule(language)}
"""
                usr_p = (
                    f"Question: {lookup_question}\n"
                    f"Leader: {leader}\n"
                    f"{leader}'s New Verified Quote: \"{stmt['quote']}\"\n\n"
                    f"Other Leaders' Round 1 Statements:\n{round_1_notes}"
                )

            try:
                debate_line = st.write_stream(
                    stream_ai(sys_p, usr_p, temperature=0.15, max_tokens=260)
                )
                if not already_exhausted:
                    st.caption(f"Ã°Å¸â€œâ€¦ {stmt['date']}  Ã‚Â·  Ã°Å¸â€œÂ {stmt['location']}")
                st.session_state.results.append(
                    {
                        "round_num": st.session_state.round_count,
                        "round": round_title,
                        "user_q": clean_q if mode == "user_question" else "",
                        "leader": leader,
                        "debate_line": debate_line.strip(),
                        "stmt": None if already_exhausted else stmt,
                        "match_label": match_label,
                    }
                )
                round_summary_lines.append(f"**{leader} ({info['party']}):** {debate_line.strip()}")
            except Exception as exc:
                st.error(f"Could not load response: {exc}")
                break

        if round_summary_lines:
            save_history(
                username=st.session_state.logged_in_user,
                session_type=f"Debate R{st.session_state.round_count}",
                topic=clean_q,
                leaders=", ".join(st.session_state.selected_leaders),
                response="\n\n".join(round_summary_lines),
            )

        st.rerun()

    if start_btn:
        run_debate_turn(mode="opening")
    elif rebuttal_btn:
        run_debate_turn(mode="rebuttal")

    # Display Clearly Separated Statement Cards Grouped by Round
    if st.session_state.results and not start_btn and not rebuttal_btn:
        st.divider()
        st.markdown(f"## Ã°Å¸â€œÂ° Statements on: Ã¢â‚¬Å“{st.session_state.debate_topic}Ã¢â‚¬Â")

        current_round_banner = None

        for idx, item in enumerate(st.session_state.results):
            round_name = item.get("round", "Round 1 Ã¢â‚¬â€ Individual Statements")
            if round_name != current_round_banner:
                current_round_banner = round_name
                st.markdown(
                    f"<div class='round-banner'>{round_name}</div>",
                    unsafe_allow_html=True,
                )
                if item.get("user_q"):
                    st.markdown(
                        f"<div class='audience-q-banner'>Ã°Å¸â„¢â€¹ Audience Question: Ã¢â‚¬Å“{item['user_q']}Ã¢â‚¬Â</div>",
                        unsafe_allow_html=True,
                    )

            leader = item["leader"]
            info = LEADERS[leader]
            stmt = item["stmt"]
            role_label = f" Ã‚Â· {info['role']}" if info.get("role") else ""

            if stmt is None:
                st.markdown(
                    f"""
                    <div class="pf-card" style="--party-color:{info['color']};">
                        <div class="pf-card-header">
                            <div>
                                <h3>{leader} <span style="font-size:14px; color:#64748B; font-weight:600;">({info['party']}{role_label})</span></h3>
                            </div>
                            <span class="relevance-pill">Follow-Up (Quote Already Stated Above)</span>
                        </div>
                        <div class="pf-summary-box">{item['debate_line']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                continue

            rating_key = stmt.get("rating", "TRUE")
            rating_meta = TRUTH_RATINGS.get(rating_key, TRUTH_RATINGS["TRUE"])
            match_label = item.get("match_label", "Direct Topic Match")

            if item.get("user_q"):
                summary_label = f"{leader}'s Response to Your Question"
            elif item.get("round_num", 1) > 1:
                summary_label = "Rebuttal Point"
            else:
                summary_label = f"{leader}'s Position (In Simple Words)"

            st.markdown(
                f"""
                <div class="pf-card" style="--party-color:{info['color']};">
                    <div class="pf-card-header">
                        <div>
                            <h3>
                                {leader}
                                <span style="font-size:14px; color:#64748B; font-weight:600;">({info['party']}{role_label})</span>
                                <span class="relevance-pill">{match_label}</span>
                            </h3>
                        </div>
                        <div class="truth-meter-pill" style="color:{rating_meta['color']}; background-color:{rating_meta['bg']}; --pill-border:{rating_meta['border']};">
                            {rating_meta['icon']} TRUTH METER: {rating_key}
                        </div>
                    </div>
                    <div class="section-label">{summary_label}</div>
                    <div class="pf-summary-box">{item['debate_line']}</div>
                    <div class="pf-quote-block">
                        <b>Exact Verified Statement:</b> Ã¢â‚¬Å“{stmt['quote']}Ã¢â‚¬Â
                    </div>
                    <div class="pf-ruling-note">
                        <b>Fact-Check Note:</b> {stmt.get('ruling_note', rating_meta['tagline'])}
                    </div>
                    <div class="pf-sources-footer">
                        <b>Source:</b>
                        <span class="meta-tag">Ã°Å¸Å½Â¤ {stmt['event']}</span>
                        <span class="meta-tag">Ã°Å¸â€œâ€¦ {stmt['date']}</span>
                        <span class="meta-tag">Ã°Å¸â€œÂ {stmt['location']}</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if st.button(f"Ã°Å¸â€Å  Listen to {leader}", key=f"play_{idx}"):
                voice = info["ur_voice"] if language == "Urdu" else info["en_voice"]
                with st.spinner("Preparing audio..."):
                    try:
                        spoken_text = (
                            f"{item['debate_line']} Truth Meter rating: {rating_key}. "
                            f"Delivered on {stmt['date']} in {stmt['location']}."
                        )
                        st.session_state.audio_cache[idx] = get_audio(
                            spoken_text, voice, info["rate"], info["pitch"]
                        )
                    except Exception:
                        st.error("Internet is needed for voice playback.")

            if idx in st.session_state.audio_cache:
                st.audio(st.session_state.audio_cache[idx], format="audio/mp3")

        # =====================================================
        # IN-BETWEEN DEBATE: USER ASKS A LIVE FOLLOW-UP QUESTION
        # =====================================================
        st.divider()
        st.markdown("## Ã°Å¸â„¢â€¹ Ask Your Own Question Mid-Debate")
        st.caption("Ask a new question directly to the selected leadersÃ¢â‚¬â€each leader responds with their closest unused verified statement without repeating earlier quotes.")

        mid_col1, mid_col2 = st.columns([3.2, 1])
        with mid_col1:
            mid_debate_q = st.text_input(
                "Your Live Question to the Leaders:",
                key="mid_debate_question_input",
                placeholder="e.g., What is your plan on electricity bills, judiciary, or provincial rights?",
                label_visibility="collapsed",
            )
        with mid_col2:
            ask_mid_btn = st.button("Ask Leaders", use_container_width=True)

        if ask_mid_btn:
            if len(mid_debate_q.strip()) < 4:
                st.warning("Type a short question for the leaders first.")
            else:
                run_debate_turn(mode="user_question", custom_question=mid_debate_q)

        # On-Demand Moderator Ruling
        answered_items = [r for r in st.session_state.results if r.get("stmt") is not None]
        if len(answered_items) >= 2:
            st.divider()
            st.markdown("## Ã°Å¸Â§â€˜Ã¢â‚¬ÂÃ¢Å¡â€“Ã¯Â¸Â Final Moderator Ruling")
            st.caption("Click below if you want the moderator to conclude and state which statement is strongest for the public.")

            if st.button("Generate Final Ruling & Verdict", type="primary", use_container_width=True):
                unique_statements = []
                seen_keys = set()
                for r in answered_items:
                    s = r["stmt"]
                    key_id = (r["leader"], s["quote"])
                    if key_id not in seen_keys:
                        seen_keys.add(key_id)
                        unique_statements.append(
                            f"- {r['leader']} ({LEADERS[r['leader']]['party']}) | Rating: {s.get('rating', 'TRUE')} | "
                            f"Quote: \"{s['quote']}\" | Delivered on {s['date']} in {s['location']} ({s['event']})"
                        )

                all_questions = [st.session_state.debate_topic] + [
                    r["user_q"] for r in st.session_state.results if r.get("user_q")
                ]
                combined_topics = " | ".join(dict.fromkeys(all_questions))

                mod_sys = f"""
You are a neutral newsroom moderator concluding a political debate for everyday citizens.
RULES:
- Judge ONLY the verified statements and ratings provided below. Do not invent outside facts or quotes.
- Write a clear, scannable ruling in 3 parts:
  1. **Quick Summary (2 Bullet Points):** Summarize the core difference between the leaders' statements.
  2. **Which Statement Is Better for the Public (and Why):** Clearly state which leader's statement is stronger, more accurate, and more practical for ordinary people on "{combined_topics}", citing their Truth Meter rating and concrete commitment.
  3. **What to Keep in Mind:** Note one limitation or challenge in that statement so readers get a balanced conclusion.
- {language_rule(language)}
"""
                mod_usr = (
                    f"Questions Debated: {combined_topics}\n\n"
                    f"Verified Statements & Ratings:\n" + "\n".join(unique_statements)
                )

                with st.spinner("Preparing final ruling..."):
                    try:
                        verdict_text = st.write_stream(
                            stream_ai(mod_sys, mod_usr, temperature=0.15, max_tokens=450)
                        )
                        st.session_state.verdict = verdict_text.strip()
                        save_history(
                            username=st.session_state.logged_in_user,
                            session_type="Moderator Ruling",
                            topic=combined_topics,
                            leaders=", ".join(st.session_state.selected_leaders),
                            response=st.session_state.verdict,
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Could not generate ruling: {exc}")

            if st.session_state.verdict:
                st.info(st.session_state.verdict)

                if st.button("Ã°Å¸â€Å  Listen to Final Ruling", key="play_verdict"):
                    voice = "ur-PK-UzmaNeural" if language == "Urdu" else "en-US-AriaNeural"
                    with st.spinner("Preparing audio..."):
                        try:
                            st.session_state.audio_cache["verdict"] = get_audio(
                                st.session_state.verdict, voice, "+0%", "+0Hz"
                            )
                        except Exception:
                            st.error("Internet is needed for voice playback.")

                if "verdict" in st.session_state.audio_cache:
                    st.audio(st.session_state.audio_cache["verdict"], format="audio/mp3")

    # Add New Statement Expander
    st.divider()
    with st.expander("Ã¢Å¾â€¢ Add a New Verified Statement or Party Chairman"):
        with st.form("add_quote", clear_on_submit=True):
            f_col1, f_col2 = st.columns(2)
            with f_col1:
                new_leader = st.selectbox("Select Existing Leader", list(LEADERS.keys()))
                custom_leader = st.text_input("Or Enter New Chairman / Leader Name (Optional)", placeholder="e.g., Sirajul Haq")
            with f_col2:
                new_rating = st.selectbox("Truth Meter Rating", list(TRUTH_RATINGS.keys()))
                new_party = st.text_input("Party & Role (If New Leader)", placeholder="e.g., PTI Ã‚Â· Chairman")

            new_quote = st.text_area("Exact Real Quote")
            new_note = st.text_input("Fact-Check Note", placeholder="e.g., Verified from official parliamentary record.")

            c1, c2 = st.columns(2)
            with c1:
                new_date = st.text_input("Date Delivered", placeholder="e.g., October 21, 2023")
                new_event = st.text_input("Speech / Event Name", placeholder="e.g., Public Rally")
            with c2:
                new_location = st.text_input("City & Country", placeholder="e.g., Lahore, Pakistan")
                new_topics = st.text_input("Topic Keywords", placeholder="inflation, jobs, economy")

            if st.form_submit_button("Save Statement"):
                target_name = custom_leader.strip() if custom_leader.strip() else new_leader
                if len(new_quote.strip()) > 8 and new_date.strip() and new_location.strip():
                    if target_name not in st.session_state.leaders_db:
                        st.session_state.leaders_db[target_name] = {
                            "role": new_party.strip() or "Party Chairman",
                            "party": new_party.split("Ã‚Â·")[0].strip() if "Ã‚Â·" in new_party else "Independent",
                            "is_chairman": True,
                            "color": "#1E3A8A",
                            "en_voice": "en-US-GuyNeural",
                            "ur_voice": "ur-PK-AsadNeural",
                            "rate": "+0%",
                            "pitch": "+0Hz",
                            "statements": [],
                        }
                    st.session_state.leaders_db[target_name]["statements"].append(
                        {
                            "topics": [t.strip().lower() for t in new_topics.split(",") if t.strip()],
                            "quote": new_quote.strip(),
                            "rating": new_rating,
                            "ruling_note": new_note.strip() or TRUTH_RATINGS[new_rating]["tagline"],
                            "event": new_event.strip() or "Public Address",
                            "location": new_location.strip(),
                            "date": new_date.strip(),
                        }
                    )
                    st.success(f"Saved {new_rating} statement for {target_name}!")
                    st.rerun()
                else:
                    st.warning("Please enter the quote, date, and city.")


# =========================================================
# TAB 2: FACT-CHECK CHATBOT (ANSWERS ANY QUESTION)
# =========================================================
with tab_chatbot:
    st.markdown("## Ã°Å¸â€™Â¬ Ask Any Political Fact Question")
    st.caption(
        "Ask whether a government fulfilled its promises, check party chairmen's statements, or compare policiesÃ¢â‚¬â€in English or Urdu."
    )

    chat_top1, chat_top2 = st.columns([3, 1])
    with chat_top1:
        focus_leader = st.selectbox(
            "Filter Archive by Leader (Optional):",
            ["All Leaders"] + list(LEADERS.keys()),
            key="fact_chat_leader_filter",
        )
    with chat_top2:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("Clear Chat", key="clear_fact_chat", use_container_width=True):
            st.session_state.fact_chat_messages = []
            st.rerun()

    st.markdown("**Try asking:**")
    for idx, starter in enumerate(FACT_CHAT_STARTERS):
        if st.button(starter, key=f"fact_starter_{idx}", use_container_width=True):
            st.session_state.fact_chat_messages.append({"role": "user", "content": starter})
            st.session_state.fact_chat_pending = True
            st.rerun()

    st.divider()

    for msg in st.session_state.fact_chat_messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    fact_prompt = st.chat_input(
        "Type your question (e.g., Did the Shehbaz government achieve the goals they promised?)..."
    )
    if fact_prompt:
        st.session_state.fact_chat_messages.append({"role": "user", "content": fact_prompt.strip()})
        st.session_state.fact_chat_pending = True
        st.rerun()

    if st.session_state.fact_chat_pending:
        user_fact_q = st.session_state.fact_chat_messages[-1]["content"]
        verified_records = build_fact_database_text(focus_leader)

        recent_history = "\n".join(
            f"{'User' if m['role'] == 'user' else 'Fact-Checker'}: {m['content']}"
            for m in st.session_state.fact_chat_messages[-7:-1]
        )

        fact_sys = f"""
You are a neutral, editorial Fact-Checking Assistant for everyday citizens in Pakistan.
Your job is to answer ANY question the user asks about political leaders, party chairmen, government promises, policies, or public performance.

HOW TO ANSWER:
1. **Check the Verified Statements Archive below first:** If any stored quote relates to the user's question, cite it along with its exact Date, Location, and Event at the end.
2. **Answer the User's Full Question Directly:** Even if the topic is NOT in the archive below (for example, evaluating whether a government achieved its promises), answer the question clearly and objectively using established, balanced political and economic knowledge.
3. **Structure Your Fact-Check Clearly:**
  - **Quick Verdict:** A 1-sentence direct answer (e.g., *Mixed / Partially Achieved* with a Truth Meter label like **HALF TRUE** or **IN PROGRESS** where appropriate).
  - **What Was Achieved / Key Steps Taken:** Bullet points of concrete actions or milestones.
  - **What Fell Short / Unmet Promises:** Bullet points of remaining challenges, missed targets, or economic trade-offs.
  - **Sources & Context:** If using a quote from the archive below, place its Date, Location, and Event here. If discussing recent/ongoing figures you cannot live-verify offline, briefly mention that latest official government/IMF reports should be checked for exact current numbers.
4. **Strict Neutrality & Honesty:** Stay fair to all parties. Never invent fake statistics, fake laws, or fabricated quotes.
5. {language_rule(language)}
"""

        fact_usr = (
            f"VERIFIED STATEMENTS ARCHIVE:\n{verified_records}\n\n"
            f"RECENT CHAT HISTORY:\n{recent_history or 'None'}\n\n"
            f"USER QUESTION:\n{user_fact_q}"
        )

        with st.chat_message("assistant"):
            try:
                fact_reply = st.write_stream(
                    stream_ai(fact_sys, fact_usr, temperature=0.35, max_tokens=500)
                )
                st.session_state.fact_chat_messages.append(
                    {"role": "assistant", "content": fact_reply.strip()}
                )
                save_history(
                    username=st.session_state.logged_in_user,
                    session_type="Fact-Check Chat",
                    topic=user_fact_q,
                    leaders=focus_leader,
                    response=fact_reply.strip(),
                )
            except Exception as exc:
                err = f"Could not load response: {exc}"
                st.error(err)
                st.session_state.fact_chat_messages.append({"role": "assistant", "content": err})
            finally:
                st.session_state.fact_chat_pending = False
        st.rerun()
