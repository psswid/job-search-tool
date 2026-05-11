# job_search/discovery/config.py

# --- Positive technology signals ---
# Each entry: (keyword_lowercase, points)
TECH_POSITIVE: list[tuple[str, int]] = [
    ("php", 15),
    ("laravel", 15),
    (
        "symfony",
        8,
    ),  # positive but scored lower than Laravel — symfony-only senior roles cap at B-expand
    ("backend", 10),
    ("fullstack", 8),
    ("rest api", 8),
    ("api", 5),
    ("integrations", 5),
    ("node.js", 5),  # secondary backend stack — weak positive
    ("python", 5),  # secondary backend stack — weak positive
    ("mysql", 5),
    ("postgresql", 5),
    ("postgres", 5),
    ("redis", 5),
    ("docker", 3),
    ("angular", 3),  # weak positive — frontend framework
    ("vue", 3),  # weak positive — frontend framework
    ("react", 2),  # weak positive — react alone is not enough
    ("typescript", 3),
    ("ai", 2),  # reduced: tie-breaker only, not main boost
    ("automation", 2),  # reduced: tie-breaker only
    ("openai", 2),  # reduced: tie-breaker only
]

# --- Stack lane signals ---
# Primary: PHP/Laravel/Symfony roles — can reach A-core
PRIMARY_STACK_SIGNALS: list[str] = ["php", "laravel", "symfony"]

# Secondary: Node.js/Python backend — capped at B-expand; C-selective without backend ownership
SECONDARY_BACKEND_STACK_SIGNALS: list[str] = ["node.js", "node", "python"]

# Backend ownership signals — promote secondary-stack roles toward B-expand
BACKEND_OWNERSHIP_SIGNALS: list[str] = [
    "backend",
    "api",
    "rest api",
    "integrations",
    "microservices",
    "postgresql",
    "redis",
    "docker",
]

# Frontend-dominance signals — used for detecting frontend-heavy fullstack roles
FRONTEND_DOMINANCE_SIGNALS: list[str] = [
    "react-native",
    "ui",
    "design systems",
    "figma",
    "pixel perfect",
]

# --- Positive title signals ---
# Matched against offer title (lowercase)
TITLE_POSITIVE: list[tuple[str, int]] = [
    ("senior php developer", 20),
    ("senior laravel developer", 20),
    ("senior symfony developer", 15),  # lower than php/laravel equivalents
    ("senior backend developer", 18),
    ("senior fullstack developer", 15),
    ("senior software engineer", 12),
    ("product engineer", 12),
    ("backend engineer", 12),
    ("fullstack engineer", 10),
    ("php developer", 10),
    ("laravel developer", 10),
    ("symfony developer", 8),  # lower than laravel/php equivalents
    ("backend developer", 8),
]

# --- Negative signals (title or tech) ---
# These add rejection_flags and reduce or zero the score
REJECT_SIGNALS: list[tuple[str, str]] = [
    # (keyword_lowercase, reason_label)
    ("pure frontend", "pure-frontend"),
    ("react specialist", "react-specialist-only"),
    ("frontend specialist", "frontend-specialist"),
    ("machine learning", "ml-only"),
    ("data scientist", "data-science-only"),
    ("data science", "data-science-only"),
]

# --- PHP CMS rejection ---
# If ANY of these appear in tech/title and NONE of PHP_QUALITY_SIGNALS are present → hard reject
PHP_CMS_SIGNALS: list[str] = [
    "wordpress",
    "woocommerce",
    "magento",
    "drupal",
    "joomla",
    "prestashop",
    "opencart",
    "typo3",
    "wp",  # short form, context-checked
]

# Presence of any of these saves a PHP CMS offer from rejection
PHP_QUALITY_SIGNALS: list[str] = [
    "laravel",
    "symfony",
]

# Title fragments that alone trigger a Reject lane (if no strong backend signal)
TITLE_REJECT_FRAGMENTS: list[str] = [
    "frontend developer",
    "react developer",
    "vue developer",
    "angular developer",
    "ui developer",
    "ui/ux",
    "ux designer",
    "data scientist",
    "machine learning engineer",
    "ml engineer",
]

# --- Principal seniority rejection ---
# Principal/Staff/Distinguished roles require org leadership experience beyond current level
PRINCIPAL_SENIORITY_SIGNALS: list[str] = [
    "principal",
    "staff engineer",
    "distinguished engineer",
]

# --- Golang primary stack rejection ---
# Go/Golang is not in the skill set — reject offers where it is the primary/only backend tech
# Exception: if PHP/Laravel/Symfony are also present, the offer may still be worth reviewing
GOLANG_TITLE_SIGNALS: list[str] = [
    "golang",
    "go developer",
    "go engineer",
    "go backend",
]
# Tech badge signals — matched against technologies list
GOLANG_TECH_SIGNALS: list[str] = ["golang", "go"]
# If any of these appear alongside Go, the offer is NOT golang-primary (could be polyglot)
GOLANG_RESCUE_SIGNALS: list[str] = ["php", "laravel", "symfony"]

# --- Location scoring ---
LOCATION_SCORES: dict[str, int] = {
    "remote": 10,
    "hybrid_poznan": 7,
    "office_poznan": 5,
    "office_other": -15,  # strong negative — on-site outside Poznań is low priority
}

# City name used to identify Poznań hybrid/office roles
HOME_CITY = "poznań"

# --- Salary scoring ---
# Monthly PLN thresholds (B2B)
SALARY_TARGET_MIN = 20_000
SALARY_TARGET_MAX = 25_000
SALARY_GOOD_MIN = 22_000
SALARY_BRIDGE_MIN = 16_000
SALARY_RESCUE_MIN = 12_000

SALARY_SCORES: dict[str, int] = {
    "target": 10,  # within 20k–25k
    "good": 12,  # 22k–26k
    "bridge": 4,  # 16k–20k
    "rescue": -5,  # 12k–16k
    "below": -20,  # below 12k → strong negative
    "unknown": 0,  # no salary info
}

# Hourly PLN thresholds (B2B, PLN/h)
SALARY_HOURLY_TARGET_MIN = 125
SALARY_HOURLY_TARGET_MAX = 145
SALARY_HOURLY_GOOD_MIN = 145
SALARY_HOURLY_BRIDGE_MIN = 100
SALARY_HOURLY_RESCUE_MIN = 75

# --- Mid-level PHP bridge bonus ---
# When seniority=mid AND primary stack present AND salary_min >= this threshold,
# award a bonus to surface these offers in B-expand rather than C-selective.
MID_PHP_MIN_SALARY = 16_000  # PLN/month — matches SALARY_BRIDGE_MIN
MID_PHP_BRIDGE_BONUS = 8  # enough to push a standard mid-PHP offer from C → B-expand

# --- Seniority scoring ---
SENIORITY_SCORES: dict[str, int] = {
    "senior": 10,
    "mid": 0,
    "junior": -15,
    "unknown": 0,
}

# --- Combo bonuses ---
# Symfony + PHP together in tech signals a proper PHP dev, not just a Symfony specialist
SYMFONY_PHP_COMBO_BONUS = (
    2  # small nudge — enough to reach A-core from a strong 78-pt offer
)

# --- Score bands and lane classification ---
SCORE_BAND_A = 80  # 80–100 → A-core strong match
SCORE_BAND_B = 60  # 60–79  → B-expand worth reviewing
SCORE_BAND_C = 40  # 40–59  → C-selective maybe
# below 40 → Reject

# Output file paths (relative to repo root)
OUTPUT_MATCHED = "job_search/matched_offers.csv"
OUTPUT_TOP = "job_search/top_matches.csv"
SEEN_HISTORY_FILE = "job_search/seen_offers.json"
LOG_FILE = "job_search/discovery_run.log"

# CSV field order (must match JobOffer fields exactly)
CSV_FIELDS = [
    "source",
    "scraped_at",
    "company",
    "title",
    "url",
    "location",
    "remote_mode",
    "employment_type",
    "salary_raw",
    "salary_min",
    "salary_max",
    "salary_unit",
    "seniority",
    "technologies",
    "matched_lane",
    "match_score",
    "match_reasons",
    "rejection_flags",
    "is_seen_before",
]
