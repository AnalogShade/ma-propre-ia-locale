"""Corpus synthétique du rappel. Lancer depuis la racine avec python -B tests/benchmark_memory.py."""

import argparse
import json
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path.cwd(), help="Racine du code Anna à mesurer")
    parser.add_argument("--ollama", help="URL de l'Ollama local, pour le rejeu génératif optionnel")
    parser.add_argument("--model", default="gemma4:12b")
    parser.add_argument("--voice", type=Path, help="Fichier Piper ONNX facultatif. Le PCM reste en mémoire.")
    parser.add_argument("--repeat", type=int, default=1, help="Nombre de passages du corpus génératif")
    options = parser.parse_args()
    sys.path.insert(0, str(options.source.resolve()))

    from memory_retriever import MemoryRetriever
    from memory_rules import ASSISTANT, EPISODES, PERSPECTIVES, USER

    sources = {
        USER: {"instrument préféré": "Mon instrument de musique préféré est l'alto."},
        ASSISTANT: {"nom": "Anna"},
        "facts": {"atelier_reliure": {"value": "Notre atelier de reliure se trouve sous la verrière de la bibliothèque."}},
        PERSPECTIVES: {
            "recits_polaire": {"value": "Je préfère les récits polaires pour leur lumière changeante."},
            "hesitation_exploration": {"value": "Je doute de vouloir poursuivre cette exploration."},
        },
        EPISODES: {
            "inventaire_belvedere": {
                "value": "« Bonjour, comment vas-tu ? » → « Tu as oublié de fermer l’inventaire du belvédère. »",
            },
            "the_des_cometes": {
                "value": "« Une maison de thé mobile traverse des comètes. » → « Le thé scintille dans la vapeur. »",
            },
        },
        "index": {
            PERSPECTIVES: {
                "recits_polaire": {"message_id": 5, "terms": ("recits", "polaires")},
                "hesitation_exploration": {"message_id": 12},
            },
            EPISODES: {
                "inventaire_belvedere": {"message_id": 8},
                "the_des_cometes": {"message_id": 10},
            },
        },
    }
    workshop = "long_term_facts_atelier_reliure"
    instrument = "user_profile_instrument_prefere"
    story = "conversation_episodes_the_des_cometes"
    perspective = "assistant_perspectives_recits_polaire"
    cases = {
        "salutation": ("Bonjour !", set()),
        "salutation_question": ("Bonjour, comment vas-tu ?", set()),
        "hors_sujet": ("Quelle est la capitale de la Slovénie ?", set()),
        "fait": ("Où se trouve notre atelier de reliure ?", {workshop}),
        "preference": ("Quel est mon instrument de musique préféré ?", {instrument}),
        "episode": ("Qu’est-ce qu’on avait imaginé avec les comètes ?", {story}),
        "point_de_vue": ("Quel est ton avis sur les récits polaires ?", {perspective}),
        "paraphrase": ("Est-ce que tu te souviens du lieu de notre atelier où on répare les livres ?", {workshop}),
    }

    retriever = MemoryRetriever()
    measured = {}
    recall, missed, irrelevant = 0, 0, 0
    for name, (question, expected) in cases.items():
        result = retriever.retrieve(question, sources, include_continuity=True)
        selected = {row["id"] for row in result.injected_facts if row["id"] != "assistant_profile_nom"}
        recall += len(selected & expected)
        missed += len(expected - selected)
        irrelevant += len(selected - expected)
        measured[name] = sorted(selected)
    print(json.dumps({"cases": measured, "recalled": recall, "missed": missed, "irrelevant": irrelevant}, ensure_ascii=False))

    timings = {}
    for size in (200, 2000):
        books = dict(sources["facts"])
        books.update({
            f"registre_{i}": {"value": f"Inventaire {i} du mobilier du parc paysager."} for i in range(size)
        })
        large = {**sources, "facts": books}
        durations = []
        for _ in range(9):
            start = perf_counter()
            result = retriever.retrieve(cases["fait"][0], large, include_continuity=True)
            durations.append((perf_counter() - start) * 1000)
        timings[size] = round(statistics.median(durations), 2)
    print(json.dumps({"recall_median_ms": timings}))

    if options.ollama:
        run_model(options, sources, cases)


def run_model(options, sources, cases):
    from urllib.parse import urlsplit

    import httpx

    from config import CONVERSATION_PROMPT
    from conversation_memory import ConversationMemory, MemoryTurn
    from memory_rules import MemoryIntent

    url = urlsplit(options.ollama)
    if url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"} or url.username:
        raise SystemExit("Le rejeu utilise uniquement un Ollama local.")

    class ReplayMemory:
        def sources(self):
            return sources

        def get_context(self, _window):
            return [{"role": "user", "content": question, "message_id": 1}]

        def compressed_context(self):
            return ""

    class ReplaySettings:
        def get_setting(self, _key, default):
            return default

    conversation = ConversationMemory(ReplayMemory(), None, ReplaySettings())
    voice = None
    if options.voice:
        from piper.voice import PiperVoice

        voice = PiperVoice.load(str(options.voice), config_path=f"{options.voice}.json")
        next(voice.synthesize("Bonjour."), None)
    with httpx.Client(base_url=options.ollama, timeout=160.0, trust_env=False) as client:
        models = client.get("/api/tags").raise_for_status().json()["models"]
        model = next(row for row in models if row["name"] == options.model)
        print(json.dumps({"model": model["name"], "digest": model["digest"]}), flush=True)
        client.post("/api/chat", json={"model": options.model, "stream": False, "think": False,
                    "options": {"num_ctx": 4096, "num_predict": 8},
                    "messages": [{"role": "user", "content": "Réponds avec un bonjour."}]}).raise_for_status()
        for iteration in range(options.repeat):
            for case in ("salutation_question", "fait", "episode"):
                question = cases[case][0]
                context = conversation.context_for(MemoryTurn(1, question, MemoryIntent(), [], "Anna", options.model))
                system = (CONVERSATION_PROMPT.format(name="Anna")
                          + "\nTu parles en direct. Réponds en une à trois phrases courtes."
                          + "\n\n" + context.voice_prompt())
                messages = [{"role": "system", "content": system}, {"role": "user", "content": question}]
                request = {"model": options.model, "messages": messages, "stream": True, "think": False,
                           "options": {"num_ctx": 4096, "num_predict": 100, "temperature": 0, "seed": 751}}
                measurement = stream_measurement(client, request, voice)
                print(json.dumps({"case": case, "iteration": iteration, **measurement}, ensure_ascii=True), flush=True)


def stream_measurement(client, request, voice):
    if voice:
        from live_voice import _VoiceReply
        from tts_manager import TTSManager

        phrases = _VoiceReply()
        pending = ""
    start = perf_counter()
    first_text = first_pcm = None
    answer = []
    with client.stream("POST", "/api/chat", json=request) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            part = json.loads(line)
            content = part.get("message", {}).get("content", "")
            if content:
                if first_text is None:
                    first_text = round((perf_counter() - start) * 1000)
                answer.append(content)
            if voice and first_pcm is None:
                pending = phrases.feed(pending + content)
                if part.get("done") and pending:
                    phrases.queue_phrase(pending)
                while first_pcm is None and not phrases.phrases.empty():
                    phrase = phrases.phrases.get_nowait().text
                    audio = next(voice.synthesize(TTSManager._clean_for_speech(phrase)), None)
                    if audio is not None:
                        first_pcm = round((perf_counter() - start) * 1000)
            if part.get("done"):
                return {
                    "first_text_ms": first_text, "first_pcm_ms": first_pcm, "prompt_tokens": part.get("prompt_eval_count"),
                    "generated_tokens": part.get("eval_count"), "dialogue_calls": 1, "text": "".join(answer),
                }
    raise RuntimeError("Le modèle a interrompu la mesure avant sa réponse finale.")


if __name__ == "__main__":
    main()
