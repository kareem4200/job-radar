"""Conservative country resolution; an employer's headquarters is never evidence."""
import re

GERMAN_CITIES = (
    "aachen|aalen|augsburg|bamberg|bayreuth|berlin|bielefeld|bochum|bonn|braunschweig|"
    "bremen|bremerhaven|chemnitz|coburg|cottbus|darmstadt|ditzingen|dortmund|dresden|"
    "duesseldorf|düsseldorf|duisburg|erfurt|erlangen|essen|esslingen|flensburg|frankfurt|"
    "freiburg|friedrichshafen|fulda|garching|gauting|gilching|goettingen|göttingen|"
    "hamburg|hameln|hanau|hannover|hanover|heidelberg|heilbronn|herne|hildesheim|"
    "hof|ibbenbüren|igersheim|ilmenau|ingolstadt|jena|kaiserslautern|karlsruhe|kassel|"
    "kempten|kiel|koblenz|koeln|köln|cologne|konstanz|krefeld|landshut|lauffen|"
    "leingarten|leipzig|lemgo|lohr|ludwigsburg|lübeck|luebeck|magdeburg|mainz|"
    "mannheim|markt schwaben|metzingen|minden|moenchengladbach|mönchengladbach|"
    "munich|muenchen|münchen|münster|muenster|neubiberg|neustrelitz|"
    "nuernberg|nürnberg|nuremberg|oberkochen|oberpfaffenhofen|offenburg|"
    "oldenburg|osnabrueck|osnabrück|ostfildern|ottobrunn|paderborn|passau|pfaffenhofen|"
    "pforzheim|potsdam|ravensburg|regenstauf|regensburg|remscheid|renningen|"
    "reutlingen|riederich|rostock|saarbruecken|saarbrücken|salzgitter|sankt augustin|"
    "schönaich|schoenaich|schweinfurt|siegen|sindelfingen|stuttgart|tuebingen|tübingen|"
    "ulm|unterhaching|villingen|waldkirch|weingarten|weissach|weßling|wessling|"
    "wetzlar|wiesbaden|wildau|wolfsburg|wuppertal|wuerzburg|würzburg|zwickau"
)
_GERMAN_CITY = re.compile(r"(?<!\w)(?:" + GERMAN_CITIES + r")(?!\w)", re.I)
_DE = re.compile(r"\b(?:germany|deutschland|bundesrepublik)\b|(?:^|[,;(])\s*(?-i:DE)(?:$|[,;) /])", re.I)
_FOREIGN = re.compile(
    r"\b(?:switzerland|schweiz|austria|österreich|france|spain|italy|canada|malaysia|"
    r"ukraine|united states|united kingdom|netherlands|china|india|poland|romania|hungary)\b"
    r"|(?:^|[,;(])\s*(?-i:US|USA|CA|CH|AT|FR|ES|IT|MY|UA|GB|UK|CN|IN|PL|RO|HU|CZ|SK|KR|JP|SG)(?=$|[,;) ])", re.I
)
_FOREIGN_CITY = re.compile(r"\b(?:barcelona|zurich|zürich|montreal|montréal|kyiv|kiev|mississauga|"
                           r"penang|puchong|toulouse|london|paris|austin|taicang|shanghai|bangalore|singapore)\b", re.I)


def _resolve(text):
    if _DE.search(text):
        return "germany"
    # Explicit foreign country beats an ambiguous city name; structured data
    # should represent mixed-country boards rather than flattening locations.
    if _FOREIGN.search(text):
        return "foreign"
    if _GERMAN_CITY.search(text):
        return "germany"
    if _FOREIGN_CITY.search(text):
        return "foreign"
    return "unknown"


def country_status(job) -> str:
    """Employment location takes precedence over title/team/company vocabulary."""
    countries = {str(c).strip().upper() for c in job.countries if c}
    if countries:
        return "germany" if countries & {"DE", "DEU", "GERMANY", "DEUTSCHLAND"} else "foreign"
    location = (job.location or "").strip()
    placeholder = not location or bool(re.fullmatch(r"(?:n/?a|none|unknown|remote|hybrid|worldwide|global|"
                                                   r"multiple locations|\d+ locations?)", location, re.I))
    if not placeholder:
        return _resolve(location)
    # SuccessFactors commonly appends the employment city/country in brackets.
    # Narrative mentions such as 'for our Munich team' are not work locations.
    pieces = re.findall(r"\(([^()]*)\)|\[([^\[\]]*)\]", job.title)
    candidates = [a or b for a, b in pieces]
    suffix = re.search(r"[-–—|]\s*([^–—|]{2,100})$", job.title)
    if suffix and not re.search(r"\b(?:team|company|unternehmen)\b", suffix.group(1), re.I):
        candidates.append(suffix.group(1))
    statuses = [_resolve(text) for text in candidates]
    return "germany" if "germany" in statuses else "foreign" if "foreign" in statuses else "unknown"
