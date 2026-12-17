import difflib
import html
import json
import os
import random
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SOURCES_FILE = ROOT / "sources.json"
JOBS_FILE = ROOT / "jobs.json"
DUPLICATE_AUDIT_FILE = ROOT / "duplicate_audit.json"
COMPANY_MASTER_FILE = ROOT / "company_master.json"
DUPLICATE_SIMILARITY_THRESHOLD = 0.92
REQUEST_TIMEOUT_SECONDS = 30
USER_AGENT = "JobRadarIndia/2.0 (+https://vanshrajput578.github.io/jobradar-india/)"


INDIA_KEYWORDS = [
    "india", "bharat", "andhra pradesh", "arunachal pradesh",
    "assam", "bihar", "chhattisgarh", "goa", "gujarat", "haryana",
    "himachal pradesh", "jharkhand", "karnataka", "kerala",
    "madhya pradesh", "maharashtra", "manipur", "meghalaya",
    "mizoram", "nagaland", "odisha", "orissa", "punjab", "rajasthan",
    "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh",
    "uttarakhand", "west bengal", "new delhi", "delhi", "jammu",
    "kashmir", "ladakh", "chandigarh", "puducherry", "pondicherry",
    "bengaluru", "bangalore", "mumbai", "bombay", "pune", "hyderabad",
    "chennai", "madras", "kolkata", "calcutta", "noida", "gurugram",
    "gurgaon", "ghaziabad", "meerut", "lucknow", "kanpur", "agra",
    "varanasi", "prayagraj", "allahabad", "jaipur", "ahmedabad", "surat",
    "vadodara", "baroda", "indore", "bhopal", "nagpur", "nashik",
    "kochi", "cochin", "thiruvananthapuram", "trivandrum", "coimbatore",
    "mysuru", "mysore", "mangalore", "mangaluru", "visakhapatnam", "vizag",
    "faridabad", "greater noida", "dehradun", "patna", "ranchi",
    "bhubaneswar", "ludhiana", "amritsar", "jodhpur", "udaipur", "raipur",
    "guwahati", "siliguri", "jamshedpur"
]

# Short aliases are matched as complete tokens only, never as substrings.
GLOBAL_COUNTRIES = [
    "united states", "united states of america", "usa", "u.s.a.", "us",
    "u.s.", "united kingdom", "uk", "u.k.", "canada", "australia",
    "new zealand", "singapore", "malaysia", "indonesia", "philippines",
    "thailand", "vietnam", "japan", "south korea", "republic of korea",
    "china", "hong kong", "taiwan", "germany", "france", "italy", "spain",
    "portugal", "netherlands", "the netherlands", "belgium", "switzerland",
    "sweden", "norway", "denmark", "finland", "ireland", "poland", "austria",
    "greece", "romania", "czech republic", "czechia", "hungary", "ukraine",
    "turkey", "türkiye", "united arab emirates", "uae", "saudi arabia",
    "qatar", "kuwait", "bahrain", "oman", "israel", "south africa", "nigeria",
    "kenya", "egypt", "morocco", "ghana", "brazil", "mexico", "argentina",
    "chile", "colombia", "peru", "costa rica", "panama", "bangladesh",
    "pakistan", "sri lanka", "nepal", "bhutan", "maldives", "russia",
    "iceland", "luxembourg", "estonia", "latvia", "lithuania", "slovakia",
    "slovenia", "croatia", "serbia", "bulgaria", "cyprus", "malta", "georgia",
    "armenia", "azerbaijan", "kazakhstan", "uzbekistan", "mongolia", "cambodia",
    "laos", "myanmar", "ethiopia", "tanzania", "uganda", "senegal", "tunisia",
    "algeria", "uruguay", "ecuador", "venezuela", "jamaica", "dominican republic"
]

REMOTE_KEYWORDS = [
    "remote", "work from anywhere", "anywhere", "distributed", "home based",
    "home-based", "work from home", "wfh"
]
HYBRID_KEYWORDS = ["hybrid", "partly remote", "partially remote"]
ONSITE_KEYWORDS = ["on-site", "onsite", "on site", "in-office", "in office"]


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def read_json(path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def atomic_write_json(path, data):
    """Write JSON to a temporary file, then replace the destination atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=str(path.parent),
            prefix=path.name + ".", suffix=".tmp", delete=False
        ) as file:
            temp_path = Path(file.name)
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, path)
    except Exception:
        if temp_path and temp_path.exists():
            temp_path.unlink()
        raise


def normalize_location_text(value):
    value = html.unescape(str(value or "")).lower()
    value = value.replace("&", " and ")
    value = re.sub(r"[\u2010-\u2015]", "-", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def contains_keyword(text, keywords):
    """Match aliases on token boundaries so e.g. 'us' cannot match inside a word."""
    text = normalize_location_text(text)
    for keyword in keywords:
        keyword = normalize_location_text(keyword)
        pattern = r"(?<![a-z])" + re.escape(keyword) + r"(?![a-z])"
        if re.search(pattern, text):
            return True
    return False


def detect_work_mode(location):
    """Detect work arrangement, preferring explicit Hybrid over Remote."""
    text = normalize_location_text(location)
    has_hybrid = contains_keyword(text, HYBRID_KEYWORDS)
    has_remote = contains_keyword(text, REMOTE_KEYWORDS)
    has_onsite = contains_keyword(text, ONSITE_KEYWORDS)

    if has_hybrid or (has_remote and has_onsite):
        return "Hybrid"
    if has_remote:
        return "Remote"
    if has_onsite:
        return "On-site"
    return "Not specified"


INDIA_STATE_ALIASES = {
    "Andhra Pradesh": ["andhra pradesh"],
    "Arunachal Pradesh": ["arunachal pradesh"],
    "Assam": ["assam"],
    "Bihar": ["bihar"],
    "Chhattisgarh": ["chhattisgarh", "chattisgarh"],
    "Goa": ["goa"],
    "Gujarat": ["gujarat"],
    "Haryana": ["haryana"],
    "Himachal Pradesh": ["himachal pradesh"],
    "Jharkhand": ["jharkhand"],
    "Karnataka": ["karnataka"],
    "Kerala": ["kerala"],
    "Madhya Pradesh": ["madhya pradesh"],
    "Maharashtra": ["maharashtra"],
    "Manipur": ["manipur"],
    "Meghalaya": ["meghalaya"],
    "Mizoram": ["mizoram"],
    "Nagaland": ["nagaland"],
    "Odisha": ["odisha", "orissa"],
    "Punjab": ["punjab"],
    "Rajasthan": ["rajasthan"],
    "Sikkim": ["sikkim"],
    "Tamil Nadu": ["tamil nadu"],
    "Telangana": ["telangana"],
    "Tripura": ["tripura"],
    "Uttar Pradesh": ["uttar pradesh", "up"],
    "Uttarakhand": ["uttarakhand", "uttaranchal"],
    "West Bengal": ["west bengal"],
    "Andaman and Nicobar Islands": ["andaman and nicobar", "andaman & nicobar"],
    "Chandigarh": ["chandigarh"],
    "Dadra and Nagar Haveli and Daman and Diu": ["dadra and nagar haveli", "daman and diu"],
    "Delhi": ["new delhi", "delhi", "nct of delhi"],
    "Jammu and Kashmir": ["jammu and kashmir", "j&k", "jammu kashmir"],
    "Ladakh": ["ladakh"],
    "Lakshadweep": ["lakshadweep"],
    "Puducherry": ["puducherry", "pondicherry"],
}

INDIA_CITY_STATE = {
    "bengaluru": ("Bengaluru", "Karnataka"), "bangalore": ("Bengaluru", "Karnataka"),
    "mysuru": ("Mysuru", "Karnataka"), "mysore": ("Mysuru", "Karnataka"),
    "mangaluru": ("Mangaluru", "Karnataka"), "mangalore": ("Mangaluru", "Karnataka"),
    "hubli": ("Hubballi", "Karnataka"), "hubballi": ("Hubballi", "Karnataka"),
    "belgaum": ("Belagavi", "Karnataka"), "belagavi": ("Belagavi", "Karnataka"),
    "mumbai": ("Mumbai", "Maharashtra"), "bombay": ("Mumbai", "Maharashtra"),
    "pune": ("Pune", "Maharashtra"), "nagpur": ("Nagpur", "Maharashtra"),
    "nashik": ("Nashik", "Maharashtra"), "thane": ("Thane", "Maharashtra"),
    "aurangabad": ("Chhatrapati Sambhajinagar", "Maharashtra"),
    "hyderabad": ("Hyderabad", "Telangana"), "warangal": ("Warangal", "Telangana"),
    "chennai": ("Chennai", "Tamil Nadu"), "madras": ("Chennai", "Tamil Nadu"),
    "coimbatore": ("Coimbatore", "Tamil Nadu"), "madurai": ("Madurai", "Tamil Nadu"),
    "tiruchirappalli": ("Tiruchirappalli", "Tamil Nadu"), "trichy": ("Tiruchirappalli", "Tamil Nadu"),
    "salem": ("Salem", "Tamil Nadu"), "kochi": ("Kochi", "Kerala"),
    "cochin": ("Kochi", "Kerala"), "thiruvananthapuram": ("Thiruvananthapuram", "Kerala"),
    "trivandrum": ("Thiruvananthapuram", "Kerala"), "kozhikode": ("Kozhikode", "Kerala"),
    "calicut": ("Kozhikode", "Kerala"), "thrissur": ("Thrissur", "Kerala"),
    "ahmedabad": ("Ahmedabad", "Gujarat"), "surat": ("Surat", "Gujarat"),
    "vadodara": ("Vadodara", "Gujarat"), "baroda": ("Vadodara", "Gujarat"),
    "rajkot": ("Rajkot", "Gujarat"), "gandhinagar": ("Gandhinagar", "Gujarat"),
    "jaipur": ("Jaipur", "Rajasthan"), "jodhpur": ("Jodhpur", "Rajasthan"),
    "udaipur": ("Udaipur", "Rajasthan"), "kota": ("Kota", "Rajasthan"),
    "lucknow": ("Lucknow", "Uttar Pradesh"), "kanpur": ("Kanpur", "Uttar Pradesh"),
    "noida": ("Noida", "Uttar Pradesh"), "greater noida": ("Greater Noida", "Uttar Pradesh"),
    "ghaziabad": ("Ghaziabad", "Uttar Pradesh"), "meerut": ("Meerut", "Uttar Pradesh"),
    "agra": ("Agra", "Uttar Pradesh"), "varanasi": ("Varanasi", "Uttar Pradesh"),
    "prayagraj": ("Prayagraj", "Uttar Pradesh"), "allahabad": ("Prayagraj", "Uttar Pradesh"),
    "gorakhpur": ("Gorakhpur", "Uttar Pradesh"), "bareilly": ("Bareilly", "Uttar Pradesh"),
    "gurugram": ("Gurugram", "Haryana"), "gurgaon": ("Gurugram", "Haryana"),
    "faridabad": ("Faridabad", "Haryana"), "panipat": ("Panipat", "Haryana"),
    "new delhi": ("New Delhi", "Delhi"), "delhi": ("Delhi", "Delhi"),
    "kolkata": ("Kolkata", "West Bengal"), "calcutta": ("Kolkata", "West Bengal"),
    "siliguri": ("Siliguri", "West Bengal"), "durgapur": ("Durgapur", "West Bengal"),
    "bhubaneswar": ("Bhubaneswar", "Odisha"), "cuttack": ("Cuttack", "Odisha"),
    "patna": ("Patna", "Bihar"), "gaya": ("Gaya", "Bihar"),
    "ranchi": ("Ranchi", "Jharkhand"), "jamshedpur": ("Jamshedpur", "Jharkhand"),
    "bhopal": ("Bhopal", "Madhya Pradesh"), "indore": ("Indore", "Madhya Pradesh"),
    "gwalior": ("Gwalior", "Madhya Pradesh"), "jabalpur": ("Jabalpur", "Madhya Pradesh"),
    "raipur": ("Raipur", "Chhattisgarh"), "bilaspur": ("Bilaspur", "Chhattisgarh"),
    "dehradun": ("Dehradun", "Uttarakhand"), "haridwar": ("Haridwar", "Uttarakhand"),
    "chandigarh": ("Chandigarh", "Chandigarh"), "ludhiana": ("Ludhiana", "Punjab"),
    "amritsar": ("Amritsar", "Punjab"), "jalandhar": ("Jalandhar", "Punjab"),
    "guwahati": ("Guwahati", "Assam"), "shillong": ("Shillong", "Meghalaya"),
    "imphal": ("Imphal", "Manipur"), "aizawl": ("Aizawl", "Mizoram"),
    "kohima": ("Kohima", "Nagaland"), "gangtok": ("Gangtok", "Sikkim"),
    "agartala": ("Agartala", "Tripura"), "itanagar": ("Itanagar", "Arunachal Pradesh"),
    "visakhapatnam": ("Visakhapatnam", "Andhra Pradesh"), "vizag": ("Visakhapatnam", "Andhra Pradesh"),
    "vijayawada": ("Vijayawada", "Andhra Pradesh"), "tirupati": ("Tirupati", "Andhra Pradesh"),
    "amaravati": ("Amaravati", "Andhra Pradesh"), "mysore": ("Mysuru", "Karnataka"),
}

COUNTRY_ALIASES = {
    "United States": ["united states", "united states of america", "usa", "u.s.a.", "us", "u.s."],
    "United Kingdom": ["united kingdom", "uk", "u.k."],
    "United Arab Emirates": ["united arab emirates", "uae"],
    "Netherlands": ["netherlands", "the netherlands"],
    "South Korea": ["south korea", "republic of korea"],
    "Türkiye": ["turkey", "türkiye"],
    "Czechia": ["czechia", "czech republic"],
    "India": ["india", "bharat"],
}
for _country in GLOBAL_COUNTRIES:
    if _country not in {alias for values in COUNTRY_ALIASES.values() for alias in values}:
        COUNTRY_ALIASES[_country.title()] = [_country]

def _find_alias(text, aliases):
    for alias in sorted(aliases, key=len, reverse=True):
        if contains_keyword(text, [alias]):
            return alias
    return None


FOREIGN_CITY_COUNTRY = {
    "london": "United Kingdom", "manchester": "United Kingdom",
    "edinburgh": "United Kingdom", "dublin": "Ireland",
    "malmö": "Sweden", "malmo": "Sweden", "stockholm": "Sweden",
    "berlin": "Germany", "munich": "Germany", "paris": "France",
    "amsterdam": "Netherlands", "madrid": "Spain", "barcelona": "Spain",
    "warsaw": "Poland", "krakow": "Poland", "prague": "Czechia",
    "banja luka": "Bosnia and Herzegovina", "sarajevo": "Bosnia and Herzegovina",
    "new york": "United States", "washington, d.c.": "United States",
    "washington dc": "United States", "chicago": "United States",
    "austin": "United States", "dallas": "United States",
    "san francisco": "United States", "san mateo": "United States",
    "seattle": "United States", "boston": "United States",
    "denver": "United States", "atlanta": "United States",
    "los angeles": "United States", "san jose": "United States",
    "toronto": "Canada", "vancouver": "Canada", "montreal": "Canada",
    "sydney": "Australia", "melbourne": "Australia",
    "singapore": "Singapore", "tokyo": "Japan", "seoul": "South Korea",
    "bangkok": "Thailand", "kuala lumpur": "Malaysia",
    "dubai": "United Arab Emirates", "abu dhabi": "United Arab Emirates",
    "riyadh": "Saudi Arabia", "ksa": "Saudi Arabia",
    "emea": "EMEA", "north america": "North America",
}

def detect_location_details(location):
    """Return conservative structured location fields without guessing ambiguous places."""
    text = normalize_location_text(location)
    work_mode = detect_work_mode(text)
    result = {
        "region": "Unspecified",
        "work_mode": work_mode,
        "country": None,
        "state": None,
        "city": None,
        "location_confidence": "low",
    }
    if not text or text in {"not specified", "unknown", "n/a", "none", "null"}:
        result["work_mode"] = "Not specified"
        return result

    city_matches = [
        (alias, canonical, state)
        for alias, (canonical, state) in INDIA_CITY_STATE.items()
        if contains_keyword(text, [alias])
    ]
    if city_matches:
        alias, city, state = sorted(city_matches, key=lambda item: len(item[0]), reverse=True)[0]
        result.update(country="India", state=state, city=city, location_confidence="high")

    state_aliases = {
        alias: state
        for state, aliases in INDIA_STATE_ALIASES.items()
        for alias in aliases
    }
    state_match = _find_alias(text, state_aliases.keys())
    if state_match:
        result["country"] = "India"
        result["state"] = state_aliases[state_match]
        result["location_confidence"] = "high"

    country_match = None
    for canonical, aliases in COUNTRY_ALIASES.items():
        if _find_alias(text, aliases):
            country_match = canonical
            break
    if country_match:
        result["country"] = country_match
        result["location_confidence"] = "high"

    # Multi-location postings that explicitly include India are open to
    # India even when other countries are listed first
    # (e.g. "Remote, Canada; Remote, India; Remote, United States").
    if contains_keyword(text, ["india", "bharat"]):
        result["country"] = "India"
        result["location_confidence"] = "high"

    # Well-known foreign cities/regions without an explicit country still
    # identify a non-India hiring location.
    if result["country"] is None:
        for alias, country in FOREIGN_CITY_COUNTRY.items():
            if contains_keyword(text, [alias]):
                result["country"] = country
                result["location_confidence"] = "high"
                break

    if result["country"] == "India":
        result["region"] = "India"
    elif result["country"]:
        result["region"] = "Global"
    elif work_mode == "Remote":
        result["region"] = "Remote"
        result["location_confidence"] = "medium"

    # An explicit country/state/city wins over remote wording for region.
    if result["country"] is None and result["state"] is None and result["city"] is None:
        if contains_keyword(text, INDIA_KEYWORDS):
            result["country"] = "India"
            result["region"] = "India"
            result["location_confidence"] = "medium"
        elif contains_keyword(text, GLOBAL_COUNTRIES):
            result["region"] = "Global"
            result["location_confidence"] = "medium"

    return result

def classify_india_eligibility(location, description, location_details=None):
    """Classify whether a posting is open to India using explicit evidence only.

    A foreign location is treated as restricted to that location. Generic Remote
    or Global labels never imply worldwide hiring or India eligibility.
    """
    details = location_details or detect_location_details(location)
    description_text = normalize_location_text(
        re.sub(r"<[^>]+>", " ", html.unescape(str(description or "")))
    )

    if details.get("country") == "India":
        return {
            "india_eligibility": "eligible",
            "india_eligibility_reason": "The job location explicitly identifies India.",
            "india_eligibility_confidence": "high",
        }

    # Explicit exclusion or a clear country-specific location restriction.
    exclusion_patterns = [
        r"\bnot (?:open|available) to (?:candidates|applicants|employees) in india\b",
        r"\b(india|indian residents) (?:is|are) not eligible\b",
        r"\bcannot hire (?:in|from) india\b",
        r"\bno hiring in india\b",
        r"\bmust be (?:based|located|resident) in (?:the )?(?:united states|u\.s\.|usa|canada|united kingdom|uk|australia)\b",
        r"\bonly (?:open|available) to (?:candidates|applicants|residents) in\b",
    ]
    if any(re.search(pattern, description_text) for pattern in exclusion_patterns):
        return {
            "india_eligibility": "not_eligible",
            "india_eligibility_reason": "The job description contains an explicit country restriction that excludes or limits applicants outside the listed location.",
            "india_eligibility_confidence": "high",
        }

    if details.get("country") and details.get("country") != "India":
        country = details["country"]
        return {
            "india_eligibility": "not_eligible",
            "india_eligibility_reason": f"The listed job location is {country}; the posting does not identify India as an eligible hiring location.",
            "india_eligibility_confidence": "high",
        }

    # Recognize India only when it appears in an eligibility/location context,
    # not when it is merely mentioned in company boilerplate.
    india_allowed_patterns = [
        r"\b(?:remote|work(?:ing)? location|employment location|hiring location|eligible locations?|locations? available)\s*[:\-]?\s*(?:in\s+)?india\b",
        r"\bindia\s+(?:is|are)\s+(?:an?\s+)?(?:eligible|approved|supported)\s+(?:country|location)\b",
        r"\b(?:hire|hiring|employ|employment)\s+(?:in|from)\s+india\b",
        r"\b(?:open|available) to (?:applicants|candidates|employees) in india\b",
        r"\bcountries?\s*(?:include|:).*\bindia\b",
    ]
    if any(re.search(pattern, description_text) for pattern in india_allowed_patterns):
        return {
            "india_eligibility": "eligible",
            "india_eligibility_reason": "The job description explicitly lists India in its hiring or eligible-location information.",
            "india_eligibility_confidence": "high",
        }

    return {
        "india_eligibility": "unclear",
        "india_eligibility_reason": "The posting does not provide enough explicit location or hiring-country information to confirm India eligibility.",
        "india_eligibility_confidence": "low",
    }


def detect_location(location):
    """Backward-compatible region/work-mode detector."""
    details = detect_location_details(location)
    return details["region"], details["work_mode"]


def classify(title, departments):
    """Real role categories from title/department wording only."""
    title = str(title or "")
    if isinstance(departments, str):
        departments = [departments]
    text = (title + " " + " ".join(str(item) for item in departments)).lower()

    def has(*words):
        return any(re.search(r"\b" + re.escape(word) + r"\b", text) for word in words)

    # Word boundaries prevent titles such as "Internal Auditor" becoming internships.
    if has("intern", "internship"):
        return "Internships"
    if has("legal", "counsel", "attorney", "paralegal", "compliance officer"):
        return "Legal"
    if has("recruiter", "recruiting", "talent acquisition", "human resources",
           "people partner", "hrbp", "hr"):
        return "People & HR"
    if has("sales", "account executive", "account manager", "business development",
           "revenue", "quota"):
        return "Sales"
    if has("marketing", "growth", "brand", "content", "seo", "demand generation",
           "communications", "social media"):
        return "Marketing"
    if has("product manager", "product management", "product owner",
           "program manager", "project manager"):
        return "Product"
    if has("designer", "design", "ux", "ui", "user experience", "visual"):
        return "Design"
    if has("customer support", "customer success", "support engineer",
           "technical support", "help desk", "customer experience"):
        return "Customer Support"
    if has("finance", "accountant", "accounting", "treasury", "investment",
           "payroll", "auditor", "tax"):
        return "Finance"
    if has("data analyst", "data scientist", "analytics", "business analyst",
           "machine learning", "data science"):
        return "Data"
    if has("operations", "supply chain", "logistics", "procurement",
           "business operations", "strategy and operations"):
        return "Operations"
    if has("engineer", "developer", "software", "backend", "frontend",
           "devops", "programmer", "technical", "architect", "sre",
           "quality assurance", "qa"):
        return "Engineering"
    return "Technology"

NOT_SPECIFIED = "Not specified"

_JOB_TYPE_PATTERNS = [
    ("Internship", r"\bintern(ship)?\b"),
    ("Part-time", r"\bpart[- ]time\b"),
    ("Contract", r"\b(contract|contingent|fixed[- ]term)\b"),
    ("Temporary", r"\btemporary\b"),
    ("Freelance", r"\bfreelanc(e|er|ing)\b"),
    ("Full-time", r"\bfull[- ]time\b"),
    ("Permanent", r"\bpermanent\b"),
    ("Full-time", r"\b(full[- ]time employee|fte|regular employee)\b"),
]

_METADATA_JOB_TYPE_NAMES = {
    "employment type", "job type", "position type", "worker type",
    "type of employment", "employment", "commitment", "schedule type",
    "employment category", "job category type", "type", "type", "contract type",
}
_METADATA_EXPERIENCE_NAMES = {
    "experience", "experience level", "seniority", "seniority level",
    "job level", "level", "career level", "years of experience",
    "minimum experience",
}


def _plain_text(value):
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_metadata(posting):
    """Greenhouse metadata is board-specific: [{name, value, value_type}]."""
    result = {}
    metadata = posting.get("metadata") if isinstance(posting, dict) else None
    if not isinstance(metadata, list):
        return result
    for item in metadata:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip().lower().replace("_", " ")
        if not name:
            continue
        raw = item.get("value")
        values = raw if isinstance(raw, list) else [raw]
        cleaned = [str(v).strip() for v in values
                   if v is not None and str(v).strip()
                   and str(v).strip().lower() not in ("n/a", "na", "none", "-")]
        if cleaned:
            result.setdefault(name, []).extend(cleaned)
    return result


def normalize_job_type(value):
    text = str(value or "").strip().lower()
    if not text:
        return NOT_SPECIFIED
    for label, pattern in _JOB_TYPE_PATTERNS:
        if re.search(pattern, text):
            return label
    return NOT_SPECIFIED


def extract_job_type(title, metadata, description=""):
    """Metadata first, then explicit title, then explicit description wording.

    Description boilerplate such as "benefits for full-time employees" is
    deliberately not enough: the type must describe the role itself.
    """
    for name in _METADATA_JOB_TYPE_NAMES:
        for value in (metadata or {}).get(name, []):
            found = normalize_job_type(value)
            if found != NOT_SPECIFIED:
                return found
    title_text = str(title or "").lower()
    for label, pattern in _JOB_TYPE_PATTERNS:
        if label in ("Full-time", "Permanent"):
            continue  # titles almost never state these honestly
        if re.search(pattern, title_text):
            return label
    text = _plain_text(description).lower()
    explicit = [
        ("Internship", r"\binternship\s+(position|role|opportunity|program)\b"),
        ("Part-time", r"\bpart[- ]time\s+(position|role|job|opportunity)\b"),
        ("Contract", r"\b(contract|fixed[- ]term)\s+(position|role|job|opportunity)\b"),
        ("Temporary", r"\btemporary\s+(position|role|job|opportunity)\b"),
        ("Full-time", r"\bfull[- ]time\s+(position|role|job|opportunity)\b"),
        ("Full-time", r"\bemployment type\s*[:\-]\s*full[- ]time\b"),
        ("Part-time", r"\bemployment type\s*[:\-]\s*part[- ]time\b"),
        ("Contract", r"\bemployment type\s*[:\-]\s*contract\b"),
        ("Contract", r"\bcontract[- ]to[- ]hire\b"),
        ("Contract", r"\bcontract duration\s*[:\-]"),
    ]
    for label, pattern in explicit:
        if re.search(pattern, text):
            return label
    return NOT_SPECIFIED


def _experience_from_years(text):
    text = _plain_text(text).lower()
    match = re.search(r"\b(\d{1,2})\s*[-\u2013]\s*(\d{1,2})\s*years?\b[^.]{0,40}\bexperience\b", text)
    if match:
        return f"{match.group(1)}-{match.group(2)} years"
    match = re.search(
        r"\bexperience of\s+(\d{1,2})\s*\+?\s*years?\b", text)
    if match and 0 < int(match.group(1)) <= 30:
        return f"{match.group(1)}+ years"
    match = re.search(
        r"\b(?:minimum|min\.?|at least|over)?\s*(?:of\s+)?(\d{1,2})\s*\+?\s*years?\b[^.]{0,40}\bexperience\b",
        text)
    if match and 0 < int(match.group(1)) <= 30:
        return f"{match.group(1)}+ years"
    return NOT_SPECIFIED


def _experience_from_seniority(text):
    lowered = str(text or "").lower()
    rules = [
        ("Internship", r"\bintern(ship)?\b"),
        ("Staff / Principal", r"\b(principal|distinguished|staff|fellow)\b"),
        ("Leadership", r"\b(chief|vice president|vp|director|head of|manager)\b"),
        ("Senior", r"\b(senior|sr\.)\b"),
        ("Lead", r"\blead\b"),
        ("Entry level", r"\b(junior|jr\.|graduate|trainee|fresher|entry[- ]level)\b"),
    ]
    for label, pattern in rules:
        if re.search(pattern, lowered):
            return label
    return NOT_SPECIFIED


def extract_experience(title, metadata, description=""):
    """Explicit years win; otherwise metadata/title seniority. Never guessed."""
    for name in _METADATA_EXPERIENCE_NAMES:
        for value in (metadata or {}).get(name, []):
            years = _experience_from_years(value + " experience")
            if years != NOT_SPECIFIED:
                return years
            level = _experience_from_seniority(value)
            if level != NOT_SPECIFIED:
                return level
            if re.search(r"\b(mid|intermediate)\b", value.lower()):
                return "Mid level"
    years = _experience_from_years(description)
    if years != NOT_SPECIFIED:
        return years
    return _experience_from_seniority(title)


def detect_work_mode_from_text(description, metadata=None):
    """Explicit hybrid/on-site/remote wording about the role itself.

    Boilerplate such as "hybrid cloud" or "remote sensing" never qualifies:
    the mode must describe how this job is worked.
    """
    for name, values in (metadata or {}).items():
        if "working model" in name or "work model" in name or "workplace" in name:
            for value in values:
                lowered = value.lower()
                if "hybrid" in lowered:
                    return "Hybrid"
                if "remote" in lowered:
                    return "Remote"
                if "office" in lowered or "on-site" in lowered or "onsite" in lowered:
                    return "On-site"
    text = _plain_text(description).lower()
    hybrid_patterns = [
        r"\bhybrid\s+(role|position|job|work|working|model|schedule|arrangement|basis)\b",
        r"\bworking model\s*[:\-]?\s*hybrid\b",
        r"\bwork(?:ing)?\s+(?:in a\s+)?hybrid\b",
        r"\b\d\s*(?:-|to)\s*\d\s*days?\s+(?:a week\s+)?(?:in|at)\s+(?:the\s+)?office\b",
        r"\b\d\s*days?\s+(?:a week\s+)?(?:in|at)\s+(?:the\s+)?office\b[^.]{0,60}\b(?:remote|work from home|wfh)\b",
        r"\b(?:remote|work from home|wfh)\b[^.]{0,60}\b\d\s*days?\s+(?:a week\s+)?(?:in|at)\s+(?:the\s+)?office\b",
    ]
    if any(re.search(pattern, text) for pattern in hybrid_patterns):
        return "Hybrid"
    onsite_patterns = [
        r"\bon[- ]site\s+(role|position|job|work|basis)\b",
        r"\bwork(?:ing)?\s+from\s+(?:the|our)\s+office\b",
        r"\bin[- ]office\s+(role|position|job)\b",
        r"\bworking model\s*[:\-]?\s*(?:on[- ]site|in[- ]office)\b",
        r"\bthis (?:role|position) is (?:fully\s+)?on[- ]site\b",
    ]
    if any(re.search(pattern, text) for pattern in onsite_patterns):
        return "On-site"
    remote_patterns = [
        r"\bfully remote\s+(role|position|job|work)\b",
        r"\bremote[- ]first\s+(role|position|job|company|team)\b",
        r"\bthis (?:role|position) is (?:fully\s+)?remote\b",
        r"\bworking model\s*[:\-]?\s*remote\b",
    ]
    if any(re.search(pattern, text) for pattern in remote_patterns):
        return "Remote"
    return NOT_SPECIFIED


def load_company_industries():
    """company_id -> first curated category from company_master.json."""
    data = read_json(COMPANY_MASTER_FILE, {})
    industries = {}
    if isinstance(data, dict):
        for company in data.get("companies", []):
            if not isinstance(company, dict):
                continue
            categories = [str(c).strip() for c in company.get("categories", [])
                          if str(c).strip()]
            company_id = str(company.get("company_id") or "").strip()
            if company_id and categories:
                industries[company_id] = categories[0]
    return industries


def enrich_job_fields(job, industry=""):
    """Backfill missing type/experience/industry from real job content only."""
    if not isinstance(job, dict):
        return job
    title = job.get("title") or ""
    description = job.get("description") or ""
    if str(job.get("job_type") or NOT_SPECIFIED) == NOT_SPECIFIED:
        job["job_type"] = extract_job_type(title, {}, description)
    if str(job.get("experience") or NOT_SPECIFIED) == NOT_SPECIFIED:
        job["experience"] = extract_experience(title, {}, description)
    if industry and str(job.get("industry") or NOT_SPECIFIED) == NOT_SPECIFIED:
        job["industry"] = industry
    if str(job.get("work_mode") or NOT_SPECIFIED) == NOT_SPECIFIED:
        job["work_mode"] = detect_work_mode_from_text(description)
    # Reclassify with the expanded real category vocabulary.
    job["category"] = classify(title, [job.get("department") or ""])
    return job


def duplicate_group_key(job):
    """Exact same company + title + location: display-grouping key."""
    return "|".join(
        normalize_duplicate_text(job.get(field))
        for field in ("company", "title", "location")
    )


def normalize_duplicate_text(value):
    """Normalize text for comparison without changing the stored job description."""
    value = html.unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"https?://\S+", " ", value, flags=re.IGNORECASE)
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def canonicalize_application_url(value):
    """Normalize URLs while retaining parameters that may identify a job posting."""
    value = str(value or "").strip()
    if not value:
        return ""
    try:
        parts = urllib.parse.urlsplit(value)
        host = (parts.hostname or "").lower()
        if not host:
            return value.rstrip("/")
        port = parts.port
        netloc = host if port is None else f"{host}:{port}"
        path = re.sub(r"/+", "/", parts.path or "/").rstrip("/") or "/"
        tracking_names = {
            "gh_src", "source", "ref", "referrer", "fbclid", "gclid",
            "mc_cid", "mc_eid"
        }
        kept_query = []
        for key, val in urllib.parse.parse_qsl(parts.query, keep_blank_values=True):
            lowered = key.lower()
            if lowered.startswith("utm_") or lowered in tracking_names:
                continue
            kept_query.append((key, val))
        query = urllib.parse.urlencode(sorted(kept_query))
        scheme = parts.scheme.lower() or "https"
        return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))
    except (TypeError, ValueError):
        return value.rstrip("/")


def build_duplicate_audit(jobs):
    """Create review-only duplicate candidates. Never delete or merge jobs."""
    candidates = []
    seen_pairs = set()

    def add_candidate(a, b, reason, similarity=None):
        id_a = str(a.get("id", ""))
        id_b = str(b.get("id", ""))
        if not id_a or not id_b or id_a == id_b:
            return
        pair_key = tuple(sorted((id_a, id_b)))
        if pair_key in seen_pairs:
            return
        seen_pairs.add(pair_key)

        item = {
            "job_a_id": id_a,
            "job_b_id": id_b,
            "company_a": a.get("company", ""),
            "company_b": b.get("company", ""),
            "title_a": a.get("title", ""),
            "title_b": b.get("title", ""),
            "location_a": a.get("location", ""),
            "location_b": b.get("location", ""),
            "application_url_a": a.get("application_url", ""),
            "application_url_b": b.get("application_url", ""),
            "reason": reason,
            "review_required": True,
            "automatic_action": "none"
        }
        if similarity is not None:
            item["description_similarity"] = round(similarity, 4)
        candidates.append(item)

    url_groups = defaultdict(list)
    for job in jobs:
        url = canonicalize_application_url(job.get("application_url"))
        if url:
            url_groups[url].append(job)
    for grouped_jobs in url_groups.values():
        if len(grouped_jobs) > 1:
            first = grouped_jobs[0]
            for other in grouped_jobs[1:]:
                add_candidate(first, other, "same_canonical_application_url")

    identity_groups = defaultdict(list)
    for job in jobs:
        company = normalize_duplicate_text(job.get("company"))
        title = normalize_duplicate_text(job.get("title"))
        location = normalize_duplicate_text(job.get("location"))
        if company and title:
            identity_groups[(company, title, location)].append(job)

    for grouped_jobs in identity_groups.values():
        if len(grouped_jobs) < 2:
            continue
        for index, first in enumerate(grouped_jobs):
            text_a = normalize_duplicate_text(first.get("description"))
            if not text_a:
                continue
            for second in grouped_jobs[index + 1:]:
                text_b = normalize_duplicate_text(second.get("description"))
                if not text_b:
                    continue
                similarity = difflib.SequenceMatcher(
                    None, text_a, text_b, autojunk=False
                ).ratio()
                if similarity >= DUPLICATE_SIMILARITY_THRESHOLD:
                    add_candidate(
                        first, second,
                        "same_company_title_location_and_similar_description",
                        similarity
                    )

    candidates.sort(key=lambda item: (
        item.get("reason", ""),
        -item.get("description_similarity", 1.0),
        item.get("job_a_id", ""),
        item.get("job_b_id", "")
    ))

    return {
        "generated_at": now_utc(),
        "total_jobs_checked": len(jobs),
        "candidate_pairs": len(candidates),
        "description_similarity_threshold": DUPLICATE_SIMILARITY_THRESHOLD,
        "review_required": True,
        "automatic_deletion_enabled": False,
        "automatic_merge_enabled": False,
        "candidates": candidates
    }



# --- Polite HTTP: per-host pacing + 429/503 backoff -----------------------
# Workday tenants share myworkdayjobs.com infrastructure; bursting detail
# requests across 10 tenants earned HTTP 429s. Every provider request now
# goes through _request_json: same-host requests are paced with jitter and
# rate-limit responses back off honouring Retry-After.
_HOST_LAST_REQUEST = {}
_HOST_MIN_INTERVAL_SECONDS = 0.45
_MAX_REQUEST_ATTEMPTS = 4


def _retry_after_seconds(error, attempt):
    headers = getattr(error, "headers", None) or getattr(error, "hdrs", None)
    value = headers.get("Retry-After") if headers else None
    if value:
        try:
            return min(60.0, max(1.0, float(value)))
        except (TypeError, ValueError):
            pass  # HTTP-date form: fall through to exponential backoff
    return min(30.0, (2 ** attempt) + random.uniform(0, 1.0))


def _pace_host(host):
    # Workday tenants are distinct hosts but share myworkdayjobs.com
    # infrastructure and its rate limiter (GitHub Actions IPs got 429s
    # across Samsung/NVIDIA/Cisco/... in one run), so pace them as one.
    if host.endswith(".myworkdayjobs.com"):
        key, interval = "myworkdayjobs.com", 1.2
    else:
        key, interval = host, _HOST_MIN_INTERVAL_SECONDS
    now = time.monotonic()
    wait = _HOST_LAST_REQUEST.get(key, 0) + interval \
        + random.uniform(0, 0.25) - now
    if wait > 0:
        time.sleep(wait)
    _HOST_LAST_REQUEST[key] = time.monotonic()


def _request_json(url, data=None):
    host = urllib.parse.urlparse(url).netloc.lower()
    last_error = None
    for attempt in range(_MAX_REQUEST_ATTEMPTS):
        _pace_host(host)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            url, data=body, method="POST" if data is not None else "GET",
            headers=headers)
        try:
            with urllib.request.urlopen(
                    request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code in (429, 503) and attempt < _MAX_REQUEST_ATTEMPTS - 1:
                time.sleep(_retry_after_seconds(error, attempt))
                continue
            raise
        except Exception as error:  # transient network flake: one backoff retry
            last_error = error
            if attempt < 1:
                time.sleep(1.0 + random.uniform(0, 1.0))
                continue
            raise
    raise last_error


def fetch_greenhouse(source):
    token = str(source.get("board_token", "")).strip()
    if not token:
        raise ValueError("Missing Greenhouse board_token")
    token = urllib.parse.quote(token, safe="")
    url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
    payload = _request_json(url)
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Invalid Greenhouse API response: 'jobs' list missing")
    return payload["jobs"]


def _fetch_json(url):
    return _request_json(url)


def _posting(external_id, title, location, department, content, url,
             updated_at, metadata=None):
    """Normalize every provider posting into the Greenhouse-like shape."""
    return {
        "id": str(external_id),
        "title": title or "Untitled",
        "location": {"name": location or "Not specified"},
        "departments": [{"name": department}] if department else [],
        "content": content or "",
        "absolute_url": url or "",
        "updated_at": updated_at,
        "metadata": metadata or [],
    }


def _meta(name, value):
    return {"name": name, "value": value} if value else None


def fetch_lever(source):
    token = str(source.get("board_token", "")).strip()
    if not token:
        raise ValueError("Missing Lever board_token")
    payload = _fetch_json(
        f"https://api.lever.co/v0/postings/{urllib.parse.quote(token)}?mode=json"
    )
    if not isinstance(payload, list):
        raise ValueError("Invalid Lever API response: list missing")
    postings = []
    for job in payload:
        if not isinstance(job, dict):
            continue
        categories = job.get("categories") or {}
        locations = categories.get("allLocations") or []
        location = "; ".join(str(x) for x in locations if x) or categories.get("location")
        lists_html = "".join(
            f"<h3>{html.escape(str(item.get('text') or ''))}</h3>{item.get('content') or ''}"
            for item in (job.get("lists") or []) if isinstance(item, dict)
        )
        created = job.get("createdAt")
        updated = None
        if isinstance(created, (int, float)) and created > 0:
            updated = datetime.fromtimestamp(created / 1000, timezone.utc).isoformat()
        metadata = [m for m in (
            _meta("Employment Type", categories.get("commitment")),
            _meta("Working Model", job.get("workplaceType")),
        ) if m]
        postings.append(_posting(
            job.get("id"), job.get("text"), location,
            categories.get("department") or categories.get("team"),
            (job.get("description") or "") + lists_html + (job.get("additional") or ""),
            job.get("hostedUrl") or job.get("applyUrl"), updated, metadata,
        ))
    return postings


def fetch_ashby(source):
    token = str(source.get("board_token", "")).strip()
    if not token:
        raise ValueError("Missing Ashby board_token")
    payload = _fetch_json(
        "https://api.ashbyhq.com/posting-api/job-board/"
        + urllib.parse.quote(token)
    )
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Invalid Ashby API response: 'jobs' list missing")
    postings = []
    for job in payload["jobs"]:
        if not isinstance(job, dict) or job.get("isListed") is False:
            continue
        secondary = job.get("secondaryLocations") or []
        locations = [job.get("location")] + [
            item.get("location") for item in secondary if isinstance(item, dict)
        ]
        location = "; ".join(str(x) for x in locations if x)
        metadata = [m for m in (
            _meta("Employment Type", job.get("employmentType")),
            _meta("Working Model", job.get("workplaceType")),
        ) if m]
        postings.append(_posting(
            job.get("id"), job.get("title"), location, job.get("department"),
            job.get("descriptionHtml") or job.get("descriptionPlain"),
            job.get("jobUrl") or job.get("applyUrl"),
            job.get("publishedAt"), metadata,
        ))
    return postings


def _smartrecruiters_is_india(job):
    location = job.get("location") or {}
    return (
        str(location.get("country") or "").lower() == "in"
        or "india" in str(location.get("fullLocation") or "").lower()
    )


def fetch_smartrecruiters(source):
    token = str(source.get("board_token", "")).strip()
    if not token:
        raise ValueError("Missing SmartRecruiters board_token")
    base = ("https://api.smartrecruiters.com/v1/companies/"
            + urllib.parse.quote(token) + "/postings")
    raw_jobs = []
    offset = 0
    while True:
        payload = _fetch_json(f"{base}?limit=100&offset={offset}")
        if not isinstance(payload, dict) or not isinstance(payload.get("content"), list):
            raise ValueError("Invalid SmartRecruiters response: 'content' missing")
        raw_jobs.extend(payload["content"])
        offset += len(payload["content"])
        if not payload["content"] or offset >= int(payload.get("totalFound") or 0):
            break
    postings = []
    for job in raw_jobs:
        if not isinstance(job, dict):
            continue
        location_data = job.get("location") or {}
        location = location_data.get("fullLocation") or ", ".join(
            str(location_data.get(key)) for key in ("city", "region", "country")
            if location_data.get(key)
        )
        if location_data.get("remote"):
            location = (location + "; Remote").strip("; ")
        # Description lives on the detail endpoint; fetch it only for jobs
        # that will be stored (India jobs when the source is india_only).
        content = ""
        if not source.get("india_only") or _smartrecruiters_is_india(job):
            try:
                detail = _fetch_json(f"{base}/{urllib.parse.quote(str(job.get('id')))}")
                sections = ((detail.get("jobAd") or {}).get("sections") or {})
                content = "".join(
                    f"<h3>{html.escape(str(sec.get('title') or ''))}</h3>{sec.get('text') or ''}"
                    for sec in sections.values() if isinstance(sec, dict)
                )
            except Exception:
                content = ""
        department = (job.get("department") or {}).get("label") or \
            (job.get("function") or {}).get("label")
        metadata = [m for m in (
            _meta("Employment Type",
                  (job.get("typeOfEmployment") or {}).get("label")),
            _meta("Experience Level",
                  (job.get("experienceLevel") or {}).get("label")),
            _meta("Working Model",
                  "Remote" if location_data.get("remote")
                  else "Hybrid" if location_data.get("hybrid") else None),
        ) if m]
        postings.append(_posting(
            job.get("id"), job.get("name"), location, department, content,
            f"https://jobs.smartrecruiters.com/{token}/{job.get('id')}",
            job.get("releasedDate"), metadata,
        ))
    return postings



def _source_limit(source, default):
    try:
        return max(1, int(source.get("max_jobs") or default))
    except (TypeError, ValueError):
        return default


def fetch_amazon(source):
    """Amazon's own public search.json, India only, capped per source."""
    limit = _source_limit(source, 200)
    postings = []
    offset = 0
    while len(postings) < limit:
        page = min(100, limit - len(postings))
        url = ("https://www.amazon.jobs/en/search.json?country=IND"
               f"&result_limit={page}&offset={offset}&sort=recent")
        payload = _fetch_json(url)
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs, list):
            raise ValueError("Invalid Amazon response: 'jobs' missing")
        if not jobs:
            break
        for job in jobs:
            if not isinstance(job, dict) or job.get("country_code") != "IND":
                continue
            location = job.get("normalized_location") or ", ".join(
                str(job.get(k)) for k in ("city", "state") if job.get(k))
            if "india" not in location.lower():
                location = (location + ", India").strip(", ")
            content = "<br/>".join(str(job.get(k) or "") for k in
                ("description", "basic_qualifications", "preferred_qualifications"))
            metadata = [m for m in (
                _meta("Employment Type", job.get("job_schedule_type")),
                _meta("Experience Level",
                      "Intern" if job.get("is_intern") else
                      "Manager" if job.get("is_manager") else None),
            ) if m]
            postings.append(_posting(
                job.get("id_icims") or job.get("id"), job.get("title"), location,
                job.get("job_category") or job.get("business_category"),
                content,
                "https://www.amazon.jobs" + str(job.get("job_path") or ""),
                job.get("updated_time") or job.get("posted_date"), metadata))
        offset += len(jobs)
    return postings[:limit]


_INDIA_LOCATION_RE = re.compile(
    r"\bindia\b|\b(bengaluru|bangalore|hyderabad|mumbai|pune|gurugram|"
    r"gurgaon|noida|delhi|chennai|kolkata|ahmedabad|jaipur|kochi)\b|^ind[- ]",
    re.IGNORECASE)


def _is_india_location_text(text):
    """Explicit India only; Indiana/Indianapolis never matches (word boundary)."""
    return bool(_INDIA_LOCATION_RE.search(str(text or "")))


def _post_json(url, data):
    return _request_json(url, data=data)


def fetch_workday(source):
    """Generic Workday CXS. board_token = tenant|host|site, e.g. sec|wd3|Samsung_Careers."""
    token = str(source.get("board_token", "")).strip()
    parts = token.split("|")
    if len(parts) != 3 or not all(parts):
        raise ValueError("Workday board_token must be tenant|host|site")
    tenant, host, site = parts
    base = f"https://{tenant}.{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
    limit = _source_limit(source, 60)
    postings = []
    offset = 0
    scanned = 0
    while len(postings) < limit and scanned < 400:
        payload = _post_json(base + "/jobs", {
            "appliedFacets": {}, "limit": 20, "offset": offset,
            "searchText": "India"})
        jobs = payload.get("jobPostings") if isinstance(payload, dict) else None
        if not isinstance(jobs, list):
            raise ValueError("Invalid Workday response: 'jobPostings' missing")
        if not jobs:
            break
        for job in jobs:
            scanned += 1
            if len(postings) >= limit:
                break
            if not isinstance(job, dict):
                continue
            locations_text = str(job.get("locationsText") or "")
            multi = bool(re.match(r"^\d+ Locations?$", locations_text.strip()))
            if not multi and not _is_india_location_text(locations_text):
                continue
            # Detail carries real locations + description; required for
            # multi-location postings, useful for all kept jobs.
            info = {}
            try:
                detail = _fetch_json(base + str(job.get("externalPath") or ""))
                info = detail.get("jobPostingInfo") or {}
            except Exception:
                info = {}
            locations = [info.get("location")] + list(info.get("additionalLocations") or [])
            locations = [str(x) for x in locations if x]
            if locations and not any(_is_india_location_text(x) for x in locations):
                continue
            location = "; ".join(locations) or locations_text
            bullet = job.get("bulletFields") or []
            external_id = bullet[0] if bullet else job.get("externalPath")
            metadata = [m for m in (
                _meta("Working Model", job.get("remoteType") or info.get("remoteType")),
                _meta("Employment Type", info.get("timeType")),
            ) if m]
            postings.append(_posting(
                external_id, job.get("title"), location, None,
                info.get("jobDescription") or "",
                f"https://{tenant}.{host}.myworkdayjobs.com/{site}"
                + str(job.get("externalPath") or ""),
                info.get("startDate") or job.get("postedOn"), metadata))
        offset += len(jobs)
        if offset >= int(payload.get("total") or 0):
            break
    return postings


def fetch_eightfold(source):
    """Eightfold apply/v2 search (Netflix). board_token = host|domain."""
    token = str(source.get("board_token", "")).strip()
    parts = token.split("|")
    if len(parts) != 2 or not all(parts):
        raise ValueError("Eightfold board_token must be host|domain")
    host, domain = parts
    limit = _source_limit(source, 60)
    postings = []
    start = 0
    while len(postings) < limit:
        page = min(50, limit - len(postings))
        url = (f"https://{host}/api/apply/v2/jobs?domain={domain}"
               f"&location=India&start={start}&num={page}")
        payload = _fetch_json(url)
        positions = payload.get("positions") if isinstance(payload, dict) else None
        if not isinstance(positions, list):
            raise ValueError("Invalid Eightfold response: 'positions' missing")
        if not positions:
            break
        for job in positions:
            if not isinstance(job, dict):
                continue
            location = job.get("location") or "; ".join(
                str(x) for x in (job.get("locations") or []) if x)
            if not _is_india_location_text(location):
                continue
            postings.append(_posting(
                job.get("id"), job.get("name") or job.get("title"), location,
                job.get("department"), job.get("job_description") or "",
                job.get("canonicalPositionUrl") or "",
                job.get("t_create") or job.get("t_update"), []))
        start += len(positions)
        if start >= int(payload.get("count") or 0):
            break
    return postings


PROVIDER_FETCHERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "smartrecruiters": fetch_smartrecruiters,
    "amazon": fetch_amazon,
    "workday": fetch_workday,
    "eightfold": fetch_eightfold,
}

PROVIDER_BOARD_URLS = {
    "greenhouse": "https://boards.greenhouse.io/{token}",
    "lever": "https://jobs.lever.co/{token}",
    "ashby": "https://jobs.ashbyhq.com/{token}",
    "smartrecruiters": "https://jobs.smartrecruiters.com/{token}",
    "amazon": "https://www.amazon.jobs/en/locations/india",
    "workday": "",
    "eightfold": "",
}


def fetch_source(source):
    fetcher = PROVIDER_FETCHERS.get(str(source.get("provider", "")).lower())
    if fetcher is None:
        raise ValueError(f"Unsupported provider: {source.get('provider')}")
    return fetcher(source)


def normalize_source(source):
    if not isinstance(source, dict):
        return None
    source_id = str(source.get("id", "")).strip()
    provider = str(source.get("provider", "")).strip().lower()
    company = str(source.get("company", "Unknown")).strip() or "Unknown"
    if not source_id:
        return None
    return {
        **source,
        "id": source_id,
        "provider": provider,
        "company": company,
        "india_only": bool(source.get("india_only", False))
    }


def is_india_job(job):
    """True only when the posting itself identifies India as its location.

    Uses the fields make_job already derived from detect_location_details and
    classify_india_eligibility: an explicit India country, or an explicit
    India-eligible hiring location in the description. Generic Remote/Global
    wording alone never qualifies.
    """
    return (
        job.get("country") == "India"
        or job.get("india_eligibility") == "eligible"
    )


def make_job(source, posting, previous):
    if not isinstance(posting, dict):
        return None
    external_id = str(posting.get("id", "")).strip()
    if not external_id:
        return None

    title = str(posting.get("title") or "Untitled").strip()
    location_data = posting.get("location")
    if isinstance(location_data, dict):
        location = str(location_data.get("name") or "Not specified").strip()
    else:
        location = str(location_data or "Not specified").strip()

    departments_data = posting.get("departments") or []
    departments = []
    if isinstance(departments_data, list):
        departments = [
            str(item.get("name", ""))
            for item in departments_data if isinstance(item, dict)
        ]

    metadata = parse_metadata(posting)
    location_details = detect_location_details(location)
    india_eligibility = classify_india_eligibility(
        location, posting.get("content") or "", location_details
    )
    region = location_details["region"]
    work_mode = location_details["work_mode"]
    if work_mode == NOT_SPECIFIED:
        work_mode = detect_work_mode_from_text(posting.get("content") or "", metadata)
    board_token = str(source.get("board_token", "")).strip()
    absolute_url = str(posting.get("absolute_url") or "").strip()
    if absolute_url and not absolute_url.startswith(("https://", "http://")):
        absolute_url = ""

    return {
        "id": source["id"] + "-" + external_id,
        "source_id": source["id"],
        "company_id": source.get("company_id") or "",
        "title": title,
        "company": source["company"],
        "location": location,
        "region": region,
        "country": location_details["country"],
        "state": location_details["state"],
        "city": location_details["city"],
        "location_confidence": location_details["location_confidence"],
        **india_eligibility,
        "category": classify(title, departments),
        "department": departments[0].strip() if departments and departments[0].strip() else NOT_SPECIFIED,
        "industry": source.get("industry") or previous.get("industry") or NOT_SPECIFIED,
        "job_type": extract_job_type(title, metadata, posting.get("content") or ""),
        "experience": extract_experience(title, metadata, posting.get("content") or ""),
        "work_mode": work_mode,
        "demo": False,
        "first_detected_at": previous.get("first_detected_at") or now_utc(),
        "posted_at": posting.get("updated_at") or previous.get("posted_at"),
        "application_url": absolute_url,
        "source_url": (PROVIDER_BOARD_URLS.get(source.get("provider", ""), "")
                       .format(token=board_token) if board_token else ""),
        "description": posting.get("content") or ""
    }


def count_jobs(jobs):
    """Return counts using region and work_mode as separate dimensions."""
    return {
        "india_jobs": sum(job.get("region") == "India" for job in jobs),
        "global_jobs": sum(job.get("region") == "Global" for job in jobs),
        "remote_jobs": sum(job.get("work_mode") == "Remote" for job in jobs),
        "hybrid_jobs": sum(job.get("work_mode") == "Hybrid" for job in jobs),
        "onsite_jobs": sum(job.get("work_mode") == "On-site" for job in jobs),
        "unspecified_jobs": sum(job.get("region") == "Unspecified" for job in jobs)
    }



EXPIRY_AUDIT_FILE = ROOT / "expiry_audit.json"
STATUS_HISTORY_LIMIT = 20


def append_status_history(job, status, reason, checked_at):
    history = job.get("status_history")
    if not isinstance(history, list):
        history = []
    previous = history[-1] if history else None
    if not previous or previous.get("availability_status") != status:
        history.append({
            "availability_status": status,
            "changed_at": checked_at,
            "reason": reason
        })
        job["status_changed_at"] = checked_at
    job["status_history"] = history[-STATUS_HISTORY_LIMIT:]


def reconcile_jobs(existing_jobs, fetched_by_source, successful_source_ids,
                   failed_source_ids, checked_at, filtered_out_job_ids=None):
    """
    Reconcile a source snapshot without deleting records.
    A missing job is closed only when its own source fetch succeeded.
    Failed sources remain unverified and are never interpreted as expired.

    filtered_out_job_ids are postings an india_only source returned that do
    not identify India. They are out of scope for that source: they never
    enter the database, and an older record for one (e.g. its location moved
    out of India) is dropped rather than marked closed, so expiry logic only
    ever closes jobs that genuinely disappeared from a board.
    """
    filtered_out_job_ids = set(filtered_out_job_ids or ())
    existing = {
        str(job.get("id")): dict(job)
        for job in existing_jobs
        if isinstance(job, dict) and job.get("id") is not None
    }
    result = {}
    events = []

    for source_id in successful_source_ids:
        fetched = fetched_by_source.get(source_id, {})
        for job_id, fresh_job in fetched.items():
            old = existing.get(job_id, {})
            job = dict(old)
            job.update(fresh_job)
            job["availability_status"] = "active"
            job["verification_status"] = "verified"
            job["last_verified_at"] = checked_at
            job["last_check_attempt_at"] = checked_at
            job["verification_source"] = "Greenhouse public job board"
            job["verification_reason"] = "Job ID is present in the latest successful source snapshot."
            job.pop("closed_at", None)
            old_status = old.get("availability_status", "unknown")
            append_status_history(job, "active", "present_in_successful_source_snapshot", checked_at)
            if old_status != "active":
                events.append({"job_id": job_id, "from": old_status, "to": "active", "at": checked_at})
            result[job_id] = job

    for job_id, old in existing.items():
        if job_id in filtered_out_job_ids and job_id not in result:
            # Out of scope for an india_only source; not a closure.
            continue
        source_id = str(old.get("source_id") or job_id.split("-", 1)[0])
        if source_id in successful_source_ids:
            if job_id in result:
                continue
            job = dict(old)
            old_status = job.get("availability_status", "unknown")
            job["availability_status"] = "closed"
            job["verification_status"] = "verified"
            job["last_verified_at"] = checked_at
            job["last_check_attempt_at"] = checked_at
            job["verification_source"] = "Greenhouse public job board"
            job["verification_reason"] = "Previously known job ID was absent from the latest successful source snapshot; this is a source-board status, not proof of employer intent."
            job["closed_at"] = job.get("closed_at") or checked_at
            append_status_history(job, "closed", "absent_from_successful_source_snapshot", checked_at)
            if old_status != "closed":
                events.append({"job_id": job_id, "from": old_status, "to": "closed", "at": checked_at})
            result[job_id] = job
        elif source_id in failed_source_ids:
            job = dict(old)
            job["verification_status"] = "unverified"
            job["last_check_attempt_at"] = checked_at
            job["verification_source"] = "Greenhouse public job board"
            job["verification_reason"] = "The source could not be checked; previous availability status was retained."
            # Preserve availability_status and last_verified_at on source failure.
            result[job_id] = job
        else:
            # Disabled, unsupported, or not attempted sources are not evidence of closure.
            job = dict(old)
            job["verification_status"] = job.get("verification_status", "unverified")
            result[job_id] = job

    # Backfill every retained record, including legacy and disabled-source jobs.
    # This prevents older records from escaping the public eligibility filter.
    for job in result.values():
        details = detect_location_details(job.get("location"))
        job.update(classify_india_eligibility(
            job.get("location"), job.get("description"), details
        ))

    return list(result.values()), events


def build_expiry_audit(jobs, checked_at, source_results, events):
    counts = {"active": 0, "closed": 0, "unverified": 0}
    for job in jobs:
        status = job.get("availability_status", "unknown")
        if status in counts:
            counts[status] += 1
        if job.get("verification_status") == "unverified":
            counts["unverified"] += 1
    return {
        "generated_at": checked_at,
        "policy": "Only a missing job ID from a successfully fetched source is marked closed. Failed sources never close jobs. Records are retained.",
        "source_results": source_results,
        "status_counts": counts,
        "status_events": events,
        "automatic_deletion_enabled": False
    }



def stagger_sources(sources):
    """Interleave providers so same-host tenants (10 Workday boards) are
    never fetched back-to-back; other providers fill the gaps."""
    buckets = {}
    order = []
    for source in sources:
        provider = str((source or {}).get("provider", "")).lower() \
            if isinstance(source, dict) else ""
        if provider not in buckets:
            buckets[provider] = []
            order.append(provider)
        buckets[provider].append(source)
    staggered = []
    while any(buckets.values()):
        for provider in order:
            if buckets[provider]:
                staggered.append(buckets[provider].pop(0))
    return staggered


def sync_company_master(jobs, checked_at):
    """Keep company_master vacancy fields in sync with the live feed.

    Only companies present in the feed (or previously marked active) are
    touched; directory-only companies stay honestly not_checked.
    """
    data = read_json(COMPANY_MASTER_FILE, None)
    if not isinstance(data, dict) or not isinstance(data.get("companies"), list):
        return False
    active_counts = {}
    for job in jobs:
        if job.get("availability_status") != "active":
            continue
        company_id = str(job.get("company_id") or "").strip()
        if company_id:
            active_counts[company_id] = active_counts.get(company_id, 0) + 1
    changed = False
    for company in data["companies"]:
        if not isinstance(company, dict):
            continue
        company_id = str(company.get("company_id") or "")
        count = active_counts.get(company_id, 0)
        if count == 0 and company.get("vacancy_status") != "active" \
                and not company.get("source_ids"):
            continue
        status = "active" if count > 0 else "no_current_listings"
        if (company.get("open_job_count") != count
                or company.get("vacancy_status") != status
                or company.get("last_checked_at") != checked_at):
            company["open_job_count"] = count
            company["vacancy_status"] = status
            company["last_checked_at"] = checked_at
            changed = True
    if changed:
        atomic_write_json(COMPANY_MASTER_FILE, data)
    return changed


def main():
    sources_data = read_json(SOURCES_FILE, {"sources": []})
    database = read_json(JOBS_FILE, {"last_updated": None, "total_jobs": 0, "jobs": []})
    if not isinstance(sources_data, dict):
        raise RuntimeError("sources.json must contain a JSON object")
    sources = sources_data.get("sources", [])
    if not isinstance(sources, list) or not sources:
        raise RuntimeError("sources.json has no valid sources list")
    if not isinstance(database, dict):
        raise RuntimeError("jobs.json must contain a JSON object")
    existing_jobs = database.get("jobs", [])
    if not isinstance(existing_jobs, list):
        raise RuntimeError("jobs.json 'jobs' field must be a list")

    industries = load_company_industries()
    checked_at = now_utc()
    fetched_by_source = {}
    filtered_out_job_ids = set()
    successful_source_ids = set()
    failed_source_ids = set()
    source_results = []
    successful_sources = 0

    pending_sources = stagger_sources(sources)
    for pass_number in (1, 2):
      if pass_number == 2:
        if not pending_sources:
          break
        print("Cooldown 45s before retrying", len(pending_sources), "failed sources")
        time.sleep(45)
      retry_sources = []
      for raw_source in pending_sources:
            source = normalize_source(raw_source)
            if source is None or not source.get("enabled", False):
                continue
            source_id = source["id"]
            source["industry"] = industries.get(str(source.get("company_id") or ""), "")
            if source["provider"] not in PROVIDER_FETCHERS or not source.get("board_token"):
                failed_source_ids.add(source_id)
                source_results.append({
                    "source_id": source_id, "company": source["company"],
                    "status": "failed", "checked_at": checked_at,
                    "reason": "Unsupported provider or missing board token"
                })
                continue
            print("Checking:", source["company"])
            try:
                postings = fetch_source(source)
                source_jobs = {}
                valid_count = 0
                filtered_count = 0
                for posting in postings:
                    previous_id = source_id + "-" + str(posting.get("id", "")) if isinstance(posting, dict) else ""
                    previous = next((j for j in existing_jobs if isinstance(j, dict) and str(j.get("id")) == previous_id), {})
                    job = make_job(source, posting, previous)
                    if job is None:
                        continue
                    if source.get("india_only") and not is_india_job(job):
                        # Never stored, so reconcile must not close it either.
                        filtered_out_job_ids.add(job["id"])
                        filtered_count += 1
                        continue
                    source_jobs[job["id"]] = job
                    valid_count += 1
                fetched_by_source[source_id] = source_jobs
                successful_source_ids.add(source_id)
                successful_sources += 1
                source_results.append({
                    "source_id": source_id, "company": source["company"],
                    "status": "success", "checked_at": checked_at,
                    "fetched_jobs": len(postings), "valid_jobs": valid_count,
                    "india_only": bool(source.get("india_only")),
                    "filtered_out_jobs": filtered_count
                })
                print("Fetched", len(postings), "records; saved", valid_count,
                      "valid jobs for", source["company"],
                      ("(india_only: filtered out %d non-India)" % filtered_count)
                      if source.get("india_only") else "")
            except Exception as error:
                failed_source_ids.add(source_id)
                source_results.append({
                    "source_id": source_id, "company": source["company"],
                    "status": "failed", "checked_at": checked_at,
                    "reason": repr(error)
                })
                print("Source failed:", source["company"], repr(error))

      pending_sources = retry_sources
    if successful_sources == 0:
        raise RuntimeError("All enabled job sources failed. Existing jobs.json was not changed.")

    jobs_list, status_events = reconcile_jobs(
        existing_jobs, fetched_by_source, successful_source_ids,
        failed_source_ids, checked_at,
        filtered_out_job_ids=filtered_out_job_ids
    )
    jobs_list.sort(key=lambda job: str(job.get("first_detected_at", "")), reverse=True)
    duplicate_audit = build_duplicate_audit(jobs_list)
    counts = count_jobs(jobs_list)
    result = {
        "last_updated": checked_at,
        "total_jobs": len(jobs_list),
        **counts,
        "active_jobs": sum(j.get("availability_status") == "active" for j in jobs_list),
        "closed_jobs": sum(j.get("availability_status") == "closed" for j in jobs_list),
        "unverified_jobs": sum(j.get("verification_status") == "unverified" for j in jobs_list),
        "jobs": jobs_list
    }
    expiry_audit = build_expiry_audit(jobs_list, checked_at, source_results, status_events)

    # Reports and database are each written atomically. No job record is deleted.
    atomic_write_json(DUPLICATE_AUDIT_FILE, duplicate_audit)
    atomic_write_json(EXPIRY_AUDIT_FILE, expiry_audit)
    atomic_write_json(JOBS_FILE, result)
    sync_company_master(jobs_list, checked_at)

    print("--------------------------------")
    print("JobRadar update complete.")
    print("Successful sources:", successful_sources)
    print("Failed sources:", len(failed_source_ids))
    print("Total records retained:", result["total_jobs"])
    print("Active:", result["active_jobs"], "| Closed:", result["closed_jobs"], "| Unverified:", result["unverified_jobs"])
    print("Duplicate candidate pairs:", duplicate_audit["candidate_pairs"])
    print("--------------------------------")


if __name__ == "__main__":
    main()
