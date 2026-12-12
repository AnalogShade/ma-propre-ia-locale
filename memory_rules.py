import re
import unicodedata
from dataclasses import dataclass


USER = "user_profile"
ASSISTANT = "assistant_profile"
FACTS = "long_term_facts"
PERSPECTIVES = "assistant_perspectives"
EPISODES = "conversation_episodes"
MEMORY_CATEGORIES = (USER, ASSISTANT, FACTS, PERSPECTIVES, EPISODES)
MEMORY_NATURES = ("fact", "preference", "convention", "hypothesis", "perspective", "episode")
MEMORY_SCOPES = ("durable", "fiction", "turn")
MEMORY_OPERATIONS = ("record", "correct", "withdraw")


def normalize(text: str) -> str:
    """Uniformise accents, apostrophes et séparateurs pour comparer du français transcrit."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(re.findall(r"[^\W_]+", folded))


_PROFILE_ALIASES = {
    "cheveux": ("cheveux", "chevelure", "couleur cheveux", "couleur des cheveux", "hair", "hair color", "hair colour"),
    "yeux": ("yeux", "couleur yeux", "couleur des yeux", "eye color", "eye colour"),
    "prénom": ("prenom", "first name", "given name"),
    "nom": ("nom", "name", "nom complet", "full name"),
    "voix": ("voix", "timbre de voix", "voice"),
    "âge": ("age",),
    "anniversaire": ("anniversaire", "date de naissance", "birthday"),
    "adresse": ("adresse", "adresse postale", "address"),
    "lieu_de_résidence": ("lieu de residence", "ville de residence", "ville", "residence", "domicile", "location"),
}
_SLOTS_BY_ALIAS = {alias: slot for slot, aliases in _PROFILE_ALIASES.items() for alias in aliases}
_LEGACY_PHYSICAL_KEYS = {"apparence", "caracteristique physique", "trait physique", "physical characteristic", "physical trait"}
_HAIR_ONLY = re.compile(
    r"(?:les |des )?(?:cheveux|chevelure) (?:de couleur )?"
    r"(?:(?:bleu|vert|roux|rousse|brun|blond|blanc|chatain|noir|marron|gris|violet|rose|rouge|colore|court|long)(?:e?s?)\s*)+"
)


def canonical_key(category: str, key: str, value: str = "") -> str:
    """Donne une clé stable aux attributs connus et aux variantes orthographiques."""
    plain = normalize(key)
    if category != FACTS:
        if plain in _LEGACY_PHYSICAL_KEYS and _HAIR_ONLY.fullmatch(normalize(value)):
            return "cheveux"
        if plain in _SLOTS_BY_ALIAS:
            return _SLOTS_BY_ALIAS[plain]
    return plain.replace(" ", "_")


def profile_topics(text: str) -> set[str]:
    words = set(normalize(text).split())
    return {slot for alias, slot in _SLOTS_BY_ALIAS.items() if set(alias.split()) <= words}


def owner_hints(text: str, topics: set[str], assistant_name: str, *, strict: bool = False) -> set[str]:
    """Détecte qui possède le trait, même lorsque « tu sais » précède « mes cheveux »."""
    plain = normalize(text)
    name = normalize(assistant_name)
    aliases = [alias for alias, slot in _SLOTS_BY_ALIAS.items() if slot in topics]
    if aliases:
        terms = "(?:" + "|".join(map(re.escape, sorted(aliases, key=len, reverse=True))) + ")"
        pronouns = {
            USER: r"(?:mon|ma|mes)\s+(?:couleur\s+(?:de\s+(?:mes\s+)?|des\s+))?",
            ASSISTANT: r"(?:ton|ta|tes|votre|vos)\s+(?:couleur\s+(?:de\s+(?:tes\s+)?|des\s+))?",
        }
        owners = {owner for owner, prefix in pronouns.items() if re.search(rf"\b{prefix}{terms}\b", plain)}
        if name and re.search(rf"\b{terms}\s+(?:(?:sont|est)\s+)?(?:d|de)\s+{re.escape(name)}\b", plain):
            owners.add(ASSISTANT)
        if name and re.search(rf"\b{re.escape(name)}\s+(?:a|porte)\s+(?:les |des |la |le )?{terms}\b", plain):
            owners.add(ASSISTANT)
        if name and re.search(rf"\b(?:ceux|celles)\s+(?:d|de)\s+{re.escape(name)}\b", plain):
            owners.add(ASSISTANT)
        for owner, subject in ((USER, r"j ai|je porte|je suis"), (ASSISTANT, r"tu as|tu aies|tu portes|tu es|ton avatar (?:a|ait)")):
            if re.search(rf"\b(?:{subject})\s+(?:(?:maintenant|desormais|toujours)\s+)?(?:(?:les|des|un|une|la|le)\s+)?{terms}\b", plain):
                owners.add(owner)
        if owners:
            return owners
        if strict or re.search(rf"\b{terms}\s+(?:d|de|du)\s+(?:mon|ma|mes|ton|ta|tes|la|le|l)\b", plain):
            return set()
    owners = set()
    if re.search(r"\b(?:mon|ma|mes|moi|j ai|j aime|j adore|je prefere|je deteste|je suis|je m appelle)\b", plain):
        owners.add(USER)
    name_is_subject = name and f" {name} " in f" {plain} " and (plain == name or not plain.startswith(name + " ") or not owners)
    if re.search(r"\b(?:ton|ta|tes|toi|votre|vos|tu as|tu es|tu preferes|tu t appelles)\b", plain) or name_is_subject:
        owners.add(ASSISTANT)
    return owners


@dataclass(frozen=True)
class MemoryIntent:
    action: str = "auto"
    target: str = ""

    @property
    def explicit(self) -> bool:
        return self.action != "auto"

    @property
    def refers_back(self) -> bool:
        return not self.target or bool(re.fullmatch(
            r"(?:ca|cela|ceci|le|ce que (?:je|tu|on) vien(?:s|t) de (?:dire|voir|discuter))"
            r"(?: (?:pour plus tard|pour la prochaine fois|s il te plait))?",
            self.target,
        ))


@dataclass(frozen=True)
class MemoryPlan:
    memories: list[dict]
    followup: str = ""


_MEMORY_INTENTS = (
    ("private", r"(?:ne |n )?(?:(?:t |te )?en |l |le |la )?(?:enregistres?|memorises?|retiens|retiennes|retient|notes?|gardes?|souviens)\b(?: (?:ca|ceci|cela|surtout|vraiment))* (?:pas|jamais)\b"),
    ("private", r"je ne veux pas que (?:tu|t) (?:enregistres|memorises|retiennes|notes|gardes)\b"),
    ("private", r"(?:garde|gardes) (?:ca|ceci|cela) (?:entre nous|pour toi)\b"),
    ("remember", r"(?:souviens toi|te souvenir|rappelle toi|te rappeler|retiens|retienne|retiennes|retenir|memorise|memorises|memoriser|n oublie pas|prends note)(?: (?:en|dans ta) memoire)?\b"),
    ("remember", r"(?:garde|gardes|garder|enregistre|enregistres|enregistrer|note|notes|noter)\s+(?:(?:ca|cela|ceci|l information)\s+)?(?:en memoire|dans ta memoire|en tete|pour (?:plus tard|la prochaine fois)|que)\b"),
    ("remember", r"(?:note|notes|noter|enregistre|enregistres|enregistrer)(?=\s+(?:ca|cela|ceci)\b)"),
    ("forget", r"(?:oublie|oublies|oublier)(?=\s|$)"),
    ("forget", r"(?:efface|effaces|effacer|supprime|supprimes|supprimer|retire|retires|retirer)\s+(?:de ta memoire\b|(?=.{1,160}\bde ta memoire\b))"),
    ("correct", r"(?:corrige|corriges|corriger|modifie|modifies|changer|change|changes|mets a jour|mettre a jour)\s+(?=(?:.{0,80}\b(?:souvenir|memoire|fiche|profil|ce que tu sais|ce que tu as retenu)\b|ma couleur|mes cheveux|mon prenom|mon nom|ta couleur|tes cheveux|ton prenom|ton nom)\b)"),
)


def memory_intent(text: str, assistant_name: str) -> MemoryIntent:
    """Reconnaît une demande adressée à Anna, à l’extérieur d’une citation ou d’un récit."""
    if text.lstrip().startswith(('"', '«', '“', '`')):
        return MemoryIntent()
    plain = normalize(text)
    unquoted = normalize(re.sub(r'«[^»]*»|"[^"]*"|“[^”]*”', "", text))
    if re.search(r"\b(?:ne |n )(?:(?:me |le |la |l )?)(?:enregistre|memorise|retiens|note|garde)(?: (?:ca|cela|ceci))? pas\b", unquoted):
        return MemoryIntent("private")
    prefix = normalize(assistant_name)
    if prefix:
        plain = re.sub(rf"^{re.escape(prefix)}\s+", "", plain)
    plain = re.sub(r"^(?:s il te plait|pour la prochaine fois)\s+", "", plain)
    plain = re.sub(r"^(?:pense a|ca (?=retiens|memorise|note))\s*", "", plain)
    plain = re.sub(
        r"^(?:est ce que )?(?:peux tu|pourrais tu|tu peux|tu pourrais|je veux que tu|j aimerais que tu|j aimerais que t)\s+",
        "",
        plain,
    )
    for action, pattern in _MEMORY_INTENTS:
        match = re.match(pattern, plain)
        if match:
            target = re.sub(r"^(?:toi |bien )?(?:de |que )?", "", plain[match.end():].strip())
            return MemoryIntent(action, target)
    return MemoryIntent()


_TRIVIAL = {
    "merci beaucoup", "merci anna", "d accord", "c est bon", "ca marche", "bien recu", "je comprends",
    "comment ca va", "fais le", "vas y", "bonne nuit", "oui bien sur", "merci de ton aide",
    "bonjour anna", "salut anna", "bonsoir anna",
}


def expresses_perspective(text: str) -> bool:
    return bool(re.search(
        r"\b(?:j (?:aime|adore|apprecie|ai un faible|ai tendance|y vois)|"
        r"je (?:prefere|choisirais|penche|reviens|trouve|pense|crois|deteste)|"
        r"ce qui m (?:attire|interesse|intrigue|plait|touche)|me (?:plait|parle|touche|intrigue)|pour moi)\b",
        normalize(text),
    ))


def should_learn(text: str, *, reply: str = "") -> bool:
    """Les questions seules comptent si la réponse peut contenir un goût ou un point de vue."""
    plain = normalize(text)
    if len(plain.split()) < 2 or plain in _TRIVIAL or text.lstrip().startswith(("/", "```", '"', '«', '“')):
        return False
    if re.match(r"^(?:imagine|supposons|dans cette (?:histoire|fiction)|pour (?:cet exemple|(?:une|cette) histoire|(?:un|ce) jeu de role))\b", plain):
        return False
    if re.match(r"^(?:ouvre|ferme|recharge|affiche|lis|liste|cherche|edite|cree) (?:moi )?(?:le |les |un |ce |ces )?(?:fichiers?|dossiers?|projets?|repertoire)\b", plain):
        return False
    if text.rstrip().endswith("?"):
        has_statement = re.search(r"[.!]\s+\S", text) or (
            re.match(r"^(?:je|j|mon|ma|mes|ton|ta|tes)\b", plain) and re.search(r"[,;]\s+\S", text)
        )
        return bool(has_statement) or expresses_perspective(reply)
    return True


def personal_evidence(evidence: str, category: str, key: str, assistant_name: str, literal_value: set[str]) -> bool:
    """Associe une valeur à la bonne proposition, même quand Gemma cite la phrase entière."""
    physical_trait = key in {"cheveux", "yeux"}

    def owners_in(span):
        topics = {key} if physical_trait else profile_topics(span)
        return owner_hints(span, topics, assistant_name, strict=physical_trait)

    def value_in(span):
        plain = normalize(span)
        if physical_trait and re.search(r"\b(?:je voudrais|j aimerais|imagine|supposons|si j avais|si tu avais)\b", plain):
            return False
        return literal_value <= set(plain.split())

    owners = owners_in(evidence)
    if owners == {category} or (not owners and not physical_trait):
        return value_in(evidence)
    if category not in owners:
        return False

    other_subject = r"moi|toi|je|j|tu|mon|ma|mes|ton|ta|tes|vos|votre"
    name = normalize(assistant_name)
    if name:
        other_subject += "|" + re.escape(name)
    clauses = re.split(r"[.!?;]+", evidence)
    for clause in clauses:
        parts = re.split(rf"\s+(?:et|mais|alors que|tandis que)\s+(?=(?:{other_subject})\b)", normalize(clause))
        for part in parts:
            if owners_in(part) == {category} and value_in(part):
                return True
    return False


def incidental_evidence(evidence: str) -> bool:
    """Écarte les anecdotes sur des tiers et les états passagers en apprentissage automatique."""
    plain = normalize(evidence)
    clock_text = normalize(re.sub(r"(?<=\d):(?=\d)", " h ", evidence)) if ":" in evidence else plain
    if re.fullmatch(
        r"(?:il est|on est|nous sommes|c est) (?:(?:deja|encore|actuellement) )?"
        r"(?:(?:le )?(?:matin|soir|midi|minuit|tard|tot)|(?:l )?apres midi|"
        r"\d{1,2} ?(?:h|heures?)(?: ?\d{1,2})?)(?: ici| chez moi)?",
        clock_text,
    ):
        return True
    if re.match(r"^(?:ma|mon|mes|le|la|un|une) (?:voisins?|voisines?|collegues?|connaissances?)\b", plain):
        return not re.search(r"\b(?:projet|responsable|equipe|mandat|livraison)\b", plain)
    fleeting = re.search(r"\b(?:hier|aujourd hui|ce matin|ce soir|cet apres midi|en ce moment)\b", plain)
    return bool(fleeting and re.search(r"\b(?:j ai (?:mange|bu|dormi)|je suis (?:fatigue|fatiguee|malade|occupe|occupee))\b", plain))
