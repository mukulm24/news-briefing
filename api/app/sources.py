from dataclasses import dataclass


@dataclass(frozen=True)
class DefaultSource:
    source_id: str
    name: str
    feed_url: str
    enabled: bool
    verification_note: str


DEFAULT_SOURCES = (
    DefaultSource(
        "bbc",
        "BBC News",
        "https://feeds.bbci.co.uk/news/rss.xml",
        True,
        "Official RSS endpoint responded successfully during pilot setup.",
    ),
    DefaultSource(
        "reuters",
        "Reuters",
        "",
        False,
        "No verified official RSS URL configured; a candidate endpoint returned 404.",
    ),
    DefaultSource(
        "ap",
        "Associated Press",
        "",
        False,
        "No verified official RSS URL configured; a candidate endpoint returned 403.",
    ),
    DefaultSource(
        "guardian",
        "The Guardian",
        "https://www.theguardian.com/world/rss",
        True,
        "Official RSS endpoint responded successfully during pilot setup.",
    ),
    DefaultSource(
        "times-of-india",
        "Times of India",
        "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
        True,
        "Official RSS endpoint responded successfully during pilot setup.",
    ),
    DefaultSource(
        "al-jazeera",
        "Al Jazeera",
        "https://www.aljazeera.com/xml/rss/all.xml",
        True,
        "Official RSS endpoint responded successfully during pilot setup.",
    ),
    DefaultSource(
        "the-hindu",
        "The Hindu",
        "https://www.thehindu.com/feeder/default.rss",
        True,
        "Official RSS endpoint responded successfully during pilot setup.",
    ),
    DefaultSource(
        "indian-express",
        "The Indian Express",
        "https://indianexpress.com/feed/",
        True,
        "Official RSS endpoint responded successfully during pilot setup.",
    ),
    DefaultSource(
        "ndtv",
        "NDTV",
        "https://feeds.feedburner.com/ndtvnews-top-stories",
        True,
        "RSS endpoint responded successfully during pilot setup.",
    ),
    DefaultSource(
        "economic-times",
        "Economic Times",
        "https://economictimes.indiatimes.com/rssfeedstopstories.cms",
        True,
        "Official RSS endpoint responded successfully during pilot setup.",
    ),
)
