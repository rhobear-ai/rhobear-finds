"""Where is this job actually located, and can Dearien legally take it?

This module exists because of a real failure: Cloudflare's board reports every
posting's location as "Distributed", and the pipeline read that as "remote, so
geography does not matter". The result was Shenzhen, Canberra and Bangalore roles
ranked at the top of a search run from Anaheim, California.

Two rules came out of that:

1. The *title* is often the only place the real geography appears.
   "Senior Customer Engineer, East China" with location "Distributed" is a job in
   China. Title geography outranks a vague location field, always.

2. `remote` is not a location. A remote job still has a hiring country, and a
   "remote" role anchored to a named US metro ("Senior Customer Engineer, Named -
   NYC") means you are expected to live in that metro. That is not remote for
   someone in Orange County.

Nothing here silently deletes a posting. Foreign roles are marked ineligible and
stay queryable - the owner's standing position is that he would relocate for enough
money, and that is his call, not the filter's. What this module guarantees is that
they never appear in the default US-eligible view pretending to be remote.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict

# --- home base ------------------------------------------------------------

HOME_METROS = [
    "anaheim", "orange county", "irvine", "santa ana", "costa mesa", "fullerton",
    "long beach", "los angeles", "el segundo", "pasadena", "burbank", "torrance",
    "san diego", "newport beach", "huntington beach", "garden grove", "buena park",
    "cerritos", "brea", "tustin", "inland empire", "riverside", "ontario, ca",
    "socal", "southern california",
]

# Non-US geography, keyed by the country label we report. Values are the tokens
# that identify it in free text. Kept explicit rather than clever: a bad country
# guess either costs a real opportunity or wastes his time on an unreachable one.
FOREIGN = {
    "China": ["china", "shenzhen", "shanghai", "beijing", "guangzhou", "hangzhou",
              "chengdu", "prc", "hong kong", "hk sar"],
    "Taiwan": ["taiwan", "taipei"],
    "Japan": ["japan", "tokyo", "osaka"],
    "Korea": ["south korea", "seoul"],
    "India": ["india", "bangalore", "bengaluru", "hyderabad", "pune", "gurgaon",
              "gurugram", "noida", "mumbai", "chennai", "new delhi"],
    "Singapore": ["singapore"],
    "Australia": ["australia", "canberra", "sydney", "melbourne", "brisbane", "perth"],
    "New Zealand": ["new zealand", "auckland"],
    "Canada": ["canada", "toronto", "vancouver", "montreal", "calgary", "ottawa",
               ", bc", ", on,", ", ab", "ontario, canada"],
    # Bare city names, not just "city, country". A posting titled "Premium Support
    # Engineer (London)" was being graded as US-remote because only "london, uk"
    # was listed. There is a London in Ontario and one in Kentucky; for a search
    # run from Anaheim, treating the bare name as the UK city is the right call.
    "United Kingdom": ["united kingdom", "england", "scotland", "wales",
                       "london", "manchester, uk", "edinburgh", "belfast",
                       "glasgow", "bristol, uk", "leeds", "cambridge, uk"],
    "Ireland": ["ireland", "dublin"],
    "Germany": ["germany", "berlin", "munich", "m\u00fcnchen", "hamburg", "frankfurt",
                "cologne", "k\u00f6ln", "stuttgart", "g\u00fctersloh", "karlsruhe"],
    "France": ["france", "paris,", "lyon,", "toulouse"],
    "Netherlands": ["netherlands", "amsterdam", "utrecht", "rotterdam"],
    "Spain": ["spain", "madrid", "barcelona"],
    "Portugal": ["portugal", "lisbon", "porto,"],
    "Italy": ["italy", "milan", "rome,"],
    "Poland": ["poland", "warsaw", "krakow", "wroclaw"],
    "Czechia": ["czech", "prague"],
    "Romania": ["romania", "bucharest"],
    "Switzerland": ["switzerland", "zurich", "z\u00fcrich", "geneva"],
    "Austria": ["austria", "vienna"],
    "Belgium": ["belgium", "brussels"],
    "Denmark": ["denmark", "copenhagen"],
    "Sweden": ["sweden", "stockholm"],
    "Norway": ["norway", "oslo"],
    "Finland": ["finland", "helsinki"],
    "Israel": ["israel", "tel aviv"],
    "UAE": ["united arab", "emirates", "dubai", "abu dhabi"],
    "Brazil": ["brazil", "brasil", "sao paulo", "s\u00e3o paulo"],
    "Mexico": ["mexico", "guadalajara", "cdmx"],
    "Argentina": ["argentina", "buenos aires"],
    "Colombia": ["colombia", "bogota", "medellin"],
    "Costa Rica": ["costa rica"],
    "Chile": ["chile", "santiago,"],
    "Philippines": ["philippines", "manila", "cebu"],
    "Malaysia": ["malaysia", "kuala lumpur"],
    "Indonesia": ["indonesia", "jakarta"],
    "Vietnam": ["vietnam", "viet nam", "hanoi", "ho chi minh"],
    "Thailand": ["thailand", "bangkok"],
    "South Africa": ["south africa", "cape town", "johannesburg"],
    "Nigeria": ["nigeria", "lagos"],
    "Kenya": ["kenya", "nairobi"],
    "Egypt": ["egypt", "cairo"],
    "Turkey": ["turkey", "istanbul"],
    "Bulgaria": ["bulgaria", "sofia,"],
    "Sri Lanka": ["sri lanka", "colombo"],
    # Caribbean / Atlantic resort employers post with US benefits language
    # (401(k), W-2), which made a Marsh Harbour club grade as US-remote. These
    # tokens are unambiguous; bare "nassau"/"freeport"/"jamaica" are not
    # (Nassau County NY, Freeport TX, Jamaica Queens).
    "Bahamas": ["bahamas", "marsh harbour", "abaco", "grand bahama"],
    "Cayman Islands": ["cayman"],
    "Bermuda": ["bermuda"],
    "Barbados": ["barbados"],
    "Aruba": ["aruba"],
    "Curacao": ["curacao", "cura\u00e7ao"],
    "Dominican Republic": ["dominican republic", "santo domingo", "punta cana"],
}

# Regional shorthand. Not countries, but just as disqualifying: "EMEA" in a title
# means the role is staffed out of Europe.
REGIONS = {
    "EUROPE": ["europe"],
    "EMEA": ["emea", "european union", "nordics", "benelux", "dach"],
    "APAC": ["apac", "asia pacific", "asia-pacific", "anz", "asean", "saarc",
             "greater china", "north asia", "southeast asia"],
    "LATAM": ["latam", "latin america", "south america"],
    "MENA": ["mena", "middle east"],
}

US_STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI",
    "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX",
    "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
    "district of columbia": "DC",
}

US_METROS = {
    # SoCal first, so a home-metro match wins before the generic ", CA" fallback
    # and the reason line names the actual city instead of a bare state code.
    "anaheim": "CA", "irvine": "CA", "santa ana": "CA", "costa mesa": "CA",
    "fullerton": "CA", "long beach": "CA", "orange county": "CA",
    "los angeles": "CA", "el segundo": "CA", "pasadena": "CA", "burbank": "CA",
    "torrance": "CA", "san diego": "CA", "newport beach": "CA",
    "huntington beach": "CA", "garden grove": "CA", "buena park": "CA",
    "cerritos": "CA", "brea": "CA", "tustin": "CA", "riverside": "CA",
    "nyc": "NY", "new york city": "NY", "manhattan": "NY", "brooklyn": "NY",
    "san francisco": "CA", "bay area": "CA", "silicon valley": "CA",
    "palo alto": "CA", "mountain view": "CA", "sunnyvale": "CA", "oakland": "CA",
    "san jose, ca": "CA", "sacramento": "CA", "fresno": "CA",
    "seattle": "WA", "bellevue": "WA", "redmond": "WA",
    "austin": "TX", "dallas": "TX", "houston": "TX", "san antonio": "TX",
    "fort worth": "TX", "plano": "TX",
    "denver": "CO", "boulder": "CO", "colorado springs": "CO",
    "chicago": "IL", "boston": "MA", "cambridge, ma": "MA",
    "atlanta": "GA", "miami": "FL", "orlando": "FL", "tampa": "FL",
    "jacksonville": "FL", "charlotte": "NC", "raleigh": "NC", "durham": "NC",
    "nashville": "TN", "memphis": "TN", "detroit": "MI", "ann arbor": "MI",
    "minneapolis": "MN", "cincinnati": "OH", "columbus": "OH",
    "cleveland": "OH", "pittsburgh": "PA", "philadelphia": "PA", "philly": "PA",
    "phoenix": "AZ", "tempe": "AZ", "scottsdale": "AZ", "tucson": "AZ",
    "salt lake": "UT", "provo": "UT", "portland, or": "OR",
    "las vegas": "NV", "reno": "NV", "kansas city": "MO", "st. louis": "MO",
    "indianapolis": "IN", "milwaukee": "WI", "madison, wi": "WI",
    "washington, dc": "DC", "arlington, va": "VA", "reston": "VA",
    "mclean": "VA", "bethesda": "MD", "baltimore": "MD", "richmond, va": "VA",
    "new orleans": "LA", "oklahoma city": "OK", "omaha": "NE",
    "boise": "ID", "albuquerque": "NM", "honolulu": "HI", "anchorage": "AK",
}

# Fluency in a language he does not speak is a hard stop, not a "gap".
# English and Spanish are his; everything listed here disqualifies.
LANGUAGE_REQ = re.compile(
    r"(?:fluent|fluency|native|business[- ]level|professional[- ]working|proficien\w*)"
    r"[^.]{0,60}?\b(mandarin|cantonese|chinese|japanese|korean|german|french|"
    r"portuguese|italian|dutch|hebrew|arabic|hindi|russian|polish|swedish|"
    r"danish|norwegian|finnish|thai|vietnamese|turkish)\b",
    re.I,
)

# Positive US-authorization signals: strong evidence a role is US-based even when
# the location field is unhelpful.
US_AUTH = re.compile(
    r"(authorized to work in the (?:us|u\.s\.|united states)"
    r"|legally authorized to work in the united states"
    r"|us work authorization"
    r"|must reside in the (?:us|united states)"
    r"|w-?2 employ|401\(?k\)?|e-verify)",
    re.I,
)
FOREIGN_AUTH = re.compile(
    r"(right to work in the (?:uk|eu|united kingdom|european union)"
    r"|eligible to work in (?:the )?(?:uk|eu|canada|australia|india|singapore)"
    r"|visa sponsorship is not available for this location)",
    re.I,
)

_REMOTE_US = re.compile(
    r"(remote[\s,/-]*\(?(?:us|u\.s\.?|usa|united states|americas|north america|"
    r"anywhere in the us)\)?"
    r"|(?:us|u\.s\.|usa|united states|us-based)[\s,/-]*remote"
    r"|fully remote \(us\))",
    re.I,
)
_REMOTE_ANY = re.compile(
    r"(remote[\s,/-]*(?:global|worldwide|anywhere|international)"
    r"|work from anywhere|globally remote)",
    re.I,
)
_REMOTE_WORD = re.compile(r"\bremote\b|\bdistributed\b|\bwork from home\b|\bwfh\b", re.I)
# The country's own name, for location fields that say just that.
_US_NAME = re.compile(r"united states( of america)?|\bu\.s\.a\.?\b|\busa\b", re.I)
# Work-mode labels and region shorthand are not places; they must fall through
# to the remote rules, not be read as a foreign city.
_WORK_MODE = re.compile(r"hybrid|in-?office|on-?site|home ?office|work from", re.I)
_REGION_LABEL = re.compile(r"north america|latin america|americas|emea|apac|europe", re.I)
_US_PREFIX = re.compile(r"^us[- ]", re.I)

_VAGUE_LOCATION = {
    "", "distributed", "remote", "global", "worldwide", "anywhere", "multiple",
    "multiple locations", "various", "flexible", "hybrid or remote", "n/a", "-",
    "location", "not specified", "see description",
}


@dataclass
class Place:
    """Resolved geography for one posting."""
    country: str            # "US", a country name, a region code, or "UNKNOWN"
    scope: str              # see SCOPES below
    metro: str | None       # named US metro/state the role is anchored to
    eligible: bool          # can he take this without relocating or a visa
    reason: str             # one plain sentence, shown in the UI
    evidence: str           # which field the decision came from
    blocker: str | None = None   # set when eligible is False

    def as_dict(self) -> dict:
        return asdict(self)


# Scope values, ordered best to worst for someone living in Anaheim:
#   home            - onsite/hybrid inside SoCal
#   remote_us       - remote, explicitly US-eligible
#   remote_unclear  - says remote, hiring country never stated
#   us_anchored     - US role tied to a metro he does not live in
#   remote_foreign  - remote but staffed from another country/region
#   foreign         - onsite in another country
SCOPES = ("home", "remote_us", "remote_unclear", "us_anchored",
          "remote_foreign", "foreign")


def _find(haystack: str, tokens) -> str | None:
    for tok in tokens:
        if tok in haystack:
            return tok
    return None


def _foreign_hit(text: str):
    """Return (country_or_region, matched token) for the first non-US hit."""
    for country, tokens in FOREIGN.items():
        tok = _find(text, tokens)
        if tok:
            return country, tok
    for region, tokens in REGIONS.items():
        tok = _find(text, tokens)
        if tok:
            return region, tok
    return None


def _us_hit(text: str):
    """Return (state_code, matched token) for a US metro or state mention."""
    for metro, state in US_METROS.items():
        if metro in text:
            return state, metro
    for name, code in US_STATES.items():
        if name in text:
            return code, name
    m = re.search(r",\s*([A-Z]{2})\b", (text or "").upper())
    if m and m.group(1) in set(US_STATES.values()):
        return m.group(1), m.group(0).strip()
    return None


def resolve(title: str, location: str, description: str = "",
            remote_flag: bool = False) -> Place:
    """Decide where a posting really is. Title beats a vague location field."""
    title_l = (title or "").lower()
    loc_l = (location or "").strip().lower()
    desc = description or ""
    desc_l = desc[:6000].lower()
    loc_is_vague = loc_l in _VAGUE_LOCATION or len(loc_l) < 3

    # 1. A language he does not speak ends the conversation, wherever the job is.
    lang = LANGUAGE_REQ.search(desc) or LANGUAGE_REQ.search(title or "")
    if lang:
        want = lang.group(1).title()
        return Place("UNKNOWN", "foreign", None, False,
                     f"Requires {want} fluency; he speaks English and Spanish only.",
                     "language requirement", f"{want} fluency required")

    # 2. Title geography first. This is the Cloudflare fix: a city in the title is
    #    the role's real anchor even when the board says "Distributed".
    t_foreign = _foreign_hit(title_l)
    if t_foreign:
        country, tok = t_foreign
        remote_ish = remote_flag or bool(_REMOTE_WORD.search(loc_l))
        return Place(country, "remote_foreign" if remote_ish else "foreign", None, False,
                     f'Title anchors this role to {country} ("{tok}"), regardless of '
                     f'the board\'s "{location or "blank"}" location.',
                     "title",
                     f"{country}-based; needs relocation and work authorization")

    # 3. Foreign geography in the location field.
    l_foreign = _foreign_hit(loc_l) if not loc_is_vague else None
    if l_foreign:
        country, tok = l_foreign
        return Place(country, "foreign", None, False,
                     f'Located in {country} ("{tok}").', "location",
                     f"{country}-based; needs relocation and work authorization")

    # 4. A stated non-US work-authorization requirement.
    if FOREIGN_AUTH.search(desc):
        return Place("UNKNOWN", "foreign", None, False,
                     "Posting requires work authorization outside the US.",
                     "description", "non-US work authorization required")

    # 5. US metro named in the title. Domestic, but anchored somewhere he is not.
    t_us = _us_hit(title_l)
    if t_us:
        state, tok = t_us
        in_socal = state == "CA" and _find(title_l, HOME_METROS)
        if in_socal:
            return Place("US", "home", tok.title(), True,
                         f"Southern California role ({tok.title()}) - inside his metro.",
                         "title")
        return Place("US", "us_anchored", f"{tok.title()}, {state}", True,
                     f'US role anchored to {tok.title()}, {state}. Listed as '
                     f'"{location or "remote"}", but the title names a territory - '
                     f'expect them to want someone already living there.',
                     "title")

    # 6. Explicit remote scope in the location field or description.
    hay = f"{loc_l} {title_l} {desc_l[:1500]}"
    if _REMOTE_US.search(hay):
        return Place("US", "remote_us", None, True,
                     "Remote, explicitly US-eligible.", "remote scope")
    if _REMOTE_ANY.search(hay):
        # "Remote - anywhere" is often genuine; confirm there is a US signal.
        if US_AUTH.search(desc) or "united states" in desc_l:
            return Place("US", "remote_us", None, True,
                         "Remote worldwide, with US hiring confirmed in the posting.",
                         "remote scope")
        return Place("GLOBAL", "remote_unclear", None, True,
                     "Remote worldwide. US employment is not confirmed - verify before "
                     "spending time on it.", "remote scope")

    # 7. A US location in the location field.
    l_us = _us_hit(loc_l) if not loc_is_vague else None
    if l_us:
        state, tok = l_us
        if state == "CA" and _find(loc_l, HOME_METROS):
            return Place("US", "home", tok.title(), True,
                         f"Southern California ({tok.title()}) - commutable.", "location")
        if state == "CA":
            return Place("US", "us_anchored", f"{tok.title()}, CA", True,
                         f"California, but {tok.title()} is not Orange County - check "
                         f"whether onsite is required.", "location")
        return Place("US", "us_anchored", f"{tok.title()}, {state}", True,
                     f"US role in {tok.title()}, {state}.", "location")

    # 7.5. A specific place that is neither US nor recognised-abroad. RemoteOK
    #      strips the region ("Hammersmith,", "Rozelle,") and every such row so
    #      far was a physical job abroad, while an invented US salary estimate
    #      made it look earn-now. "Somewhere specific" beats "maybe remote":
    #      treat it as located there until proven otherwise. Locations that say
    #      remote are deferred to the remote rules below.
    if (not loc_is_vague and loc_l
            and not _us_hit(loc_l) and not _US_NAME.search(loc_l)
            and not _REMOTE_WORD.search(loc_l)
            and not _WORK_MODE.search(loc_l)
            and not _REGION_LABEL.search(loc_l)
            and not _US_PREFIX.search(loc_l)):
        return Place("UNKNOWN", "foreign", None, False,
                     f'The location field names "{location.strip()}", which is not a '
                     f'US place we recognise. Treat as physically located there '
                     f'until proven otherwise.', "location",
                     f'Named location "{location.strip()}" is not a confirmed US '
                     f'place; would need verification or relocation')

    # 8. Remote word with no country anywhere. Common, and worth surfacing, but
    #    honestly labelled rather than assumed domestic.
    if remote_flag or _REMOTE_WORD.search(hay):
        if (US_AUTH.search(desc)
                and (loc_is_vague or _us_hit(loc_l) or _US_NAME.search(loc_l))):
            return Place("US", "remote_us", None, True,
                         "Remote; the posting's benefits and authorization language is "
                         "US (W-2, 401(k) or E-Verify).", "description")
        return Place("UNKNOWN", "remote_unclear", None, True,
                     "Says remote but never names a country. Confirm US eligibility "
                     "before applying.", "remote scope")

    return Place("UNKNOWN", "remote_unclear", None, True,
                 f'Location "{location or "not stated"}" could not be resolved.',
                 "unresolved")


# Location score, 0-100. Feeds the *fit* half of the grade and never the odds half:
# where a job is affects whether he wants it, not whether they would hire him.
SCOPE_SCORE = {
    "home": 100, "remote_us": 100, "remote_unclear": 62,
    "us_anchored": 34, "remote_foreign": 6, "foreign": 0,
}


def location_score(place: Place) -> int:
    return SCOPE_SCORE.get(place.scope, 50)
