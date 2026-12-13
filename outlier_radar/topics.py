"""Optional topic filters.

Each topic has a regex for video titles and one for channel names. A video gets a topic when its title
matches; a channel gets it when its name matches or when at least SHARE of its scanned titles match.
All topics are visible by default: hide the ones you do not care about in Settings.

Add your own topic by adding an entry to TOPICS. Keep the patterns narrow: a broad word
("build", "city", "war") catches far more than you expect.
"""
import re

SHARE = 0.3          # share of a channel's titles that makes the whole channel belong to a topic


def rx(p):
    return re.compile(p, re.I)


TOPICS = {
    "music": {
        "label": "Music videos, lyrics, remixes",
        "video": rx(r"official (music )?video|official audio|official mv|\bmv\b|lyrics? video|\blyrics\b|"
                    r"visuali[sz]er|\((audio|official)\)|\bft\.|\bfeat\.|music video|live performance|"
                    r"\bremix\b|\bslowed\b|sped up|full album"),
        "channel": rx(r"vevo|- topic$|\brecords\b|\bmusic\b"),
    },
    "trailer": {
        "label": "Trailers and teasers",
        "video": rx(r"\btrailers?\b|\bteasers?\b|in theaters|in cinemas|now streaming|tv spot|official clip"),
        "channel": rx(r"trailers?|movieclips|\bfandango\b"),
    },
    "kids": {
        "label": "Kids content (cartoons, toys, nursery rhymes)",
        "video": rx(r"nursery rhymes?|for kids|kids songs?|\bbaby shark\b|cocomelon|toy (unboxing|review)|"
                    r"learn colou?rs|abc song|bedtime stor(y|ies)|\bpeppa\b|paw patrol"),
        "channel": rx(r"\bkids?\b|kids tv|nursery|\bbaby\b|toddler|cocomelon|cartoon|\btoys?\b|preschool|kidz|"
                      r"children|fairy ?tales?|lullab"),
    },
    "sport": {
        "label": "Sport matches and highlights",
        "video": rx(r"premier league|champions league|la liga|bundesliga|serie a\b|ligue 1|\bnba\b|\bnfl\b|"
                    r"\bnhl\b|\bmlb\b|\bufc\b|\bwwe\b|highlights|all goals|match report|full match|post-?match"),
        "channel": rx(r"\bsports?\b|football club|\bfc\b|\bnba\b|\bnfl\b|\bufc\b|\bwwe\b"),
    },
    "ambient": {
        "label": "Ambient, sleep, lofi, multi-hour background",
        "video": rx(r"\bambien(ce|t)\b|relax(ing|ation)?\b|\bsleep\b|\bjazz\b|\blo-?fi\b|rain sounds|"
                    r"white noise|brown noise|\b([3-9]|1\d|2\d)\s*(hours?|hrs?) of\b|meditation|fireplace|asmr"),
        "channel": rx(r"\bjazz\b|lo-?fi|ambien(ce|t)|relax|sleep|\bchill\b|cozy|meditation|asmr|soundscape"),
    },
    "podcast": {
        "label": "Podcasts and interviews",
        "video": rx(r"\bpodcast\b|\bep(isode)?\.? ?\d+\b.*\|| interview\b|in conversation with|full episode"),
        "channel": rx(r"podcast|interview|\bpod\b"),
    },
    "react": {
        "label": "Reactions",
        "video": rx(r"\breact(s|ion|ing)?\b"),
        "channel": rx(r"\breacts?\b|reactions?"),
    },
    "clips": {
        "label": "TV, movie and cartoon clips, compilations",
        "video": rx(r"best (scenes|moments)|funniest moments|try not to laugh|compilation|full episodes?|"
                    r"season \d+ episode \d+|\bs\d{1,2}e\d{1,2}\b"),
        "channel": rx(r"movie ?clips|movie scenes|best scenes|tv clips|full episodes|adult swim|sitcom"),
    },
    "news": {
        "label": "News, TV networks, big brands",
        "video": rx(r"\bbreaking news\b|\blive news\b|news live|\bnightly news\b|press conference"),
        "channel": rx(r"\bnews\b|\b(bbc|cnn|nbc|abc news|cbs|fox news|sky news|msnbc|cnbc|espn|hbo|netflix|"
                      r"disney|pixar|marvel|warner bros|sony|microsoft|apple|google|samsung|nvidia|amazon|"
                      r"prime video|paramount|nasa|pbs|national geographic|discovery|bloomberg|reuters|"
                      r"al jazeera|dw|france 24|the guardian|new york times|wall street journal|"
                      r"washington post|forbes|business insider|tedx?|vogue|wired|buzzfeed|ign|gamespot|"
                      r"playstation|xbox|nintendo|ubisoft|electronic arts|rockstar games|bethesda|"
                      r"riot games|epic games|blizzard|nfl|nba|mlb|nhl|ufc|wwe|fifa|uefa|"
                      r"tonight show|jimmy kimmel|daily show|saturday night live|comedy central|mtv|"
                      r"nickelodeon|cartoon network)\b|\b(official|corporation|inc\.?|ltd|university)$"),
    },
}

LABELS = {k: v["label"] for k, v in TOPICS.items()}
LABELS["short"] = "Short videos (under 4 minutes) and Shorts"
LABELS["ads"] = "Probably paid promotion (likes under 0.15% of views)"
SHORT_SEC = 4 * 60


def video_topics(title, seconds=0):
    out = [k for k, t in TOPICS.items() if t["video"].search(title or "")]
    if 0 < (seconds or 0) < SHORT_SEC:
        out.append("short")
    return out


def channel_topics(name, titles):
    titles = [t for t in titles if t]
    out = []
    for k, t in TOPICS.items():
        share = sum(1 for x in titles if t["video"].search(x)) / len(titles) if titles else 0
        if t["channel"].search(name or "") or share >= SHARE:
            out.append(k)
    return out
