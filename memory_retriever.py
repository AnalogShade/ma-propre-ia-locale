import re
from collections import Counter
from dataclasses import dataclass
from math import fsum

from config import CORE_MEMORY_IDS, MAX_RETRIEVED_FACTS, MIN_MEMORY_SCORE
from memory_rules import ASSISTANT, EPISODES, FACTS, PERSPECTIVES, USER, canonical_key, normalize, owner_hints, profile_topics


STOP_WORDS = {
    "le", "la", "les", "de", "un", "une", "des", "est", "son", "ses", "ton", "tes", "je",
    "tu", "il", "elle", "nous", "vous", "mon", "ma", "mes", "ta", "sa", "toi", "moi", "me",
    "dans", "sur", "avec", "par", "pour", "en", "qui", "que", "quoi", "dont", "ou", "mais",
    "et", "donc", "or", "ni", "car", "ne", "pas", "se", "ce", "cet", "cette", "ces", "ca",
    "du", "au", "aux", "parce", "ont", "sont", "as", "sais", "sait", "quelle", "quelles",
    "quel", "quels", "peux", "pourrais", "dis", "donner", "comment", "veux", "faire", "tres",
    "bonjour", "bonsoir", "salut", "merci", "vas", "va", "allez", "bien",
    "the", "an", "and", "or", "but", "if", "then", "so", "to", "of", "in", "on", "at", "by",
    "with", "for", "from", "about", "as", "into", "through", "after",
}
_KEYWORD_FORMS = {
    "musical": "musique", "musicale": "musique", "musicaux": "musique", "instruments": "instrument",
    "preferee": "prefere", "preferes": "prefere", "preferees": "prefere", "preference": "prefere",
}
_PERSONAL_OVERVIEW = re.compile(
    r"\b(?:(?:parle(?:s|r)?|raconte(?:s|r)?) (?:moi )?(?:un peu )?de toi|"
    r"(?:sais(?: tu)?|connais(?: tu)?) (?:a propos de|au sujet de|sur|de) toi|"
    r"qui es tu|tu es qui)\b"
)
_SHARED_OVERVIEW = re.compile(
    r"\b(?:de quoi (?:on a parle|tu te souviens)|nos (?:conversations|discussions|echanges|souvenirs)|"
    r"quels? souvenirs? (?:as tu|tu as))\b"
)


def extract_keywords(text: str) -> set[str]:
    return {_KEYWORD_FORMS.get(word, word) for word in normalize(text).split() if len(word) > 1 and word not in STOP_WORDS}


@dataclass
class RetrievedContext:
    injected_facts: list[dict]
    ignored_count: int
    keywords_detected: list[str]
    debug_details: list[dict]


class MemoryRetriever:
    def _normalize_memories(self, memory_sources, *, include_withdrawn=False):
        """Traite les variantes de clé des profils sans réécrire les anciens fichiers."""
        fiches = []
        memory_index = memory_sources.get("index", {})
        for category, default_tag in ((USER, "user"), (ASSISTANT, "assistant")):
            profile = memory_sources.get(category, {})
            index = memory_index.get(category, {})
            by_key = {}
            for key, value in profile.items():
                if not isinstance(value, (str, bool, int, float)) or not str(value).strip():
                    continue
                canonical = canonical_key(category, key, str(value))
                if not canonical:
                    continue
                # Une clé explicite prime sur un alias historique de description physique.
                if canonical in by_key and key != canonical:
                    continue
                indexed = index.get(key, index.get(canonical, {}))
                if (indexed.get("superseded") or indexed.get("withdrawn")) and not include_withdrawn:
                    continue
                tags = extract_keywords(f"{key} {canonical} {value}") | set(indexed.get("terms", ())) | {default_tag}
                label = f"{canonical.replace('_', ' ')} : {value}"
                evidence = indexed.get("evidence")
                if isinstance(evidence, str) and evidence:
                    label += f" (propos de l’humain : « {evidence} »)"
                by_key[canonical] = {
                    "id": f"{category}_{canonical}", "key": canonical, "category": category,
                    "tags": tags, "importance": 1, "value": str(value),
                    "text": label, "nature": indexed.get("nature"), "scope": indexed.get("scope"),
                }
            fiches.extend(by_key.values())

        for category, source in ((FACTS, "facts"), (PERSPECTIVES, PERSPECTIVES), (EPISODES, EPISODES)):
            index = memory_index.get(category, {})
            for key, fact in memory_sources.get(source, {}).items():
                if not isinstance(fact, dict) or not key.strip():
                    continue
                value = fact.get("value")
                if not isinstance(value, str) or not value.strip():
                    continue
                count = fact.get("count", 1)
                importance = min(max(count, 1), 5) if category == FACTS and isinstance(count, int) else 1
                record = index.get(key, {})
                if (record.get("superseded") or record.get("withdrawn")) and not include_withdrawn:
                    continue
                message_id = record.get("message_id", 0)
                key_terms = extract_keywords(key)
                text_terms = extract_keywords(value) | key_terms
                human_terms = key_terms
                if category == EPISODES:
                    # Un épisode peut contenir une supposition dans la réplique d’Anna.
                    # Le titre et les propos de l’humain servent de points d’entrée au rappel.
                    excerpt, separator, _ = value.partition("→")
                    if separator:
                        human_terms = extract_keywords(excerpt)
                fiches.append({
                    "id": f"{category}_{key}", "key": key, "category": category,
                    "tags": text_terms | set(record.get("terms", ())),
                    "text_terms": text_terms, "human_terms": human_terms,
                    "importance": importance, "value": value, "text": f"{key.replace('_', ' ')} : {value}",
                    "message_id": message_id if isinstance(message_id, int) else 0,
                    "nature": record.get("nature"), "scope": record.get("scope"),
                })
        return fiches

    def retrieve(self, user_message, memory_sources, *, previous_query="", include_continuity=False,
                 include_withdrawn=False):
        """Sélectionne les faits avec un indice de sujet et une correspondance de contenu."""
        fiches = self._normalize_memories(memory_sources, include_withdrawn=include_withdrawn)
        assistant_name = str(memory_sources.get(ASSISTANT, {}).get("nom", "Anna"))
        text = normalize(user_message)
        topics = profile_topics(user_message)
        owners = owner_hints(user_message, topics, assistant_name)
        query_keywords = extract_keywords(user_message) | extract_keywords(" ".join(topics))

        short_follow_up = text.replace(normalize(assistant_name), "toi") if assistant_name else text
        if previous_query and re.fullmatch(r"(?:et |pour |et pour )?(?:toi|moi)(?: alors)?", short_follow_up):
            topics = profile_topics(previous_query)
            query_keywords.update(extract_keywords(previous_query))
            query_keywords.update(extract_keywords(" ".join(topics)))

        personal_overview = not topics and bool(_PERSONAL_OVERVIEW.search(text))
        shared_overview = not topics and bool(_SHARED_OVERVIEW.search(text))
        if personal_overview:
            owners = {ASSISTANT}
        overview = personal_overview or (len(owners) == 1 and bool(re.search(
            r"\b(?:sais (?:tu )?|connais (?:tu )?|souviens tu) (?:de |sur |a propos de )?(?:moi|toi)\b",
            text,
        )))
        core = [fact for fact in fiches if fact["id"] in CORE_MEMORY_IDS]
        scoped = len(owners) == 1
        scored = []
        for fact in fiches:
            if fact["id"] in CORE_MEMORY_IDS:
                continue
            category = fact["category"]
            scope = fact.get("scope")
            if isinstance(scope, str) and scope.startswith("fiction:"):
                frame = scope.partition(":")[2]
                if f" {frame} " not in f" {text} ":
                    continue
            owner = ASSISTANT if category == PERSPECTIVES else category
            if scoped and owner not in owners and (category not in (FACTS, EPISODES) or topics):
                continue
            if include_continuity and category == EPISODES and not shared_overview:
                if not query_keywords & fact["human_terms"]:
                    continue
            matched_tags = query_keywords & fact["tags"]
            if matched_tags or category in (USER, ASSISTANT):
                matchable_text = fact["text_terms"] if "text_terms" in fact else extract_keywords(fact["text"])
                matched_text = query_keywords & matchable_text
            else:
                matched_text = set()
            topic_match = fact["key"] in topics and category in (USER, ASSISTANT)
            if not (matched_tags or matched_text or topic_match or (overview and category in owners)):
                continue
            score = len(matched_tags) * 3 + len(matched_text) * 2 + fact["importance"]
            reasons = []
            if matched_tags:
                reasons.append("tags: " + ", ".join(sorted(matched_tags)))
            if matched_text:
                reasons.append("texte: " + ", ".join(sorted(matched_text)))
            if owner in owners:
                score += 1
                reasons.append(f"catégorie {category}")
            if topic_match:
                score += 5
                reasons.append("attribut demandé")
            if score >= MIN_MEMORY_SCORE:
                matched = matched_tags | matched_text
                direct_match = (
                    topic_match or (overview and category in owners)
                    or bool(matched & extract_keywords(fact["key"]))
                )
                scored.append((score, fact, reasons, matched, direct_match))

        scored.sort(key=lambda item: (item[4], item[0], item[1]["importance"]), reverse=True)
        # Un terme partagé entre plusieurs fiches apporte un indice fractionnaire.
        # Le filtre de dialogue laisse les recherches de gestion de mémoire plus larges.
        occurrences = Counter(term for _, _, _, matched, _ in scored for term in matched)
        selected = [
            (score, fact, reasons) for score, fact, reasons, matched, direct_match in scored
            if not include_continuity or direct_match or fsum(1 / occurrences[term] for term in matched) >= 1
        ][:MAX_RETRIEVED_FACTS]
        injected = [*core, *(fact for _, fact, _ in selected)]
        details = [{"id": fact["id"], "score": score, "reasons": reasons} for score, fact, reasons in selected]
        if include_continuity and (personal_overview or shared_overview):
            for category, limit in ((PERSPECTIVES, 2 if personal_overview else 0),
                                    (EPISODES, 2 if shared_overview else 0)):
                remaining = limit - sum(fact["category"] == category for fact in injected)
                if remaining <= 0:
                    continue
                candidates = sorted(
                    (fact for fact in fiches if fact["category"] == category and fact not in injected
                     and not (fact.get("scope") or "").startswith("fiction:")),
                    key=lambda fact: fact["message_id"], reverse=True,
                )
                for fact in candidates[:remaining]:
                    injected.append(fact)
                    details.append({"id": fact["id"], "score": 0, "reasons": ["aperçu demandé"]})
        return RetrievedContext(
            injected, len(fiches) - len(injected), sorted(query_keywords),
            details,
        )
