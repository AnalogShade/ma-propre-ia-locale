import re
from dataclasses import dataclass

from config import CORE_MEMORY_IDS, MAX_RETRIEVED_FACTS, MIN_MEMORY_SCORE
from memory_rules import ASSISTANT, FACTS, USER, canonical_key, normalize, owner_hints, profile_topics


STOP_WORDS = {
    "le", "la", "les", "de", "un", "une", "des", "est", "son", "ses", "ton", "tes", "je",
    "tu", "il", "elle", "nous", "vous", "mon", "ma", "mes", "ta", "sa", "toi", "moi", "me",
    "dans", "sur", "avec", "par", "pour", "en", "qui", "que", "quoi", "dont", "ou", "mais",
    "et", "donc", "or", "ni", "car", "ne", "pas", "se", "ce", "cet", "cette", "ces", "ca",
    "du", "au", "aux", "parce", "ont", "sont", "as", "sais", "sait", "quelle", "quelles",
    "quel", "quels", "peux", "pourrais", "dis", "donner", "comment", "veux", "faire", "tres",
    "the", "an", "and", "or", "but", "if", "then", "so", "to", "of", "in", "on", "at", "by",
    "with", "for", "from", "about", "as", "into", "through", "after",
}
_KEYWORD_FORMS = {
    "musical": "musique", "musicale": "musique", "musicaux": "musique", "instruments": "instrument",
    "preferee": "prefere", "preferes": "prefere", "preferees": "prefere", "preference": "prefere",
}


def extract_keywords(text: str) -> set[str]:
    return {_KEYWORD_FORMS.get(word, word) for word in normalize(text).split() if len(word) > 1 and word not in STOP_WORDS}


@dataclass
class RetrievedContext:
    injected_facts: list[dict]
    ignored_count: int
    keywords_detected: list[str]
    debug_details: list[dict]


class MemoryRetriever:
    def _normalize_memories(self, memory_sources):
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
                indexed = index.get(canonical, {})
                tags = extract_keywords(f"{key} {canonical} {value}") | set(indexed.get("terms", ())) | {default_tag}
                label = f"{canonical.replace('_', ' ')} : {value}"
                evidence = indexed.get("evidence")
                if isinstance(evidence, str) and evidence:
                    label += f" (propos de l’humain : « {evidence} »)"
                by_key[canonical] = {
                    "id": f"{category}_{canonical}", "key": canonical, "category": category,
                    "tags": tags, "importance": 1, "value": str(value),
                    "text": label,
                }
            fiches.extend(by_key.values())

        fact_index = memory_index.get(FACTS, {})
        for key, fact in memory_sources.get("facts", {}).items():
            if not isinstance(fact, dict) or not key.strip():
                continue
            value = fact.get("value")
            if not isinstance(value, str) or not value.strip():
                continue
            count = fact.get("count", 1)
            importance = min(max(count, 1), 5) if isinstance(count, int) else 1
            fiches.append({
                "id": f"{FACTS}_{key}", "key": key, "category": FACTS,
                "tags": extract_keywords(f"{key} {value}") | set(fact_index.get(key, {}).get("terms", ())),
                "importance": importance, "value": value, "text": f"{key.replace('_', ' ')} : {value}",
            })
        return fiches

    def retrieve(self, user_message, memory_sources, *, previous_query=""):
        """Sélectionne les faits avec un indice de sujet et une correspondance de contenu."""
        fiches = self._normalize_memories(memory_sources)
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

        overview = len(owners) == 1 and bool(re.search(
            r"\b(?:sais (?:tu )?|connais (?:tu )?|souviens tu) (?:de |sur |a propos de )?(?:moi|toi)\b",
            text,
        ))
        core = [fact for fact in fiches if fact["id"] in CORE_MEMORY_IDS]
        scoped = len(owners) == 1
        scored = []
        for fact in fiches:
            if fact["id"] in CORE_MEMORY_IDS:
                continue
            category = fact["category"]
            if scoped and category not in owners and (category != FACTS or topics):
                continue
            matched_tags = query_keywords & fact["tags"]
            matched_text = query_keywords & extract_keywords(fact["text"])
            topic_match = fact["key"] in topics and category != FACTS
            if not (matched_tags or matched_text or topic_match or (overview and category in owners)):
                continue
            score = len(matched_tags) * 3 + len(matched_text) * 2 + fact["importance"]
            reasons = []
            if matched_tags:
                reasons.append("tags: " + ", ".join(sorted(matched_tags)))
            if matched_text:
                reasons.append("texte: " + ", ".join(sorted(matched_text)))
            if category in owners:
                score += 1
                reasons.append(f"catégorie {category}")
            if topic_match:
                score += 5
                reasons.append("attribut demandé")
            if score >= MIN_MEMORY_SCORE:
                scored.append((score, fact, reasons))

        scored.sort(key=lambda item: (item[0], item[1]["importance"]), reverse=True)
        selected = scored[:MAX_RETRIEVED_FACTS]
        injected = [*core, *(fact for _, fact, _ in selected)]
        return RetrievedContext(
            injected, len(fiches) - len(injected), sorted(query_keywords),
            [{"id": fact["id"], "score": score, "reasons": reasons} for score, fact, reasons in selected],
        )
