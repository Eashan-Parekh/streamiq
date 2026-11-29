"""Per-message signals: emotes, shared phrases and audience reaction types."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.chat.schemas import ChatMessage

# Common global, BTTV, FFZ and 7TV emote names. Used when a log carries no emote data.
KNOWN_EMOTES = frozenset(
    """Kappa KappaPride Keepo PogChamp Pog POG PogU POGGERS Poggers LUL LULW OMEGALUL KEKW KEK KEKL
    monkaS monkaW monkaGIGA Sadge widepeepoHappy peepoHappy peepoSad PepeLaugh Pepega PepeHands
    FeelsBadMan FeelsGoodMan FeelsStrongMan Clap EZ GIGACHAD Aware Susge COPIUM Copium HOPIUM
    HeyGuys NotLikeThis BibleThump Kreygasm ResidentSleeper TriHard WutFace DansGame 4Head SMOrc
    CoolStoryBob Jebaited SeemsGood VoteYea VoteNay catJAM pepeJAM HYPERS PauseChamp WeirdChamp
    ICANT Clueless LETSGO LETSGOO AYAYA NODDERS NOPERS xdd xD KKona OOOO WAYTOODANK modCheck""".split()
)
_PREFIXED_EMOTE = re.compile(r"^[a-z]{3,}\d*[A-Z][A-Za-z0-9]*$")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")

REACTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "laughter": re.compile(
        r"\b(?:lo+l|lma+o+|lmfa+o+|rofl|kekw?|omegalul|lulw?|icant|(?:ha){2,}h?|(?:ah){3,}a?)\b|💀|😂|🤣|\w+(?:Laugh|LUL|Lol)\b",
        re.IGNORECASE,
    ),
    "hype": re.compile(
        r"^(?:w+|dub)(?:\s+(?:w+|dub))*[!\s]*$|\b(?:pog\w*|let'?s+ g+o+|lfg+|holy|insane|clutch|goated|cracked|huge|sheesh|ww+)\b|🔥|\w+(?:Hype|Pog|W)\b",
        re.IGNORECASE,
    ),
    "shock": re.compile(
        r"\b(?:omg+|omfg|wtf+|wth|no way|noway|bro what|what the|nah+ (?:bro|man|no)|aint no way|monka\w*)\b|[?!]{3,}|^\?+$|😱|😳|\bWutFace\b",
        re.IGNORECASE,
    ),
    "negative": re.compile(r"^l+(?:\s+l+)*[!\s]*$|\b(?:rip|throw(?:ing|n)?|choked?|sadge|washed)\b", re.IGNORECASE),
    "clip request": re.compile(r"\bclip(?: (?:it|that)|ped)?\b|!clip\b", re.IGNORECASE),
}


@dataclass(slots=True)
class MessageSignals:
    message: ChatMessage
    user: str
    emotes: tuple[str, ...]
    phrase: str
    reactions: tuple[str, ...]


def find_emotes(message: ChatMessage, channel: str | None) -> tuple[str, ...]:
    """Platform emote names plus recognizable third-party and channel emotes."""
    found = list(message.emotes)
    reported = set(found)
    prefix = (channel or message.channel or "")[:5].lower()
    for token in message.text.split():
        if token in reported:
            continue
        if token in KNOWN_EMOTES or _PREFIXED_EMOTE.match(token) or (
            prefix and len(token) > len(prefix) and token.startswith(prefix) and token[len(prefix):] != token[len(prefix):].lower()
        ):
            found.append(token)
    found.extend(_EMOJI.findall(message.text))
    return tuple(found)


# Characters chat clients append to bypass duplicate-message filters.
_INVISIBLE = re.compile("[\u034f\u180e\u200b-\u200f\u2060-\u2064\ufeff\U000e0000-\U000e007f]")


def visible_text(text: str) -> str:
    return _INVISIBLE.sub("", text).strip()


def normalize_phrase(text: str) -> str:
    """Collapse copy-paste variants: case, spacing, stretched letters, repeated words."""
    words = re.sub(r"(.)\1{2,}", r"\1\1", visible_text(text).casefold()).split()
    collapsed = [w for i, w in enumerate(words) if i == 0 or w != words[i - 1]]
    return " ".join(collapsed)[:80]


def extract(message: ChatMessage, channel: str | None = None) -> MessageSignals:
    reactions = tuple(name for name, pattern in REACTION_PATTERNS.items() if pattern.search(message.text))
    return MessageSignals(
        message=message,
        user=message.username.casefold(),
        emotes=find_emotes(message, channel),
        # Bot commands repeat constantly and are not audience reactions.
        phrase="" if message.text.startswith("!") else normalize_phrase(message.text),
        reactions=reactions,
    )
