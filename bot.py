#!/usr/bin/env python3
"""Crypto Crash Runner game bot (@BtcGamesGTAbot).

Plain Bot API long-polling bot (requests only, no Telethon).

  /start       welcome + Play (web_app) button for the mini app at
               dexterbots.eu.cc/crashgame/, behind the @DexterBotsHub
               must-join gate (see below).
  /leaderboard this week's Top 10 from the shared scores file.
  /father      owner-only stats panel.

The mini app's scores live in scores.json in this folder, written by
the miniapp-api "crashgame" module (the bot only reads it here).
Weeks follow the Bed Bounce model: best score per player per week,
board resets Monday 00:00 Dhaka time.

Gate: membership of @DexterBotsHub is checked with getChatMember.
Telegram only answers that for a channel when the bot is an admin
in it; until @BtcGamesGTAbot is added as a channel admin the check
errors, and both the bot and the mini app treat the gate as
inactive (everyone can play) instead of locking players out.
"""

import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN = open(os.path.join(BASE_DIR, "token.txt")).read().strip()
API = "https://api.telegram.org/bot" + TOKEN
STATE_PATH = os.path.join(BASE_DIR, "scores.json")

OWNER_ID = 5855933091
CHANNEL_ID = -1004490364050  # @DexterBotsHub ("Bots & Services")
CHANNEL_URL = "https://t.me/DexterBotsHub"
GAME_URL = "https://dexterbots.eu.cc/crashgame/"
DHAKA = timezone(timedelta(hours=6))

# Animated custom emoji (same verified IDs the escrow bot uses):
# a message whose text starts with one of these glyphs gets a
# custom_emoji entity over the glyph; buttons use the id directly.
CUSTOM_EMOJI = {
    "👋": "5195448447062251797",
    "👑": "5229011542011299168",
    "🔒": "5206432422194849059",
    "🪙": "5463046637842608206",
    "💰": "5375312095346704820",
}
ICON_PLAY = CUSTOM_EMOJI["🪙"]
ICON_BOARD = CUSTOM_EMOJI["👑"]


def week_key(when=None):
    dt = when or datetime.now(DHAKA)
    iso = dt.isocalendar()
    return "%d-W%02d" % (iso[0], iso[1])


def api(method, timeout=40, **params):
    try:
        r = requests.post(API + "/" + method, json=params, timeout=timeout)
        data = r.json()
        if not data.get("ok"):
            print("TG %s not ok: %s" % (method, data.get("description")),
                  flush=True)
            return None
        return data.get("result")
    except Exception as e:
        print("TG %s failed: %s" % (method, e), flush=True)
        return None


def check_member(user_id):
    """True = member, False = not a member, None = cannot check yet
    (bot not a channel admin -> gate inactive)."""
    res = api("getChatMember", timeout=15,
              chat_id=CHANNEL_ID, user_id=user_id)
    if not isinstance(res, dict):
        return None
    status = res.get("status")
    if status in ("creator", "administrator", "member"):
        return True
    if status == "restricted":
        return bool(res.get("is_member"))
    return False


def load_board():
    """Current week's entries, best first (read-only; the API
    module owns writes and the week rollover)."""
    try:
        with open(STATE_PATH) as f:
            state = json.load(f)
    except Exception:
        return week_key(), []
    if state.get("week") != week_key():
        return week_key(), []
    entries = []
    for uid, e in (state.get("scores") or {}).items():
        row = dict(e)
        row["user_id"] = int(uid)
        entries.append(row)
    entries.sort(key=lambda e: (-e["score"], e.get("ts", 0)))
    return state["week"], entries


def _lead_entities(text):
    for glyph, cid in CUSTOM_EMOJI.items():
        if text.startswith(glyph):
            return [{"type": "custom_emoji", "offset": 0,
                     "length": len(glyph.encode("utf-16-le")) // 2,
                     "custom_emoji_id": cid}]
    return None


def send(chat_id, text, markup=None):
    params = {"chat_id": chat_id, "text": text}
    if markup:
        params["reply_markup"] = markup
    entities = _lead_entities(text)
    if entities:
        params["entities"] = entities
    res = api("sendMessage", **params)
    if res is None and markup:
        # retry without button icons if Telegram rejected them
        plain = json.loads(json.dumps(markup))
        for row in plain.get("inline_keyboard", []):
            for btn in row:
                btn.pop("icon_custom_emoji_id", None)
        params["reply_markup"] = plain
        res = api("sendMessage", **params)
    return res


def play_markup():
    return {"inline_keyboard": [
        [{"text": "Play Crypto Crash Runner",
          "web_app": {"url": GAME_URL}, "icon_custom_emoji_id": ICON_PLAY}],
        [{"text": "Leaderboard", "callback_data": "lb",
          "icon_custom_emoji_id": ICON_BOARD},
         {"text": "Join channel", "url": CHANNEL_URL}],
    ]}


def board_text(user_id=None):
    wk, entries = load_board()
    lines = ["👑 LEADERBOARD — %s" % wk,
             "Weekly board · resets Monday 00:00 (Dhaka). "
             "Top 3 split $50 / $30 / $20 + free Premium on all "
             "paid bot services.",
             "📢 Channel: @DexterBotsHub"]
    if not entries:
        lines.append("\nNo scores yet this week — be the first to "
                     "set one. 🎮")
    else:
        lines.append("")
        medals = {0: "🥇", 1: "🥈", 2: "🥉"}
        for i, e in enumerate(entries[:10]):
            lines.append("%s %s — %s" % (
                medals.get(i, "%d." % (i + 1)), e.get("name", "Player"),
                format(e["score"], ",")))
    if user_id is not None:
        for i, e in enumerate(entries):
            if e["user_id"] == user_id:
                lines.append("\nYour best: %s (#%d of %d)" % (
                    format(e["score"], ","), i + 1, len(entries)))
                break
        else:
            lines.append("\nYou have no score yet this week — "
                         "tap Play and set one!")
    return "\n".join(lines)


def handle_start(chat_id, user_id):
    member = check_member(user_id)
    if member is False:
        send(chat_id,
             "🔒 Join our channel to play!\n\n"
             "Crypto Crash Runner is for members of Bots & Services "
             "(@DexterBotsHub). Join the channel, then send /start "
             "again.",
             {"inline_keyboard": [
                 [{"text": "✈ Join @DexterBotsHub", "url": CHANNEL_URL}],
                 [{"text": "✅ I joined — check again",
                   "callback_data": "recheck"}]]})
        return
    send(chat_id,
         "👋 Welcome to Crypto Crash Runner!\n\n"
         "Run the runner through all 6 crypto crashes — 2018, "
         "2020, 2021, 2022, 2025 and the 2026 Quantum FUD. Dodge "
         "the red candles, grab the coins, never fall.\n\n"
         "🏆 Weekly giveaway: the Top 3 on the leaderboard split "
         "$50 / $30 / $20 PLUS free Paid/Premium access to every "
         "paid bot service (Alert, Gmail, Downloader, AutoPost Pro).",
         play_markup())


def handle_father(chat_id, user_id):
    if user_id != OWNER_ID:
        return
    wk, entries = load_board()
    plays = sum(e.get("plays", 0) for e in entries)
    top = entries[0] if entries else None
    gate = check_member(OWNER_ID)
    gate_txt = ("active" if gate is not None
                else "INACTIVE — add @BtcGamesGTAbot as admin in "
                     "@DexterBotsHub to enable the must-join check")
    send(chat_id,
         "🛠 Crash Game — owner panel\n"
         "Week: %s\nPlayers on board: %d\nRuns submitted: %d\n"
         "Top: %s\nGate: %s" % (
             wk, len(entries), plays,
             ("%s — %s" % (top["name"], format(top["score"], ",")))
             if top else "—", gate_txt),
         play_markup())


def handle_update(upd):
    msg = upd.get("message") or {}
    cb = upd.get("callback_query") or {}
    if cb:
        chat_id = cb["message"]["chat"]["id"]
        user_id = cb["from"]["id"]
        api("answerCallbackQuery", timeout=15,
            callback_query_id=cb["id"])
        if cb.get("data") == "lb":
            send(chat_id, board_text(user_id), play_markup())
        elif cb.get("data") == "recheck":
            handle_start(chat_id, user_id)
        return
    if not msg:
        return
    chat_id = msg["chat"]["id"]
    user_id = (msg.get("from") or {}).get("id")
    text = (msg.get("text") or "").strip()
    cmd = text.split()[0].split("@")[0].lower() if text else ""
    if cmd == "/start":
        handle_start(chat_id, user_id)
    elif cmd == "/leaderboard":
        send(chat_id, board_text(user_id), play_markup())
    elif cmd == "/father":
        handle_father(chat_id, user_id)
    elif cmd == "/play":
        handle_start(chat_id, user_id)


def main():
    me = api("getMe", timeout=15)
    print("bot up: @%s" % (me or {}).get("username"), flush=True)
    api("deleteWebhook", timeout=15)
    api("setMyCommands", timeout=15, commands=[
        {"command": "start", "description": "Play Crypto Crash Runner"},
        {"command": "leaderboard", "description": "This week's Top 10"},
        {"command": "father", "description": "Owner panel"},
    ])
    try:
        api("setChatMenuButton", timeout=15, menu_button={
            "type": "web_app", "text": "🎮 Play",
            "web_app": {"url": GAME_URL}})
    except Exception:
        pass
    offset = None
    while True:
        try:
            params = {"timeout": 30}
            if offset is not None:
                params["offset"] = offset
            r = requests.post(API + "/getUpdates", json=params,
                              timeout=45)
            data = r.json()
            if not data.get("ok"):
                time.sleep(3)
                continue
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                try:
                    handle_update(upd)
                except Exception as e:
                    print("update error: %s" % e, flush=True)
        except Exception as e:
            print("poll error: %s" % e, flush=True)
            time.sleep(3)


if __name__ == "__main__":
    main()
