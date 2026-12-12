from importlib import import_module

import pytest

from avatar_gestures import animate, DURATION, reaction_for

motion = import_module("Anna 3D.Animation_V2.mouvement")


@pytest.mark.parametrize("text, expected", [
    ("Ahahaha !", "laugh"), ("Ha ha ha !", "laugh"), ("Haha !", "chuckle"),
    ("Avec plaisir !", "smile"), ("Ce n'est pas drôle.", None),
    ("On va parler du rire.", None), ("Habituellement", None),
])
def test_reaction(text, expected):
    assert reaction_for(text) == expected


@pytest.mark.parametrize("name", DURATION)
def test_transient_and_speech(name):
    base = motion.pose(0)
    original = base.copy()
    assert animate(base, 0, name, 0) == base
    assert animate(base, 0, name, DURATION[name]) == base
    age = DURATION[name]*.25
    peak = animate(base, 0, name, age)
    assert peak["Smile.L"] > .9 and peak["Jaw"][0] > 0
    assert base == original
    for phone in ("p", "v", "a", "u"):
        track = motion.Track(16000, [(phone, 1600)])
        spoken = motion.pose(0, track=track, index=800)
        layered = animate(spoken, 0, name, age, speaking=True)
        for key in ("Jaw", "Press", "Part", "Round", "Bite", "UpperLift", "Stretch"):
            assert layered.get(key) == spoken.get(key)
