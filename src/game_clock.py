#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Серверски ауторитативан сат за РЕЧМЕЧ партије.

Модул не чита системско време сам: позивалац увек прослеђује ``now_ms``, што
омогућава детерминистичке тестове и исти модел за локалне и online партије.
"""
from math import ceil


TIME_CONTROL_NONE = "none"
TIME_CONTROL_QUICK = "quick60"
TIME_CONTROL_COMPETITIVE = "competitive"
TIME_CONTROLS = (TIME_CONTROL_NONE, TIME_CONTROL_QUICK,
                 TIME_CONTROL_COMPETITIVE)

QUICK_TURN_MS = 60_000
QUICK_FORFEIT_COUNT = 3
COMPETITIVE_MINUTES = {"klasik": 20, "brza": 15, "blic": 10}
OVERTIME_PENALTY = 10
OVERTIME_FORFEIT_MS = 10 * 60_000
COUNTDOWN_MS = 3_000

TIME_CONTROL_LABELS = {
    TIME_CONTROL_NONE: "Без сата",
    TIME_CONTROL_QUICK: "Брзопотезно · 60 с",
    TIME_CONTROL_COMPETITIVE: "Такмичарски",
}


def normalize_time_control(value, enabled=True):
    control = str(value or TIME_CONTROL_NONE).strip()
    if control not in TIME_CONTROLS:
        raise ValueError("непознат временски режим")
    if control != TIME_CONTROL_NONE and not enabled:
        raise ValueError("временски режими тренутно нису доступни")
    return control


def new_clock(control, preset, timed_players=(0, 1)):
    control = normalize_time_control(control)
    if control == TIME_CONTROL_NONE:
        return None
    timed_players = sorted({int(i) for i in timed_players if int(i) in (0, 1)})
    start_ms = (COMPETITIVE_MINUTES.get(preset, 20) * 60_000
                if control == TIME_CONTROL_COMPETITIVE else QUICK_TURN_MS)
    return {
        "control": control,
        "phase": "waiting",
        "ready": [False, False],
        "startsAtMs": None,
        "turnStartedAtMs": None,
        "activePlayerIndex": 0,
        "remainingMs": [start_ms, start_ms],
        "timeouts": [0, 0],
        "penaltyPoints": [0, 0],
        "penaltiesApplied": False,
        "timedPlayers": timed_players,
    }


def restore_clock(value):
    if not isinstance(value, dict) or value.get("control") not in TIME_CONTROLS[1:]:
        return None
    clock = dict(value)
    clock["phase"] = clock.get("phase") if clock.get("phase") in {
        "waiting", "countdown", "running", "handover", "finished"
    } else "waiting"
    clock["ready"] = _pair(clock.get("ready"), False, bool)
    clock["remainingMs"] = _pair(clock.get("remainingMs"), QUICK_TURN_MS, int)
    clock["timeouts"] = _pair(clock.get("timeouts"), 0, int)
    clock["penaltyPoints"] = _pair(clock.get("penaltyPoints"), 0, int)
    clock["timedPlayers"] = sorted({int(i) for i in clock.get("timedPlayers", [0, 1])
                                    if int(i) in (0, 1)})
    clock["activePlayerIndex"] = int(clock.get("activePlayerIndex", 0))
    clock["penaltiesApplied"] = bool(clock.get("penaltiesApplied", False))
    for key in ("startsAtMs", "turnStartedAtMs"):
        clock[key] = None if clock.get(key) is None else int(clock[key])
    return clock


def _pair(value, default, convert):
    values = list(value or [])[:2]
    values.extend([default] * (2 - len(values)))
    return [convert(item) for item in values]


def start_countdown(clock, now_ms):
    clock["ready"] = [True, True]
    clock["phase"] = "countdown"
    clock["startsAtMs"] = int(now_ms) + COUNTDOWN_MS
    clock["turnStartedAtMs"] = None
    return clock


def mark_ready(clock, player_index, now_ms):
    if clock is None or clock["phase"] != "waiting":
        return False
    index = int(player_index)
    if clock["ready"][index]:
        return False
    clock["ready"][index] = True
    if all(clock["ready"]):
        start_countdown(clock, now_ms)
    return True


def resume_handover(clock, now_ms, active_player_index):
    if clock is None or clock["phase"] != "handover":
        return False
    clock["phase"] = "running"
    clock["activePlayerIndex"] = int(active_player_index)
    clock["turnStartedAtMs"] = int(now_ms)
    return True


def effective_phase(clock, now_ms):
    if clock is None:
        return "disabled"
    if (clock["phase"] == "countdown" and clock.get("startsAtMs") is not None
            and int(now_ms) >= int(clock["startsAtMs"])):
        return "running"
    return clock["phase"]


def _turn_base(clock, now_ms):
    if effective_phase(clock, now_ms) != "running":
        return None
    if clock["phase"] == "countdown":
        return clock.get("startsAtMs")
    return clock.get("turnStartedAtMs")


def _elapsed(clock, now_ms):
    base = _turn_base(clock, now_ms)
    return 0 if base is None else max(0, int(now_ms) - int(base))


def current_remaining(clock, player_index, now_ms):
    index = int(player_index)
    remaining = int(clock["remainingMs"][index])
    if (index == int(clock["activePlayerIndex"]) and
            index in clock["timedPlayers"] and
            effective_phase(clock, now_ms) == "running"):
        if clock["control"] == TIME_CONTROL_QUICK:
            remaining = QUICK_TURN_MS - _elapsed(clock, now_ms)
        else:
            remaining -= _elapsed(clock, now_ms)
    return remaining


def penalty_for_remaining(remaining_ms):
    overtime = max(0, -int(remaining_ms))
    return 0 if overtime == 0 else OVERTIME_PENALTY * ceil(overtime / 60_000)


def needs_resolution(clock, now_ms):
    if clock is None or effective_phase(clock, now_ms) != "running":
        return False
    active = int(clock["activePlayerIndex"])
    if active not in clock["timedPlayers"]:
        return False
    remaining = current_remaining(clock, active, now_ms)
    if clock["control"] == TIME_CONTROL_QUICK:
        return remaining <= 0
    return remaining <= -OVERTIME_FORFEIT_MS


def resolve_expirations(game, clock, now_ms, max_quick_timeouts=20):
    """Материјализује само gameplay промене: auto-pass или пораз."""
    events = []
    if clock is None or effective_phase(clock, now_ms) != "running" or game.over:
        return events
    if clock["phase"] == "countdown":
        clock["phase"] = "running"
        clock["turnStartedAtMs"] = int(clock["startsAtMs"])
    clock["activePlayerIndex"] = game.turn_index
    if game.turn_index not in clock["timedPlayers"]:
        clock["turnStartedAtMs"] = None
        return events

    if clock["control"] == TIME_CONTROL_QUICK:
        base = int(clock.get("turnStartedAtMs") or now_ms)
        while (not game.over and game.turn_index in clock["timedPlayers"] and
               int(now_ms) >= base + QUICK_TURN_MS and
               len(events) < max_quick_timeouts):
            player_index = game.turn_index
            clock["timeouts"][player_index] += 1
            forfeited = clock["timeouts"][player_index] >= QUICK_FORFEIT_COUNT
            game.timeout_turn(forfeit=forfeited, reason="quick_timeout_forfeit")
            events.append({"playerIndex": player_index, "forfeit": forfeited})
            if game.over:
                clock["phase"] = "finished"
                clock["turnStartedAtMs"] = None
                break
            base += QUICK_TURN_MS
            clock["activePlayerIndex"] = game.turn_index
            clock["turnStartedAtMs"] = base
        return events

    active = game.turn_index
    remaining = current_remaining(clock, active, now_ms)
    if remaining <= -OVERTIME_FORFEIT_MS:
        clock["remainingMs"][active] = remaining
        clock["penaltyPoints"][active] = penalty_for_remaining(remaining)
        clock["turnStartedAtMs"] = int(now_ms)
        game.timeout_turn(forfeit=True, reason="competitive_overtime_forfeit")
        clock["phase"] = "finished"
        clock["turnStartedAtMs"] = None
        events.append({"playerIndex": active, "forfeit": True})
    return events


def complete_turn(clock, actor_index, next_player_index, now_ms,
                  pause_for_handover=False, game_over=False):
    if clock is None:
        return
    actor = int(actor_index)
    if (clock["control"] == TIME_CONTROL_COMPETITIVE and
            actor in clock["timedPlayers"] and
            effective_phase(clock, now_ms) == "running"):
        clock["remainingMs"][actor] = current_remaining(clock, actor, now_ms)
        clock["penaltyPoints"][actor] = penalty_for_remaining(
            clock["remainingMs"][actor])
    if game_over:
        clock["phase"] = "finished"
        clock["turnStartedAtMs"] = None
        return
    clock["activePlayerIndex"] = int(next_player_index)
    if pause_for_handover:
        clock["phase"] = "handover"
        clock["turnStartedAtMs"] = None
    else:
        clock["phase"] = "running"
        clock["turnStartedAtMs"] = (int(now_ms)
                                    if int(next_player_index) in clock["timedPlayers"]
                                    else None)


def finalize_penalties(game, clock, now_ms):
    if (clock is None or clock["control"] != TIME_CONTROL_COMPETITIVE or
            clock.get("penaltiesApplied")):
        return
    active = int(clock["activePlayerIndex"])
    if active in clock["timedPlayers"] and effective_phase(clock, now_ms) == "running":
        clock["remainingMs"][active] = current_remaining(clock, active, now_ms)
        clock["penaltyPoints"][active] = penalty_for_remaining(
            clock["remainingMs"][active])
    for index, player in enumerate(game.players[:2]):
        player.score -= int(clock["penaltyPoints"][index])
    clock["penaltiesApplied"] = True
    clock["phase"] = "finished"
    clock["turnStartedAtMs"] = None


def effective_scores(game, clock, now_ms):
    scores = [int(player.score) for player in game.players]
    if (clock is None or clock["control"] != TIME_CONTROL_COMPETITIVE or
            clock.get("penaltiesApplied")):
        return scores
    for index in range(min(2, len(scores))):
        remaining = current_remaining(clock, index, now_ms)
        scores[index] -= penalty_for_remaining(remaining)
    return scores


def public_clock(clock, now_ms):
    if clock is None:
        return None
    phase = effective_phase(clock, now_ms)
    active = int(clock["activePlayerIndex"])
    players = []
    for index in range(2):
        remaining = current_remaining(clock, index, now_ms)
        overtime = max(0, -remaining)
        penalty = (penalty_for_remaining(remaining)
                   if clock["control"] == TIME_CONTROL_COMPETITIVE else 0)
        players.append({
            "remainingMs": max(0, remaining),
            "overtimeMs": overtime,
            "penaltyPoints": penalty,
            "timeouts": int(clock["timeouts"][index]),
        })
    base = _turn_base(clock, now_ms)
    deadline = None
    forfeit_at = None
    if phase == "running" and base is not None and active in clock["timedPlayers"]:
        if clock["control"] == TIME_CONTROL_QUICK:
            deadline = int(base) + QUICK_TURN_MS
        else:
            bank = int(clock["remainingMs"][active])
            deadline = int(base) + bank
            forfeit_at = int(base) + bank + OVERTIME_FORFEIT_MS
    return {
        "control": clock["control"],
        "phase": phase,
        "serverNowMs": int(now_ms),
        "startsAtMs": clock.get("startsAtMs"),
        "activePlayerIndex": active,
        "deadlineAtMs": deadline,
        "forfeitAtMs": forfeit_at,
        "ready": list(clock["ready"]),
        "players": players,
    }


def clock_summary(clock):
    if clock is None:
        return None
    return {
        "control": clock["control"],
        "timeouts": list(clock["timeouts"]),
        "penaltyPoints": list(clock["penaltyPoints"]),
    }
