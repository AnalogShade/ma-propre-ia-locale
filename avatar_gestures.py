"""Gestes temporaires superposés à la pose V2, sans modifier ses données."""
import re
from math import cos, pi


DURATION = {"smile": 2.3, "chuckle": 1.65, "laugh": 3.1}


def reaction_for(text):
    # Se limiter au début de la réplique pour éviter de rire à la mention du mot « rire ».
    line = (text or "").lstrip(" \n\t*«\"").lower()
    if re.match(r"(?:a?ha(?:[ ,!-]*ha){2,}|ah(?:[ ,!-]*ah){2,})\b|[😂🤣]", line):
        return "laugh"
    if re.match(r"(?:a?ha[ ,!-]*ha|ah[ ,!-]*ah|hihi|hé hé)\b|😆", line):
        return "chuckle"
    if re.match(r"(?:super|génial|avec plaisir|quel plaisir|merci beaucoup)\b|[😊😁😄]", line):
        return "smile"


def _wave(t, start, peak, end):
    if not start < t < end:
        return 0.
    x = (t-start)/(peak-start) if t < peak else (end-t)/(end-peak)
    return .5 - .5*cos(pi*x)


def animate(base, t, gesture=None, age=0., speaking=False):
    pose = base.copy()
    # La tête accompagne quelques déplacements du regard de la V2.
    u = t % 13.6
    turn = .087*_wave(u, 4.98, 5.63, 6.64) - .07*_wave(u, 11.78, 12.2, 13.1)
    tilt = .059*_wave(t % 18.7, 1.8, 3.2, 4.9)
    pitch = .05*_wave(t % 9.7, 7, 7.36, 7.94)
    chest = blink = 0.

    if gesture in DURATION and 0 < age < DURATION[gesture]:
        x = age / DURATION[gesture]
        smile = _wave(x, 0, .23, 1)
        tilt -= .07*smile
        power = {"smile": 0., "chuckle": .56, "laugh": 1.}[gesture]
        lift = power*_wave(x, .06, .32, .83)
        beats = power*(_wave(x, .13, .25, .36) + .79*_wave(x, .31, .42, .53)
                       + .48*_wave(x, .49, .565, .69))
        pitch += -.15*lift + .065*beats + .04*power*_wave(x, .62, .74, .92)
        chest = -.039*lift + .031*beats
        blink = power*_wave(x, .32, .405, .50)

        def approach(key, target, weight):
            current = pose.get(key, 0.)
            pose[key] = current + max(0., target-current)*weight

        for side in "LR":
            approach("Smile."+side, .97 if side == "L" else .89,
                     smile*(.22 if speaking else 1.))
            approach("Squint."+side, .32+.45*power, smile)
            approach("BrowUp."+side, .31, _wave(x, 0, .18, .52))
        # La piste phonétique conserve le contrôle de la mâchoire et des lèvres.
        if not speaking:
            opening = .45*lift + .42*beats
            approach("Stretch", .35, smile)
            approach("Part", .94, max(.32*smile, opening))
            approach("UpperLift", .54, smile)
            jaw = base["Jaw"][0]
            pose["Jaw"] = (jaw + max(0., .163-jaw)*max(.27*smile, opening), 0, 0)

    def rotate(key, dx, dy, dz):
        a, b, c = pose.get(key, (0., 0., 0.))
        pose[key] = (a+dx, b+dy, c+dz)

    if chest:
        rotate("Chest", chest, 0, 0)
    rotate("Neck", pitch*.21, turn*.28, tilt*.24)
    rotate("Head", pitch*.79, turn*.72, tilt*.76)
    pose["Sway"] = pose.get("Sway", 0.) + 2.1*turn - 1.8*tilt
    for side in "LR":
        rotate("Eye."+side, -.71*(pitch+chest), -.84*turn, 0)
        closed = max(pose["Blink."+side], blink)
        pose["Blink."+side] = closed
        pose["Squint."+side] = min(pose["Squint."+side], 1-closed)
        pose["Wide."+side] *= 1-blink
    return pose
