import re


_EMOTION_PATTERNS = tuple(
    (emotion, re.compile(rf"\b(?:{cues})\b", re.IGNORECASE))
    for emotion, cues in (
        ("amused", r"rire|a?(?:ha){2,}|(?:ah){2,}|drôles?|amusante?s?"),
        (
            "happy",
            r"contente?s?|heureux|heureuses?|ravie?s?"
            r"|ça (?:me )?fait (?:très |vraiment )?plaisir|quel plaisir",
        ),
        ("surprised", r"wow|surprises?|étonnée?s?"),
        ("thoughtful", r"je pense|intéressante?s?|réfléchir"),
        ("sad", r"tristes?|désolée?s?|ça me fait de la peine"),
        ("worried", r"peurs?|inquiets?|inquiètes?|stressée?s?"),
        ("happy", r"super"),
        ("surprised", r"oh"),
    )
)


def detect_emotion(text: str | None) -> str:
    """Détecte une expression à partir des mots ou tournures de la réponse."""
    if text:
        for emotion, pattern in _EMOTION_PATTERNS:
            if pattern.search(text):
                return emotion
    return "neutral"
