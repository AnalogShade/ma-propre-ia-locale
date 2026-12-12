import asyncio
import json
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from agent_controller import AgentController
from live_voice import LiveVoiceSession
from memory_manager import MemoryChange, MemoryManager
from memory_rules import ASSISTANT, EPISODES, FACTS, PERSPECTIVES, USER, MemoryPlan, memory_intent
from stt_manager import LiveTranscription


def proposal(category, key, value, evidence, target=""):
    return {"category": category, "key": key, "value": value, "evidence": evidence, "target": target}


@pytest.fixture
def controller(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ctrl = AgentController()
    ctrl.conversation.quiet_delay = 0
    ctrl.settings.set_setting("enable_compressed_context", False)
    monkeypatch.setattr(ctrl.router, "process_intent", lambda *args, **kw: {"semantic_intent": "CHAT"})
    monkeypatch.setattr(ctrl.engine, "get_response", lambda *args, **kw: "Réponse de test.")

    async def no_learning(*args):
        return []

    monkeypatch.setattr(ctrl.engine, "plan_memory", no_learning)
    yield ctrl
    drain(ctrl)


def drain(ctrl):
    worker = ctrl.conversation._worker
    if worker:
        worker.join(3)
        assert not worker.is_alive()


def voice_session(ctrl, text):
    """Prépare une transcription acceptée et simule la sortie Piper sans matériel audio."""
    def playback_mark(_cancelled):
        mark = Event()
        mark.set()
        return mark

    stt = SimpleNamespace(sample_rate=16000, transcribe_live=lambda _phrase: LiveTranscription(text, 1, 0))
    tts = SimpleNamespace(synthesize_pcm=lambda _text: [([0], 16000)], volume=1)
    audio = SimpleNamespace(write=lambda *args: True, mark_playback=playback_mark)
    session = LiveVoiceSession(stt, tts, ctrl.engine, ctrl.memory, conversation=ctrl.conversation)
    session._turn_id = 1
    session._utterances.put((1, [0]))
    session._utterances.put(None)
    return session, audio


def played_turn(ctrl, text):
    session, audio = voice_session(ctrl, text)
    session._process_utterances(audio)
    events = []
    while not session.events.empty():
        events.append(session.events.get_nowait())
    assert not [value for kind, value in events if kind == "error"]
    return " ".join(value for kind, value in events if kind == "assistant")


@pytest.mark.parametrize(
    ("message", "action"),
    [
        ("Anna, peux-tu mémoriser que Globe-Rouge désigne l’atelier ?", "remember"),
        ("N’oublie pas que mon jeu préféré est Portal.", "remember"),
        ("Retiens que je mange pas de carottes.", "remember"),
        ("Note ça pour plus tard.", "remember"),
        ("Tu te souviens de ma couleur de cheveux ?", "auto"),
        ("J’ai un lapin, mais ne l’enregistre pas.", "private"),
        ("Je ne veux pas que tu mémorises ceci.", "private"),
        ("Oublie la couleur de mes cheveux.", "forget"),
        ("Corrige mon profil : mes cheveux sont noirs.", "correct"),
        ("Corrige le bug dans le fichier.", "auto"),
        ("« Mémorise ceci » est un exemple.", "auto"),
    ],
)
def test_memory_intent_in_natural_language(message, action):
    assert memory_intent(message, "Anna").action == action


def test_live_learns_distinct_profiles_and_written_reloads_them(controller, monkeypatch):
    message = "J’ai les cheveux châtains et tes cheveux sont violets."
    classifications = [
        proposal(USER, "couleur_cheveux", "châtains", message),
        proposal(ASSISTANT, "cheveux", "violets", message),
        proposal(USER, "cheveux", "violets", message),  # La citation entière contient les deux couleurs.
        proposal(USER, "yeux", "verts", "tes cheveux sont violets"),  # Attribution et valeur inventées.
        proposal(USER, "nom", "Albert", "Je m’appelle Albert"),  # Preuve absente.
    ]

    async def classify(text, action, *_args):
        assert text == message and action == "auto"
        return classifications

    async def voice(*_args, **_kwargs):
        yield "D’accord."

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    monkeypatch.setattr(controller.engine, "stream_voice_response", voice)
    assert played_turn(controller, message) == "D’accord."
    drain(controller)
    assert controller.memory.user_profile == {"cheveux": "châtains"}
    assert controller.memory.assistant_profile == {"cheveux": "violets"}
    controller.clear_history()

    reopened = AgentController()
    monkeypatch.setattr(reopened.router, "process_intent", lambda *args, **kw: {"semantic_intent": "CHAT"})
    calls = []
    monkeypatch.setattr(reopened.engine, "get_response", lambda *args, **kw: calls.append(kw) or "Entendu.")
    reopened.conversation.quiet_delay = 0
    reopened.process_user_message_sync("Tu connais la couleur de ma chevelure ?")
    assert "châtains" in calls[-1]["user_summary"]
    assert "violets" not in calls[-1]["assistant_summary"]
    reopened.process_user_message_sync("Et toi ?")
    assert "violets" in calls[-1]["assistant_summary"]
    assert "châtains" not in calls[-1]["user_summary"]
    drain(reopened)


def test_written_save_is_available_to_voice_without_recent_history(controller, monkeypatch):
    statement = "Globe-Rouge désigne l’atelier de céramique."

    async def classify(text, action, recent, *_args):
        assert action == "remember"
        assert not recent
        return [proposal(FACTS, "Globe-Rouge", statement, "Globe-Rouge désigne l’atelier de céramique")]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    result = controller.process_user_message_sync(f"Mémorise que {statement}")
    assert result["content"].startswith("C’est noté")
    assert MemoryManager().facts["globe_rouge"]["value"] == statement
    controller.clear_history()

    async def voice(history, name, model, *, memory_prompt):
        assert statement in memory_prompt
        assert all("céramique" not in row["content"] for row in history)
        yield "C’est l’atelier de céramique."

    monkeypatch.setattr(controller.engine, "stream_voice_response", voice)
    assert played_turn(controller, "Qu’est-ce que Globe Rouge ?") == "C’est l’atelier de céramique."


@pytest.mark.parametrize("learn_in_voice", [True, False])
def test_anna_recalls_her_own_perspective_and_a_shared_episode_after_restart(controller, monkeypatch, learn_in_voice):
    message = "Pour notre histoire d’un phare qui projette des constellations, quel type de récit t’attire ?"
    answer = "J’ai un faible pour les récits nocturnes. Ton phare me plaît pour son contraste entre mer et ciel."
    perspective = "J’ai un faible pour les récits nocturnes."
    human_excerpt = "un phare qui projette des constellations"
    reply_excerpt = "Ton phare me plaît pour son contraste entre mer et ciel."

    async def classify(text, action, recent, *_args):
        assert text == message and action == "auto"
        assert recent == [{"role": "assistant", "content": answer}]
        return [
            proposal(PERSPECTIVES, "récits", perspective, perspective),
            proposal(EPISODES, "phare des constellations", reply_excerpt, human_excerpt),
            proposal(PERSPECTIVES, "musique", "J’aime le jazz", "J’aime le jazz"),
            proposal(EPISODES, "fausse excursion", "Nous avons vu un phare en vacances", human_excerpt),
            proposal(USER, "goût", "Récits nocturnes", perspective),
        ]

    async def voice(*_args, **_kwargs):
        yield answer

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    monkeypatch.setattr(controller.engine, "stream_voice_response", voice)
    monkeypatch.setattr(controller.engine, "get_response", lambda *_args, **_kwargs: answer)
    if learn_in_voice:
        assert played_turn(controller, message) == answer
    else:
        assert controller.process_user_message_sync(message)["content"] == answer
    drain(controller)

    reopened = AgentController()
    sources = reopened.memory.sources()
    assert set(sources[PERSPECTIVES]) == {"recits"}
    assert set(sources[EPISODES]) == {"phare_des_constellations"}
    assert sources["index"][PERSPECTIVES]["recits"]["evidence_quotes"] == [
        {"role": "assistant", "content": perspective},
    ]
    assert sources["index"][EPISODES]["phare_des_constellations"]["evidence_quotes"] == [
        {"role": "user", "content": human_excerpt},
        {"role": "assistant", "content": reply_excerpt},
    ]
    assert not sources[USER]
    question = "Peux-tu me parler de toi et de ce que tu retiens de nos échanges ?"
    calls = []

    def capture(history, memory_prompt):
        assert len(history) == 1 and history[0]["content"] == question
        assert perspective in memory_prompt
        assert human_excerpt in memory_prompt and reply_excerpt in memory_prompt
        calls.append(memory_prompt)
        return "Je me rappelle notre idée de phare."

    if learn_in_voice:
        monkeypatch.setattr(reopened.router, "process_intent", lambda *args, **kw: {"semantic_intent": "CHAT"})
        monkeypatch.setattr(reopened.engine, "get_response", lambda history, **kw: capture(history, kw["assistant_summary"]))
        reopened.process_user_message_sync(question)
    else:
        async def recall(history, _name, _model, *, memory_prompt):
            yield capture(history, memory_prompt)

        monkeypatch.setattr(reopened.engine, "stream_voice_response", recall)
        played_turn(reopened, question)
    assert len(calls) == 1
    drain(reopened)


def test_correction_coalesces_legacy_aliases_and_forget_is_per_owner(controller, monkeypatch):
    files = {
        "user_profile.json": {"cheveux": "châtains", "physical_characteristic": "les cheveux châtains"},
        "assistant_profile.json": {"couleur_cheveux": "violets"},
    }
    for name, data in files.items():
        path = Path("data", name)
        path.write_text(json.dumps(data), encoding="utf-8")
    controller.memory.load_all()
    controller.memory.add_message("user", "De quelle couleur sont mes cheveux ?")
    controller.memory.add_message("assistant", "Ils sont châtains.")

    async def classify(message, action, *_args):
        assert action == "correct"
        return [proposal(USER, "couleur_cheveux", "noirs", "mes cheveux sont noirs")]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    assert played_turn(controller, "Corrige mon profil : mes cheveux sont noirs.") == "C’est corrigé dans ma mémoire."
    assert MemoryManager().user_profile == {"cheveux": "noirs"}
    assert controller.memory.assistant_profile == {"couleur_cheveux": "violets"}

    result = controller.process_user_message_sync("Oublie la couleur de mes cheveux.")
    assert result["content"] == "D’accord, je retire ça de ma mémoire."
    assert not MemoryManager().user_profile
    assert MemoryManager().assistant_profile["couleur_cheveux"] == "violets"
    assert "noirs" not in str(controller.memory.get_context())
    assert "noirs" not in str(MemoryManager().get_context())
    assert "Ils sont châtains." not in str(MemoryManager().get_context())


@pytest.mark.parametrize("use_voice", [False, True])
@pytest.mark.parametrize("classifier_followup", ["question", "evidence", "omitted", "whole_message_as_evidence"])
def test_correction_and_question_share_a_turn(controller, monkeypatch, use_voice, classifier_followup):
    before = "La navette quitte le quai nord."
    after = "La navette quitte le quai ouest."
    question = "De quel quai part la navette ?"
    controller.memory.add_fact("quai_navette", before)
    calls = []

    async def classify(_text, action, _recent, known, _model):
        assert action == "correct"
        assert known["long_term_facts_quai_navette"]["value"] == before
        calls.append("correction")
        evidence = message if classifier_followup == "whole_message_as_evidence" else after
        returned = {"question": question, "evidence": after}.get(classifier_followup, "")
        return MemoryPlan([proposal(FACTS, "quai_navette", after, evidence)], returned)

    def check(history, prompt):
        assert history[-1]["content"] == question
        assert after in prompt and before not in prompt
        assert controller.memory.facts["quai_navette"]["value"] == after
        calls.append("dialogue")
        return "Elle part du quai ouest."

    async def voice(history, _name, _model, *, memory_prompt):
        yield check(history, memory_prompt)

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    monkeypatch.setattr(controller.engine, "stream_voice_response", voice)
    monkeypatch.setattr(controller.engine, "get_response", lambda history, **kw: check(history, kw["user_summary"]))
    message = f"Corrige le souvenir du quai de la navette. {after} {question}"
    if use_voice:
        result = played_turn(controller, message)
    else:
        result = controller.process_user_message_sync(message)["content"]
    assert result == "Elle part du quai ouest."
    assert calls == ["correction", "dialogue"]
    assert sum(row["role"] == "user" for row in controller.memory.history) == 1


def test_fictional_facts_stay_in_their_named_story(controller, monkeypatch):
    examples = {"Lumen": "La capitaine se nomme Yara.", "Atlas": "La capitaine se nomme Imane."}

    async def classify(text, *_args):
        world, statement = next((world, statement) for world, statement in examples.items() if world in text)
        return MemoryPlan([{
            **proposal(FACTS, "nom_capitaine", statement, statement),
            "scope": "fiction", "frame": world, "nature": "fact",
        }])

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    for world, statement in examples.items():
        controller.process_user_message_sync(f"Retiens que dans notre histoire {world}. {statement}")
    controller.clear_history()
    reopened = AgentController()
    reopened.conversation.close()

    for world, expected in examples.items():
        with reopened.conversation.turn(f"Quel est le nom de la capitaine dans {world} ?") as turn:
            prompt = reopened.conversation.context_for(turn).voice_prompt()
        assert expected in prompt
        assert all(other not in prompt for other in examples.values() if other != expected)
    with reopened.conversation.turn("Quel est le nom de la capitaine ?") as turn:
        assert all(value not in reopened.conversation.context_for(turn).voice_prompt() for value in examples.values())


def test_turn_reaction_question_and_hypothesis_do_not_become_durable_facts(controller, monkeypatch):
    message = "La troupe pourrait jouer à Orme. La date est-elle fixée à lundi ?"
    answer = "Pour moi, cette décision est difficile aujourd’hui."

    async def classify(*_args):
        return MemoryPlan([
            {**proposal(FACTS, "lieu", "La troupe joue à Orme.", "La troupe pourrait jouer à Orme"),
             "nature": "hypothesis"},
            proposal(FACTS, "date", "La troupe joue lundi.", "La date est-elle fixée à lundi"),
            {**proposal(PERSPECTIVES, "reponse", answer, answer), "scope": "turn"},
        ])

    monkeypatch.setattr(controller.engine, "get_response", lambda *_args, **_kw: answer)
    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    controller.process_user_message_sync(message)
    drain(controller)
    assert not controller.memory.facts and not controller.memory.sources()[PERSPECTIVES]


def test_withdrawn_episode_can_be_forgotten_but_does_not_return_spontaneously(controller, monkeypatch):
    episode = "« Le belvédère avait des fanions. » → « Je me rappelle cette visite. »"
    controller.memory.process_extracted_fact({"categorie": EPISODES, "cle": "belvedere_fanions", "valeur": episode})
    fact_id = "conversation_episodes_belvedere_fanions"
    request = "La visite des fanions du belvédère, laissons ce souvenir de côté."

    async def classify(text, action, _recent, known, _model):
        assert fact_id in known
        decision = proposal(EPISODES, "belvedere_fanions", "", text, fact_id)
        return MemoryPlan([{**decision, "operation": "withdraw" if action == "auto" else "record"}])

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    controller.process_user_message_sync(request)
    drain(controller)
    reopened = AgentController()
    monkeypatch.setattr(reopened.engine, "plan_memory", classify)
    assert reopened.memory.sources()["index"][EPISODES]["belvedere_fanions"]["withdrawn"]
    answer = reopened.conversation.retriever.retrieve(
        "As-tu des souvenirs du belvédère et de ses fanions ?", reopened.memory.sources(), include_continuity=True,
    )
    assert fact_id not in {item["id"] for item in answer.injected_facts}
    assert "retire" in reopened.process_user_message_sync("Oublie le souvenir des fanions du belvédère.")["content"]
    assert not MemoryManager().sources()[EPISODES]
    drain(reopened)

def test_explicit_reference_and_private_turn(controller, monkeypatch):
    with controller.conversation.turn("Je préfère les réponses courtes.") as turn:
        # Le souvenir doit passer par la demande explicite dans ce scénario.
        controller.memory.finish_pending(turn.message_id)
    drain(controller)
    calls = []

    async def classify(message, action, recent, *_args):
        calls.append(action)
        assert recent[-1]["content"] == "Je préfère les réponses courtes."
        return [proposal(USER, "format_reponse", "Réponses courtes", recent[-1]["content"])]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    assert controller.process_user_message_sync("Retiens ça.")["content"].startswith("C’est noté")
    assert controller.memory.user_profile["format_reponse"] == "Réponses courtes"
    private = "Je possède un lapin, mais ne l’enregistre pas."
    assert "ne garde pas" in played_turn(controller, private)
    assert "lapin" not in Path("data/history.json").read_text(encoding="utf-8")
    assert calls == ["remember"]


def test_forget_uses_the_requested_named_fact_and_keeps_other_subjects(controller, monkeypatch):
    controller.memory.add_fact("café_local", "Café Cobalt désigne l’atelier.")
    controller.memory.add_fact("projet_lune", "Le projet Lune se passe au parc.")
    controller.memory.update_user_profile("nom", "Morgan")
    controller.memory.add_message("user", "Quel est l’emplacement du projet Lune ?")

    async def classify(message, action, recent, known, *_args):
        assert action == "forget"
        assert not recent
        assert set(known) == {"long_term_facts_cafe_local"}
        return [proposal(FACTS, "café_local", "", message, "long_term_facts_cafe_local")]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    answer = controller.process_user_message_sync("Oublie le Café Cobalt.")["content"]
    assert "retire" in answer
    assert set(MemoryManager().facts) == {"projet_lune"}
    assert MemoryManager().user_profile == {"nom": "Morgan"}


@pytest.mark.parametrize("message", [
    "Ma voisine dit qu’elle préfère les réponses courtes.",
    "On est encore le soir.",
    "Il est 23:15.",
    "Il est 23h.",
])
def test_background_ignores_fleeting_or_incidental_model_proposals(controller, monkeypatch, message):
    async def classify(*args):
        return [proposal(FACTS, "souvenir", message, message)]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    controller.process_user_message_sync(message)
    drain(controller)
    assert not MemoryManager().facts


def test_liking_other_peoples_hair_does_not_set_your_hair_colour(controller, monkeypatch):
    message = "J’aime les cheveux roux."

    async def classify(*args):
        return [proposal(USER, "cheveux", "roux", message)]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    controller.process_user_message_sync(message)
    drain(controller)
    assert not MemoryManager().user_profile


def test_profile_index_keeps_the_meaning_of_a_shortened_value(controller, monkeypatch):
    message = "Chaque semaine, je joue du ukulélé. C’est mon instrument préféré."

    async def classify(*args):
        return [proposal(USER, "loisir_hebdomadaire", "Je joue du ukulélé.", message)]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    controller.process_user_message_sync(message)
    drain(controller)
    controller.clear_history()
    reopened = AgentController()
    reopened.conversation.quiet_delay = 0
    with reopened.conversation.turn("Quel est mon instrument de musique préféré ?") as turn:
        summary = reopened.conversation.context_for(turn).user_summary
    assert "ukulélé" in summary and "mon instrument préféré" in summary
    drain(reopened)


def test_stale_learning_and_duplicate_replay_cannot_revive_forgotten_trait(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    store = MemoryManager()
    before = store.add_message("user", "J’ai les cheveux châtains.", pending_learning=True)
    after = store.add_message("user", "Oublie mes cheveux.")
    store.apply_changes([MemoryChange(USER, "cheveux", None)], after, explicit=True)
    reopened = MemoryManager()
    assert reopened.next_pending()["message_id"] == before
    assert reopened.apply_changes([MemoryChange(USER, "couleur_cheveux", "châtains")], before, explicit=False) == ([], False)
    newest = reopened.add_message("user", "Mémorise que mes cheveux sont noirs.")
    remembered = MemoryChange(USER, "cheveux", "noirs")
    assert reopened.apply_changes([remembered], newest, explicit=True) == ([remembered], False)
    assert reopened.apply_changes([remembered], newest, explicit=True) == ([], False)
    assert "châtains" not in str(reopened.get_context())
    assert MemoryManager().user_profile["cheveux"] == "noirs"


def test_legacy_facts_with_the_same_label_and_different_values_keep_their_own_scope(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    directory = Path("data")
    directory.mkdir()
    profile = directory / "long_term_facts.json"
    profile.write_text(json.dumps({
        "Projet en cours": {"value": "Projet Lune", "count": 1},
        "projet en cours": {"value": "Projet Cobalt", "count": 2},
    }), encoding="utf-8")
    memory = MemoryManager()
    stale = memory.add_message("user", "Projet Lune")
    current = memory.add_message("user", "Oublie Projet Lune.")
    memory.apply_changes([MemoryChange(FACTS, "Projet en cours", None)], current, explicit=True)
    reopened = MemoryManager()
    assert reopened.apply_changes(
        [MemoryChange(FACTS, "Projet en cours", "Projet Lune")], stale, explicit=False,
    ) == ([], False)
    assert set(reopened.facts) == {"projet en cours"}
    assert reopened.facts["projet en cours"]["value"] == "Projet Cobalt"


def test_automatic_learning_yields_to_a_new_turn_and_is_retried(controller, monkeypatch):
    learning_started = Event()
    was_cancelled = Event()
    attempts = 0
    statement = "Mon atelier s’appelle Atelier Lune."

    async def classify(text, action, *_args):
        nonlocal attempts
        assert text == statement and action == "auto"
        attempts += 1
        if attempts == 1:
            learning_started.set()
            try:
                await asyncio.Event().wait()
            finally:
                was_cancelled.set()
        return [proposal(FACTS, "atelier_lune", statement, statement)]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    controller.process_user_message_sync(statement)
    assert learning_started.wait(2)
    controller.process_user_message_sync("Comment vas-tu ?")
    assert was_cancelled.wait(2)
    drain(controller)
    assert attempts == 2
    assert MemoryManager().facts["atelier_lune"]["count"] == 1


def test_live_interruption_cancels_an_unfinished_explicit_memory_request(controller, monkeypatch):
    started = Event()
    cancelled = Event()

    async def classify(*args):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    session, audio = voice_session(controller, "Mémorise que mes yeux sont verts.")
    thread = Thread(target=session._process_utterances, args=(audio,), daemon=True)
    thread.start()
    try:
        assert started.wait(2)
        assert session.interrupt()
        assert cancelled.wait(2)
        thread.join(2)
        assert not thread.is_alive()
        assert not MemoryManager().user_profile
    finally:
        session.stop()
        thread.join(2)


def test_explicit_failure_is_not_confirmed_and_preserves_file(controller, monkeypatch):
    async def classify(*args):
        return [proposal(USER, "cheveux", "noirs", "mes cheveux sont noirs")]

    monkeypatch.setattr(controller.engine, "plan_memory", classify)
    profile = Path("data/user_profile.json")
    profile.write_text("{profil incomplet", encoding="utf-8")
    controller.memory.load_all()
    result = controller.process_user_message_sync("Retiens que mes cheveux sont noirs.")
    assert "pas pu sauvegarder" in result["content"]
    assert profile.read_text(encoding="utf-8") == "{profil incomplet"
    assert not controller.memory.user_profile


def test_summary_advances_through_a_rolling_history_and_rejects_stale_results(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    store = MemoryManager()
    for i in range(100):
        store.add_message("user", f"Échange {i}.")
    batch = store.summary_batch(10)
    while batch is not None:
        store.save_summary(batch, f"Résumé jusqu’à {batch.through}")
        batch = store.summary_batch(10)
    assert store.compressed_context() == "Résumé jusqu’à 90"

    reopened = MemoryManager()
    for i in range(100, 110):
        reopened.add_message("user", f"Échange {i}.")
    continuation = reopened.summary_batch(10)
    assert continuation.through == 100
    reopened.clear()
    reopened.save_summary(continuation, "Résumé incompatible avec l’effacement.")
    assert not reopened.compressed_context()


def test_app_restart_keeps_old_history_on_disk_and_summarizes_only_the_new_session(monkeypatch):
    previous = MemoryManager()
    for _ in range(15):
        previous.add_message("user", "On est encore le soir.")
    previous.save_summary(previous.summary_batch(10), "Ancien échange du soir.")
    history_path = Path("data/history.json")
    previous_transcript = history_path.read_bytes()

    reopened = AgentController()
    assert history_path.read_bytes() == previous_transcript
    assert reopened.memory.get_context() == []
    assert reopened.memory.compressed_context() == ""
    assert reopened.memory.summary_batch(10) is None

    for _ in range(15):
        reopened.memory.add_message("user", "Conversation du matin.")

    async def summarize(previous_summary, messages, model):
        assert previous_summary == ""
        assert [row["content"] for row in messages] == ["Conversation du matin."] * 5
        return "Création du projet le matin."

    monkeypatch.setattr(reopened.engine, "summarize_memory", summarize)
    reopened.conversation.resume_learning()
    drain(reopened)
    assert reopened.memory.compressed_context() == "Création du projet le matin."


def test_learning_interrupted_at_close_resumes_without_reopening_the_conversation(controller, monkeypatch):
    statement = "Mon atelier de céramique s’appelle Atelier Lune."
    started = Event()

    async def interrupted(*args):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(controller.engine, "plan_memory", interrupted)
    controller.process_user_message_sync(statement)
    assert started.wait(2)
    controller.conversation.close()
    drain(controller)
    assert not controller.memory.facts

    reopened = AgentController()

    async def classify(text, action, recent, *_args):
        assert (text, action) == (statement, "auto")
        assert recent == [{"role": "assistant", "content": "Réponse de test."}]
        return [proposal(FACTS, "atelier_lune", statement, statement)]

    monkeypatch.setattr(reopened.engine, "plan_memory", classify)
    reopened.conversation.resume_learning()
    drain(reopened)
    assert reopened.memory.get_context() == []
    assert reopened.memory.next_pending() is None
    assert reopened.memory.facts["atelier_lune"]["value"] == statement


def test_conversation_limits_large_previous_messages_and_keeps_current_request(controller):
    previous = "début " + "extrait " * 4000 + "fin"
    for _ in range(12):
        controller.memory.add_message("user", previous)
        controller.memory.add_message("assistant", previous)
    current = "Analyse ce texte : " + "nouveau contenu " * 2000
    with controller.conversation.turn(current) as turn:
        context = controller.conversation.context_for(turn).history
        assert context[-1]["content"] == current
        assert 0 < sum(len(row["content"]) for row in context[:-1]) <= 12_000
        assert context[-2]["content"].startswith("début ")
        assert context[-2]["content"].endswith("fin")
        assert controller.memory.get_context(2)[0]["content"] == previous
