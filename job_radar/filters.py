import re
import html
from dataclasses import dataclass
from datetime import datetime, timezone

from job_radar.models import RawJob
from job_radar.geography import country_status

# Weights. A keyword is counted ONCE, at the strongest place it appears -
# so "robotics" in both the title and the description scores 20, not 26.
#
# Why description hits are worth less than title hits: a title is a
# deliberate summary of the role, while a description is long, noisy, and
# often carries company boilerplate ("Bosch is a global leader in robotics
# and automation...") that says nothing about the actual job.
HIGH_TITLE = 20
HIGH_DESC = 8
MEDIUM_TITLE = 8
MEDIUM_DESC = 2
EXCLUDE_TITLE = -40
# Description-level excludes are DISABLED (0).
# Real-run evidence: they fired on ordinary boilerplate rather than on
# disqualifying facts - "report to the Head of Engineering" triggered
# -head of~, "work with sales" triggered -sales~, an assistant role's perks
# section triggered -facility~. That penalises good robotics jobs for
# incidental words. Title excludes are already a hard reject (RULE 1), which
# is where the real signal is. Raise this above 0 only if you find an
# exclude term that reliably means "not for me" wherever it appears.
EXCLUDE_DESC = 0

# A single high-value word found ONLY in the description is worth this much
# instead of HIGH_DESC - see RULE 2 in score_job().
LONE_DESC_HIGH = 3

# Returned when an exclude term appears in the title - see RULE 1.
HARD_REJECT = -999

# Ceiling for jobs matching only medium_value keywords - see RULE 3.
MEDIUM_ONLY_CAP = 12

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def strip_html(text: str) -> str:
    """Most ATSs return descriptions as HTML. Strip tags before matching.

    Without this, tag and attribute content can produce phantom matches
    (a CSS class or tracking URL containing "embedded"), and words split
    across tags won't match at all.
    """
    if not text:
        return ""
    text = html.unescape(html.unescape(text))
    text = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", text, flags=re.I | re.S)
    return _WS_RE.sub(" ", _TAG_RE.sub(" ", text)).strip()


_PHD = re.compile(r"\b(?:ph\.?d\.?|doctoral|doctorate|doktorand\w*|promotion\w*)\b", re.I)
_DOCTORAL_VACANCY = re.compile(r"^\s*(?:ph\.?d\.?\s*[-–—:/]|promotion\b)|\b(?:doctoral|doktorand\w*|"
                               r"promotionsmöglichkeit|ph\.?d\.?\s+(?:students?|candidates?|positions?|researchers?|thesis|opportunit(?:y|ies)))\b", re.I)


def _contains(text: str, keyword: str) -> bool:
    # Keep intended German compound matching for robot/mechatronik, while
    # preventing e.g. 'intern' in International and 'slam' in Islam.
    text = re.sub(r"\bros\s+2\b", "ros2", text)
    keyword = re.sub(r"\bros\s+2\b", "ros2", keyword.lower())
    if keyword.lower() in {"robot", "robotic", "mechatronik", "wissenschaftliche"}:
        return keyword.lower() in text
    return bool(re.search(r"(?<!\w)" + re.escape(keyword.lower()) + r"(?!\w)", text))


def _title_excludes(title: str, keywords: dict) -> list[str]:
    doctoral = bool(_PHD.search(title))
    hits = []
    for kw in keywords.get("exclude", []):
        if doctoral and kw.lower() in {"student", "thesis", "bachelor"}:
            continue
        if _contains(title, kw):
            hits.append(kw)
    return hits


def score_job(job: RawJob, keywords: dict) -> tuple[int, list[str]]:
    """Ranking only: title versus description. Eligibility is evaluate_job().

    Returns (score, matched) where matched annotates WHERE each hit landed:
      "ros2"        -> matched in the title
      "ros2~"       -> matched only in the description (weaker signal)
      "-senior"     -> exclude term, in the title
      "-10+ years~" -> exclude term, in the description
    That annotation is the whole point of staying rule-based: when an alert
    looks wrong you can see exactly which words caused it and fix
    config/keywords.yaml in two minutes.
    """
    title_text = job.title.lower()
    desc_text = strip_html(job.description or "").lower()

    score = 0
    matched: list[str] = []

    # RULE 0 - location hard reject.
    # Bosch/Airbus/Festo/SICK/Schaeffler feeds are GLOBAL. The log showed
    # roles in Canton MA, Troy MI, Bangalore and Toulouse scoring well.
    # Cheapest possible fix: drop anything whose location names a country
    # we don't want. Empty locations are KEPT - some feeds omit location
    # entirely (SuccessFactors RSS), and dropping those would blind us.
    # Scan BOTH the location field and the title. SuccessFactors' RSS feed
    # carries no location field at all - it appends the city/country to the
    # title instead, e.g. "Software Engineer II (Canton, MA, US, 02021)" or
    # "Systems Eng. (Taicang, CN, 21540)". Checking only job.location let
    # every foreign SuccessFactors role straight through.
    loc_haystack = f"{job.location or ''} {job.title}".lower()
    for bad in keywords.get("location_exclude", []) if country_status(job) != "germany" else []:
        if bad.lower() in loc_haystack:
            return HARD_REJECT, [f"@{bad}"]

    # RULE 1 - an exclude term in the TITLE is a hard reject.
    # Previously this was just -40, which a keyword-rich description could
    # out-score: "Senior Robotics Engineer" scored +46 and alerted, even
    # though the seniority alone rules it out. Title excludes are
    # categorical, so short-circuit instead of arithmetic.
    title_excludes = _title_excludes(title_text, keywords)
    if title_excludes:
        return HARD_REJECT, [f"-{kw}" for kw in title_excludes]

    def apply(kw_list, title_weight, desc_weight, prefix=""):
        nonlocal score
        title_hits, desc_hits = [], []
        concepts = set()
        for kw in kw_list:
            k = kw.lower()
            concept = re.sub(r"\bros\s+2\b", "ros2", k)
            if concept in concepts:
                continue
            concepts.add(concept)
            if _contains(title_text, k):
                score += title_weight
                matched.append(f"{prefix}{kw}")
                title_hits.append(kw)
            elif desc_text and _contains(desc_text, k):
                score += desc_weight
                # Skip zero-weight hits (description excludes are disabled)
                # so the alert's "Matched:" line shows only what moved the
                # score - otherwise every alert trails -intern~, -sales~ etc.
                if desc_weight:
                    matched.append(f"{prefix}{kw}~")
                desc_hits.append(kw)
        return title_hits, desc_hits

    high_title, high_desc = apply(keywords.get("high_value", []), HIGH_TITLE, HIGH_DESC)
    apply(keywords.get("medium_value", []), MEDIUM_TITLE, MEDIUM_DESC)

    # RULE 2 - discount a LONE high-value mention that appears only in the
    # description. Big employers open every posting with boilerplate like
    # "Bosch is a global leader in robotics and automation", which would
    # otherwise push unrelated CI/backend roles over the threshold. One
    # passing mention is probably marketing; two or more distinct robotics
    # concepts is a real robotics job.
    if not high_title and len(high_desc) == 1:
        score -= HIGH_DESC - LONE_DESC_HIGH
        matched = [m.replace(f"{high_desc[0]}~", f"{high_desc[0]}~(lone)") for m in matched]

    # RULE 3 - a job with NO high-value keyword anywhere can never alert.
    # medium_value terms (c++, python, simulation, embedded...) describe how
    # a job is done, not what it is about. Four of them stacking to 22 got
    # a data-analysis role through. Cap such jobs just below any sane
    # threshold rather than zeroing them, so they still sort sensibly in
    # `healthcheck --sample` output.
    if not high_title and not high_desc:
        score = min(score, MEDIUM_ONLY_CAP)

    return score, matched


@dataclass
class Evaluation:
    eligible: bool
    score: int
    matched: list[str]
    reasons: list[str]
    track: str
    country_status: str = "unknown"
    rule_version: str = "3"


_LEADERSHIP = re.compile(
    r"\b(?:senior|principal|chief|director|head (?!mounted)|postdoc\w*|post[- ]?doktor\w*|professor\w*|"
    r"staff (?:(?:ai|robot\w*|research|control|software|firmware|systems|embedded|mechanical|electrical|safety|v&v|&)\s+){0,7}(?:engineer|scientist|architect)|^lead\s+|"
    r"(?:team|group|program|programme|engineering|technical|tech|research)\s*lead|"
    r"(?:engineering|program|programme|programm|product|project) manager|product owner|"
    r"wissenschaftliche leitung|leitende\w*|\w*leitung|\w*leiter)\b", re.I)
_STUDENT = re.compile(r"\b(?:werkstud\w*|working.student|hiwi|hilfskraft|praktik\w*|intern(?:ship)?|"
                      r"bachelor(?:arbeit|.thesis)?|masterarbeit|master.thesis|ausbildung|duale[snmr]?\s+studi\w*|"
                      r"student(?:ische\w*)?|thesis)\b", re.I)
_OTHER_FUNCTION = re.compile(
    r"\b(?:data operations|data coordinator|robot operator|teleoperation (?:operator|trainer)|"
    r"linux infrastructure|systems? administrator|it administrator|economics|volkswirtschaft\w*|patent (?:attorney|engineer)|patentanwalt\w*|accountant|accounting|"
    r"cybersecurity compliance|functional safety assessor|facharbeiter\w*|mechatroniker\w*|"
    r"elektroniker\w*|monteur\w*|technician|sales|marketing|human resources|recruit\w*|"
    r"junior managers? program\w*)\b", re.I)
_ROBOT = re.compile(r"\b(?:robot\w*|humanoid\w*|cobots?|ros\s?2|slam|"
                    r"motion planning|path planning|bahnplanung|mobile manipulation|"
                    r"legged|embodied ai|physical ai|autonomous (?:systems|driving|vehicles|navigation)|"
                    r"autonome[snr]? (?:systeme|navigation|fahr\w*))\b", re.I)
_TASK = re.compile(r"\b(?:develop\w*|design\w*|implement\w*|research\w*|build\w*|"
                  r"entwic\w*|forsch\w*|konzip\w*|programm\w*|integrat\w*|"
                  r"locali[sz]\w*|navigat\w*|manipulat\w*|locomotion|control\w*|steuer\w*)\b", re.I)
_ENGINEERING = re.compile(r"\b(?:engineer\w*|developer\w*|designer\w*|scientist\w*|architect\w*|roboterprogrammierer\w*|"
                         r"entwickler\w*|entwicklungsingenieur\w*|software\w*|research\w*|wissenschaft\w*|"
                         r"(?:applikations|anwendungs)ingenieur\w*|(?:industrial )?robot programmer|"
                         r"ingénieur\w*|ingenieur\w*|doktorand\w*|ph\.?d|doctoral|promotion\w*|technical staff)\b", re.I)
_DEPLOYMENT = re.compile(r"\b(?:deployment|application engineer|applikations\w*|roboterprogrammierer\w*|robot programmer|"
                        r"field (?:service|application)|service engineer|support engineer|inbetriebnahme)\b", re.I)
_BOILERPLATE = re.compile(r"\b(?:we are|we're|about us|our company|global leader|wir sind|über uns|"
                          r"führend\w* unternehmen)\b", re.I)


def _responsibility_evidence(job: RawJob) -> str:
    if job.responsibilities:
        return strip_html(job.responsibilities)
    # Retain task-bearing sentences, discard employer pitches. One passing
    # mention in a company introduction cannot establish a robot-related role.
    text = html.unescape(re.sub(r"</(?:p|li|div|h\d)>|<br\s*/?>", ". ", job.description or "", flags=re.I))
    sentences = re.split(r"[.!?\n]+", strip_html(text))
    return " ".join(s for s in sentences if _TASK.search(s) and not _BOILERPLATE.search(s))


def evaluate_job(job: RawJob, keywords: dict) -> Evaluation:
    """Independent eligibility gates precede ranking; all decisions explain why."""
    from job_radar.config import MIN_SCORE_TO_ALERT
    title = job.title
    country = country_status(job)
    doctoral = bool(_DOCTORAL_VACANCY.search(title)) or (job.employment_type or '').startswith('Doctoral opportunity')
    research = doctoral or bool(re.search(r"research|wissenschaft|forsch", title, re.I)) or (job.employment_type or '').startswith('Research opportunity:')
    track = "phd" if doctoral else "research" if research else "deployment" if _DEPLOYMENT.search(title) else "industry"
    score, matched = score_job(job, keywords)
    reasons = []
    if country != "germany":
        reasons.append("foreign_location" if country == "foreign" else "unknown_location")
    if job.deadline:
        try:
            deadline = datetime.fromisoformat(job.deadline.replace("Z", "+00:00"))
            # Date-only deadlines remain eligible through the stated day.
            if deadline.date() < datetime.now(timezone.utc).date():
                reasons.append("expired")
        except ValueError:
            pass
    seniority_title = re.sub(r"\bmember of (?:the )?technical staff\b", "individual contributor", title, flags=re.I)
    if _LEADERSHIP.search(seniority_title):
        reasons.append("seniority")
    student_title = re.sub(r"\b(?:ph\.?d\.?|doctoral)\s+(?:student|thesis)\b", "doctoral candidate", title, flags=re.I) if doctoral else title
    if _STUDENT.search(student_title):
        reasons.append("student_or_vocational")
    if _OTHER_FUNCTION.search(title):
        reasons.append("outside_target_function")
    excludes = _title_excludes(title.lower(), keywords)
    if excludes:
        reasons.append("excluded_title:" + ",".join(excludes))
    tasks = _responsibility_evidence(job)
    qualification_sentences = re.split(r"[.!?\n]+", strip_html(job.description or ""))
    mandatory_phd = re.compile(r"(?:completed|must\s+(?:hold|have)|requires?)\s+(?:a\s+)?(?:ph\.?d|doctorate)|"
                               r"abgeschlossene\w*\s+promotion|ph\.?d\s+(?:is\s+)?(?:required|mandatory)", re.I)
    alternatives = re.compile(r"\b(?:master\w*|msc|m\.sc|bachelor\w*|equivalent experience)\b.*\bor\b|"
                              r"\bor\b.*\b(?:master\w*|msc|m\.sc|bachelor\w*|equivalent experience)\b", re.I)
    # Verified standing pages can recruit PhD students AND postdocs. Their
    # full-page text is not the requirements section of one doctoral vacancy.
    doctoral_standing_call = doctoral and job.employment_type == "Research recruitment / standing call"
    if not doctoral_standing_call and any(mandatory_phd.search(sentence) and not alternatives.search(sentence) for sentence in qualification_sentences):
        reasons.append("completed_doctorate_required")
    title_robotics = bool(_ROBOT.search(title))
    responsibilities_robotics = bool(_ROBOT.search(tasks))
    engineering = bool(_ENGINEERING.search(title))
    if not engineering:
        reasons.append("unconfirmed_engineering_or_research")
    if not title_robotics and not responsibilities_robotics:
        reasons.append("no_robotics_work_evidence")
    # Explicit engineering + robot work establishes relevance even if legacy
    # weighted synonyms miss a legitimate robotics title. Department never
    # supplies this gate, and generic automation alone cannot qualify.
    if engineering and (title_robotics or responsibilities_robotics):
        score = max(score, 20)
    if score < MIN_SCORE_TO_ALERT:
        reasons.append("below_threshold")
    return Evaluation(not reasons, score, matched, reasons, track, country)
