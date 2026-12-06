# -*- coding: utf-8 -*-
"""Владелец беседы (100), создатель бота и супер-доступ (101), репорты, автоуведомления, объединения."""
import json
import re
import time

import core as C
from core import (cmd, pager, callback, send_paged, paginate, q, ex, mention, nm, load_names, buttons_kb, answer_event, api, fmt_ts, prio, role_name,
                  members, kick_user, send, unity_peers, chat, record, ensure_chat, kv_get, kv_set, CHAT_BASE, CREATOR_PRIO)
from mod import mention_all, history_lines


def onoff(v):
    return "вкл" if v else "выкл"


# ═══════════ настройки беседы ═══════════
SETTING_KEYS = {"games": "игры и экономика (on/off)", "automod": "автоудаление рекламы и флуда (on/off)", "uved": "приём общих уведомлений (on/off)",
                "maxwarns": "предупреждений до наказания (2-10)", "warn_action": "наказание за лимит предупреждений (kick/ban)"}


@cmd("settings настройки", 100, "[параметр значение] — настройки беседы")
def c_settings(ctx):
    c = chat(ctx.peer)
    if len(ctx.args) >= 2 and ctx.args[0].lower() in SETTING_KEYS:
        k, v = ctx.args[0].lower(), ctx.args[1].lower()
        if k in ("games", "automod", "uved"):
            if v not in ("on", "off", "вкл", "выкл"):
                return ctx.say("Значение: on или off.")
            ex("UPDATE chats SET %s=? WHERE peer=?" % k, (1 if v in ("on", "вкл") else 0, ctx.peer))
        elif k == "maxwarns":
            if not v.isdigit() or not 2 <= int(v) <= 10:
                return ctx.say("Число от 2 до 10.")
            ex("UPDATE chats SET maxwarns=? WHERE peer=?", (int(v), ctx.peer))
        else:
            if v not in ("kick", "ban"):
                return ctx.say("Значение: kick или ban.")
            ex("UPDATE chats SET warn_action=? WHERE peer=?", (v, ctx.peer))
        c = chat(ctx.peer)
        ctx.say("✅ Сохранено.")
    lines = ["⚙️ Настройки беседы %d (изменить: !settings [параметр] [значение])" % (ctx.peer - CHAT_BASE),
             "• games = %s — %s" % (onoff(c["games"]), SETTING_KEYS["games"]), "• automod = %s — %s" % (onoff(c["automod"]), SETTING_KEYS["automod"]),
             "• uved = %s — %s" % (onoff(c["uved"]), SETTING_KEYS["uved"]), "• maxwarns = %d — %s" % (c["maxwarns"], SETTING_KEYS["maxwarns"]),
             "• warn_action = %s — %s" % (c["warn_action"], SETTING_KEYS["warn_action"]),
             "Тишина: %s · приветствие: %s · правила: %s" % (onoff(C.quiet_on(c)), "задано" if c["welcome"] else "нет", "заданы" if c["rules"] else "нет"),
             "Объединение: %s" % (q("SELECT name FROM unities WHERE id=?", (c["unity"],), one=True)["name"] if c["unity"] else "нет")]
    ctx.say("\n".join(lines))


@cmd("setup", 100, "— первичная настройка бота в беседе")
def c_setup(ctx):
    ensure_chat(ctx.peer)
    info = None
    try:
        info = api("messages.getConversationsById", peer_ids=ctx.peer)["items"][0]["chat_settings"]
    except Exception:
        return ctx.say(C.NO_RIGHTS)
    ex("UPDATE chats SET owner=? WHERE peer=?", (info.get("owner_id", 0) or ctx.uid, ctx.peer))
    added = 0
    for a in info.get("admin_ids", []):
        if a > 0 and a != info.get("owner_id") and prio(ctx.peer, a) == 0:
            C.set_prio(ctx.peer, a, 60)
            added += 1
    ctx.say("✅ Беседа настроена.\nВладелец: %s\nАдминистраторов ВК получили роль «%s»: %d\nУчастников: %s\nРоли: !роли · команды: !помощь · настройки: !settings" % (
        mention(info.get("owner_id", ctx.uid)), role_name(ctx.peer, 60), added, info.get("members_count", "?")))


@cmd("sync", 100, "— синхронизация участников беседы")
def c_sync(ctx):
    ms = members(ctx.peer, True)
    now = int(time.time())
    n = 0
    for m in ms:
        if not q("SELECT 1 FROM stats WHERE peer=? AND uid=?", (ctx.peer, m["id"]), one=True):
            ex("INSERT INTO stats(peer,uid,msgs,chars,stickers,first,last) VALUES(?,?,0,0,0,?,?)", (ctx.peer, m["id"], now, now))
            n += 1
    ctx.say("🔄 Синхронизация: участников %d, новых в базе %d." % (len(ms), n))


@cmd("automod", 100, "— включить/выключить автоудаление рекламы")
def c_automod(ctx):
    v = 0 if chat(ctx.peer)["automod"] else 1
    ex("UPDATE chats SET automod=? WHERE peer=?", (v, ctx.peer))
    ctx.say("🛡 Автомодерация %s." % ("включена" if v else "выключена"))


@cmd("games игры", 100, "— включить/выключить экономику и игры в беседе")
def c_games(ctx):
    v = 0 if chat(ctx.peer)["games"] else 1
    ex("UPDATE chats SET games=? WHERE peer=?", (v, ctx.peer))
    ctx.say("🎮 Игры и экономика %s." % ("включены" if v else "выключены"))


@cmd("уведы uved", 100, "— принимать/не принимать общие уведомления создателя бота")
def c_uved(ctx):
    v = 0 if chat(ctx.peer)["uved"] else 1
    ex("UPDATE chats SET uved=? WHERE peer=?", (v, ctx.peer))
    ctx.say("🔔 Общие уведомления %s." % ("включены" if v else "выключены"))


@cmd("owner владелец", 100, "[ID] — передать/назначить владельца беседы")
def c_owner(ctx):
    t, _ = ctx.target()
    if t is None or t < 0 or t == ctx.uid:
        return ctx.say("Формат: !owner [ID]")
    old = chat(ctx.peer)["owner"]
    ex("UPDATE chats SET owner=? WHERE peer=?", (t, ctx.peer))
    C.set_prio(ctx.peer, t, 0)
    if old and old != t:
        C.set_prio(ctx.peer, old, 80)
    record(ctx.peer, t, "новый владелец", ctx.uid)
    ctx.say("👑 %s теперь владелец беседы." % mention(t))


def ensure_role(peer, p, name):
    if not q("SELECT 1 FROM roledef WHERE peer=? AND prio=?", (peer, p), one=True):
        ex("INSERT INTO roledef(peer,prio,name) VALUES(?,?,?)", (peer, p, name))


@cmd("spec", 100, "[ID] — назначить главного администратора (в этой беседе)")
def c_spec(ctx):
    t, _ = ctx.target()
    if t is None or t < 0 or t == ctx.uid or prio(ctx.peer, t) >= 100:
        return ctx.say("Формат: !spec [ID]")
    ensure_role(ctx.peer, 90, "Главный администратор")
    C.set_prio(ctx.peer, t, 90)
    ctx.say("Пользователь %s назначен главным администратором." % mention(t))


@cmd("gspec", 100, "[ID] — назначить главного администратора во всех беседах объединения")
def c_gspec(ctx):
    t, _ = ctx.target()
    if t is None or t < 0 or t == ctx.uid or prio(ctx.peer, t) >= 100:
        return ctx.say("Формат: !gspec [ID]")
    for p in unity_peers(ctx.peer):
        ensure_role(p, 90, "Главный администратор")
        C.set_prio(p, t, 90)
    ctx.say("Пользователь %s назначен главным администратором во всех беседах объединения." % mention(t))


@cmd("wipe", 100, "подтверждаю — полный сброс ников/банов/мутов/предупреждений беседы")
def c_wipe(ctx):
    if not ctx.args or ctx.args[0].lower() != "подтверждаю":
        return ctx.say("⚠️ Это удалит ВСЕ ники, баны, муты и предупреждения этой беседы. Подтвердите: !wipe подтверждаю")
    for t in ("nicks", "bans", "mutes", "warns"):
        ex("DELETE FROM %s WHERE peer=?" % t, (ctx.peer,))
    record(ctx.peer, ctx.uid, "wipe", ctx.uid)
    ctx.say("🧹 Ники, баны, муты и предупреждения беседы сброшены.")


def find_cmd(name):
    return C.CMDS.get(name.lower().lstrip("!/"))


def do_editcmd(ctx, peers):
    c = find_cmd(ctx.args[0]) if ctx.args else None
    if not c or len(ctx.args) < 2 or not ctx.args[1].isdigit() or not 0 <= int(ctx.args[1]) <= 100:
        return ctx.say("Формат: !editcmd [команда] [приоритет 0-100]")
    for p in peers:
        ex("INSERT OR REPLACE INTO cmdprio(peer,cmd,prio) VALUES(?,?,?)", (p, c.canon, int(ctx.args[1])))
    ctx.say("✅ Команда !%s теперь доступна с приоритета %s." % (c.canon, ctx.args[1]))


@cmd("editcmd", 100, "[команда] [приоритет] — изменить минимальный приоритет для команды")
def c_editcmd(ctx):
    do_editcmd(ctx, [ctx.peer])


@cmd("geditcmd", 100, "[команда] [приоритет] — то же во всех беседах объединения")
def c_geditcmd(ctx):
    do_editcmd(ctx, unity_peers(ctx.peer))


@cmd("gedit", 100, "welcome|rules [текст] — редактирование приветствия/правил во всех беседах объединения")
def c_gedit(ctx):
    if len(ctx.args) < 2 or ctx.args[0].lower() not in ("welcome", "rules", "приветствие", "правила"):
        return ctx.say("Формат: !gedit welcome|rules [текст]")
    col = "welcome" if ctx.args[0].lower() in ("welcome", "приветствие") else "rules"
    text = ctx.rest[len(ctx.args[0]):].strip()
    for p in unity_peers(ctx.peer):
        ex("UPDATE chats SET %s=? WHERE peer=?" % col, (text[:3000], p))
    ctx.say("✅ Текст обновлён во всех беседах объединения.")


# ═══════════ gsettings (кнопки на все беседы объединения) ═══════════
GS = [("games", "Игры"), ("quiet", "Тихий режим"), ("uved", "Упоминания/уведомления"), ("automod", "Автомодерация")]


def gs_state(peer):
    c = chat(peer)
    return {"games": c["games"], "uved": c["uved"], "automod": c["automod"], "quiet": 1 if C.quiet_on(c) else 0}


def gs_view(peer, viewer):
    st = gs_state(peer)
    n = len(unity_peers(peer))
    text = "⚙️ Настройки объединения (бесед: %d). Нажатие меняет настройку сразу во всех беседах.\n%s" % (n, "\n".join("%s: %s" % (l, onoff(st[k])) for k, l in GS))
    kb = buttons_kb([[("%s: %s" % (l, onoff(st[k])), {"k": "gset", "a": k, "u": viewer}, "positive" if st[k] else "negative")] for k, l in GS])
    return text, kb


@cmd("gsettings", 100, "— интерактивное меню (кнопки) настроек объединения: игры, тихий режим, уведомления, автомодерация")
def c_gsettings(ctx):
    text, kb = gs_view(ctx.peer, ctx.uid)
    ctx.say(text, kb)


@callback("gset")
def cb_gset(obj, p):
    peer, user = obj["peer_id"], obj["user_id"]
    if p.get("u") != user or prio(peer, user) < 100:
        return answer_event(obj, "Нужны права владельца беседы.")
    k = p["a"]
    new = 0 if gs_state(peer)[k] else 1
    for pe in unity_peers(peer):
        if k == "quiet":
            ex("UPDATE chats SET quiet_until=? WHERE peer=?", (-1 if new else 0, pe))
        else:
            ex("UPDATE chats SET %s=? WHERE peer=?" % k, (new, pe))
    text, kb = gs_view(peer, user)
    api("messages.edit", peer_id=peer, conversation_message_id=obj["conversation_message_id"], message=text, keyboard=kb)
    answer_event(obj, "Сохранено во всех беседах объединения")


# ═══════════ объединения ═══════════
@cmd("createunity", 100, "[название] — создать объединение бесед и добавить в него эту беседу")
def c_createunity(ctx):
    name = ctx.rest.strip()
    if not 2 <= len(name) <= 40:
        return ctx.say("Формат: !createunity [название]")
    if chat(ctx.peer)["unity"]:
        return ctx.say("Эта беседа уже в объединении. Сначала !removeunity.")
    cur = ex("INSERT INTO unities(name,owner) VALUES(?,?)", (name, ctx.uid))
    ex("UPDATE chats SET unity=? WHERE peer=?", (cur.lastrowid, ctx.peer))
    ctx.say("🔗 Объединение «%s» создано (ID %d). Чтобы добавить беседу, владелец пишет в ней: !addunity %d" % (name, cur.lastrowid, cur.lastrowid))


@cmd("addunity", 100, "[ID объединения] — добавить эту беседу в объединение (команду пишет владелец объединения)")
def c_addunity(ctx):
    if not ctx.args or not ctx.args[0].isdigit():
        return ctx.say("Формат: !addunity [ID объединения]")
    u = q("SELECT * FROM unities WHERE id=?", (int(ctx.args[0]),), one=True)
    if not u or (u["owner"] != ctx.uid and not C.is_ws(ctx.uid)):
        return ctx.say("Объединение не найдено или вы не его владелец.")
    if chat(ctx.peer)["unity"]:
        return ctx.say("Эта беседа уже в объединении.")
    ex("UPDATE chats SET unity=? WHERE peer=?", (u["id"], ctx.peer))
    ctx.say("🔗 Беседа добавлена в объединение «%s»." % u["name"])


@cmd("removeunity", 100, "— убрать эту беседу из объединения")
def c_removeunity(ctx):
    uid = chat(ctx.peer)["unity"]
    if not uid:
        return ctx.say("Эта беседа не состоит в объединении.")
    ex("UPDATE chats SET unity=0 WHERE peer=?", (ctx.peer,))
    if not q("SELECT 1 FROM chats WHERE unity=?", (uid,), one=True):
        ex("DELETE FROM unities WHERE id=?", (uid,))
    ctx.say("Беседа убрана из объединения.")


@cmd("editunity", 100, "[новое название] — переименовать объединение")
def c_editunity(ctx):
    uid = chat(ctx.peer)["unity"]
    if not uid or not 2 <= len(ctx.rest) <= 40:
        return ctx.say("Формат: !editunity [название] (беседа должна быть в объединении)")
    ex("UPDATE unities SET name=? WHERE id=?", (ctx.rest, uid))
    ctx.say("✅ Объединение переименовано.")


@cmd("unity", 100, "— информация об объединении этой беседы")
def c_unity(ctx):
    uid = chat(ctx.peer)["unity"]
    u = q("SELECT * FROM unities WHERE id=?", (uid,), one=True) if uid else None
    if not u:
        return ctx.say("Эта беседа не состоит в объединении. Создать: !createunity [название]")
    ps = unity_peers(ctx.peer)
    ctx.say("🔗 Объединение «%s» (ID %d)\nВладелец: %s\nБесед: %d (%s)" % (u["name"], u["id"], mention(u["owner"]), len(ps), ", ".join(str(p - CHAT_BASE) for p in ps)))


# ═══════════ автоуведомления ═══════════
def next_daily(hhmm):
    h, m = map(int, hhmm.split(":"))
    now = time.time() + 10800
    day = now - now % 86400
    t = day + h * 3600 + m * 60
    if t <= now:
        t += 86400
    return int(t - 10800)


def add_notice(peer, spec, text, by):
    if re.fullmatch(r"\d{1,2}:\d{2}", spec):
        h, m = map(int, spec.split(":"))
        if h > 23 or m > 59:
            return None
        kind, nxt = "daily", next_daily(spec)
    elif spec.isdigit() and 1 <= int(spec) <= 720:
        kind, nxt = "hours", int(time.time()) + int(spec) * 3600
    else:
        return None
    return ex("INSERT INTO notices(peer,kind,val,text,next_ts,by) VALUES(?,?,?,?,?,?)", (peer, kind, spec, text[:1000], nxt, by)).lastrowid


@cmd("timeuved", 80, "[ЧАСЫ] [текст] — автоуведомление в беседе каждые N часов. Пример: !timeuved 2 Не забудьте про собрание! Отключить: !timeuved off")
def c_timeuved(ctx):
    if ctx.args and ctx.args[0].lower() in ("off", "выкл"):
        n = ex("DELETE FROM notices WHERE peer=?", (ctx.peer,)).rowcount
        return ctx.say("Автоуведомления беседы отключены: %d." % n)
    if len(ctx.args) < 2 or not ctx.args[0].isdigit():
        rows = q("SELECT * FROM notices WHERE peer=?", (ctx.peer,))
        return ctx.say("Формат: !timeuved [часы 1-720] [текст]\nАктивных: %d" % len(rows))
    ex("DELETE FROM notices WHERE peer=?", (ctx.peer,))
    nid = add_notice(ctx.peer, ctx.args[0], ctx.rest[len(ctx.args[0]):].strip(), ctx.uid)
    ctx.say("⏰ Автоуведомление включено: каждые %s ч." % ctx.args[0] if nid else "Часы: число от 1 до 720.")


def tick_notices():
    """Вызывается раз в ~30 секунд из bot.py."""
    now = int(time.time())
    for n in q("SELECT * FROM notices WHERE next_ts<=?", (now,)):
        if n["kind"] == "hours":
            nxt = now + int(n["val"]) * 3600
        else:
            nxt = next_daily(n["val"])
        ex("UPDATE notices SET next_ts=? WHERE id=?", (nxt, n["id"]))
        targets = [n["peer"]] if n["peer"] else [r["peer"] for r in q("SELECT peer FROM chats WHERE uved=1")]
        for p in targets:
            send(p, "🔔 " + n["text"])


@cmd("gtimeuvedg", 101, "[часы] или [ЧЧ:ММ] [текст] — глобальное автоуведомление во все беседы каждые N часов или ежедневно. Отключить: off", pm=True)
def c_gtimeuvedg(ctx):
    if ctx.args and ctx.args[0].lower() in ("off", "выкл"):
        n = ex("DELETE FROM notices WHERE peer=0").rowcount
        return ctx.say("Глобальные автоуведомления отключены: %d." % n)
    if len(ctx.args) < 2:
        return ctx.say("Формат: !gtimeuvedg [часы] [текст] или !gtimeuvedg [ЧЧ:ММ] [текст]")
    nid = add_notice(0, ctx.args[0], ctx.rest[len(ctx.args[0]):].strip(), ctx.uid)
    ctx.say("⏰ Глобальное автоуведомление включено (№%d)." % nid if nid else "Формат времени: часы (1-720) или ЧЧ:ММ.")


# ═══════════ создатель бота и супер-доступ (101) ═══════════
@cmd("addws", 101, "[ID/ссылка] — выдать или забрать полный доступ ко всем командам бота (только создатель)", pm=True)
def c_addws(ctx):
    if ctx.uid != C.OWNER_ID:
        return ctx.say("Выдавать супер-доступ может только создатель бота.")
    t, _ = ctx.target()
    if t is None or t < 0 or t == C.OWNER_ID:
        return ctx.say("Формат: !addws [ID]")
    if q("SELECT 1 FROM ws WHERE uid=?", (t,), one=True):
        ex("DELETE FROM ws WHERE uid=?", (t,))
        return ctx.say("Супер-доступ у %s отозван." % mention(t))
    ex("INSERT INTO ws(uid) VALUES(?)", (t,))
    ctx.say("✅ %s получил супер-доступ." % mention(t))


@cmd("setlog", 101, "[ID беседы] — установить (или показать) общий лог-чат бота. Для отключения: !setlog 0", pm=True)
def c_setlog(ctx):
    if not ctx.args:
        cur = int(kv_get("logchat", "0") or 0)
        return ctx.say("Лог-чат: %s" % ("беседа %d" % (cur - CHAT_BASE) if cur else "не задан"))
    if not ctx.args[0].isdigit():
        return ctx.say("Формат: !setlog [номер беседы] (0 — отключить)")
    n = int(ctx.args[0])
    kv_set("logchat", n + CHAT_BASE if n else 0)
    ctx.say("📝 Лог-чат %s." % ("установлен: беседа %d" % n if n else "отключён"))


def mass_call(ctx, reason, only_uved):
    n = 0
    for r in q("SELECT peer FROM chats WHERE %s" % ("uved=1" if only_uved else "1=1")):
        try:
            n += mention_all(r["peer"], "📣 " + (reason or "Важное объявление!"))
        except Exception:
            pass
    ctx.say("Вызвано участников: %d." % n)


@cmd("zovvv", 101, "[причина] — общий вызов всех участников во всех беседах бота, без учёта настройки !уведы", pm=True)
def c_zovvv(ctx):
    mass_call(ctx, ctx.rest, False)


@cmd("gzovg", 101, "[причина] — общий вызов всех участников во всех беседах, где включена настройка !уведы", pm=True)
def c_gzovg(ctx):
    mass_call(ctx, ctx.rest, True)


@pager("listunities")
def p_unities(peer, viewer, arg, page):
    rows = q("SELECT u.id id, u.name name, u.owner owner, COUNT(c.peer) n FROM unities u LEFT JOIN chats c ON c.unity=u.id GROUP BY u.id ORDER BY u.id")
    if not rows:
        return "Объединений пока нет.", 1, None
    items, pages, page = paginate(rows, page, 10)
    load_names([r["owner"] for r in items])
    return "🔗 Объединения (стр. %d/%d):\n%s" % (page, pages, "\n".join("%d. «%s» — бесед: %d, владелец: %s" % (r["id"], r["name"], r["n"], nm(r["owner"])) for r in items)), pages, None


@cmd("listunities", 101, "[страница] — список всех объединений бота с пагинацией", pm=True)
def c_listunities(ctx):
    send_paged(ctx, "listunities", "", int(ctx.args[0]) if ctx.args and ctx.args[0].isdigit() else 1)


_cinfo = {}


def chat_info(peer):
    c = _cinfo.get(peer)
    if c and time.time() - c[0] < 300:
        return c[1]
    try:
        s = api("messages.getConversationsById", peer_ids=peer)["items"][0]["chat_settings"]
    except Exception:
        s = {}
    _cinfo[peer] = (time.time(), s)
    return s


@pager("chatlist")
def p_chatlist(peer, viewer, arg, page):
    rows = [r["peer"] for r in q("SELECT peer FROM chats ORDER BY peer")]
    items, pages, page = paginate(rows, page, 8)
    if arg:
        rows = [p for p in rows if arg.lower() in chat_info(p).get("title", "").lower() or arg == str(p - CHAT_BASE)]
        items, pages, page = paginate(rows, page, 8)
    if not rows:
        return "Бесед не найдено.", 1, None
    lines = []
    for p in items:
        s = chat_info(p)
        lines.append("%d. %s — участников: %s" % (p - CHAT_BASE, s.get("title", "(без названия)"), s.get("members_count", "?")))
    return "💬 Беседы бота (стр. %d/%d, всего %d):\n%s\n\nПодробности: !chatlist [ID беседы]" % (page, pages, len(rows), "\n".join(lines)), pages, None


@cmd("chatlist", 101, "[ID беседы / поиск] — список всех бесед бота с пагинацией и поиском; с ID — подробная информация", pm=True)
def c_chatlist(ctx):
    if ctx.args and ctx.args[0].isdigit() and q("SELECT 1 FROM chats WHERE peer=?", (int(ctx.args[0]) + CHAT_BASE,), one=True):
        p = int(ctx.args[0]) + CHAT_BASE
        s = chat_info(p)
        c = chat(p)
        ids = [s.get("owner_id", 0)] + list(s.get("admin_ids", []))
        load_names(ids)
        return ctx.say("💬 Беседа %d: %s\nСоздатель: %s\nАдминистраторы ВК: %s\nУчастников: %s\nОбъединение: %s\nИгры: %s · автомодерация: %s" % (
            p - CHAT_BASE, s.get("title", "?"), mention(s["owner_id"]) if s.get("owner_id") else "?", ", ".join(mention(a) for a in s.get("admin_ids", []) if a > 0) or "нет",
            s.get("members_count", "?"), c["unity"] or "нет", onoff(c["games"]), onoff(c["automod"])))
    send_paged(ctx, "chatlist", ctx.rest)


@cmd("userchats", 101, "[ID/ссылка] — показать все беседы, в которых состоит указанный пользователь", pm=True)
def c_userchats(ctx):
    t, _ = ctx.target()
    if t is None:
        return ctx.say("Формат: !userchats [ID]")
    rows = q("SELECT peer FROM stats WHERE uid=? ORDER BY peer", (t,))
    ctx.say("Беседы %s (по данным бота, %d):\n%s" % (mention(t), len(rows), "\n".join("• %d — %s, участников: %s" % (r["peer"] - CHAT_BASE, chat_info(r["peer"]).get("title", "?"), chat_info(r["peer"]).get("members_count", "?"))
                                                                                    for r in rows[:30]) or "ничего не найдено"))


@cmd("ahistory", 101, "[ID/ссылка] — история наказаний пользователя во всех беседах", pm=True)
def c_ahistory(ctx):
    t, _ = ctx.target()
    if t is None:
        return ctx.say("Формат: !ahistory [ID]")
    lines = history_lines(t, None, 25)
    ctx.say("История %s во всех беседах:\n%s" % (mention(t), "\n".join(lines)) if lines else "Наказаний нет.")


@cmd("checkban", 101, "[ID/ссылка] — проверка блокировки во всех чатах", pm=True)
def c_checkban(ctx):
    t, _ = ctx.target()
    if t is None:
        return ctx.say("Формат: !checkban [ID]")
    now = int(time.time())
    rows = q("SELECT * FROM bans WHERE uid=? AND (until=0 OR until>?)", (t, now))
    ctx.say("🚫 %s заблокирован в беседах (%d): %s" % (mention(t), len(rows), ", ".join(str(r["peer"] - CHAT_BASE) for r in rows)) if rows else "%s нигде не заблокирован." % mention(t))


# ═══════════ репорты ═══════════
@cmd("report репорт", 0, "[текст] — отправить репорт (жалобу/идею) владельцу/старшим", pm=True)
def c_report(ctx):
    if len(ctx.rest) < 5:
        return ctx.say("Формат: /report [текст жалобы или идеи, не короче 5 символов]")
    last = q("SELECT MAX(ts) m FROM reports WHERE uid=?", (ctx.uid,), one=True)["m"] or 0
    if time.time() - last < 60:
        return ctx.say("Репорты можно отправлять раз в минуту.")
    rid = ex("INSERT INTO reports(uid,peer,text,ts) VALUES(?,?,?,?)", (ctx.uid, ctx.peer, ctx.rest[:3000], int(time.time()))).lastrowid
    ex("INSERT INTO report_msgs(rid,uid,text,ts) VALUES(?,?,?,?)", (rid, ctx.uid, ctx.rest[:3000], int(time.time())))
    if kv_get("report_on", "1") == "1":
        dest = int(kv_get("report_peer", "0") or 0) or C.OWNER_ID
        if dest:
            send(dest, "🎫 Новый репорт №%d от %s:\n%s\n\nПодробнее: !getreport %d" % (rid, mention(ctx.uid), ctx.rest[:500], rid))
    ctx.say("Ваш репорт отправлен администрации. Ожидайте ответа.")


def ticket_card(r):
    return "🎫 Тикет №%d · %s\nОт: %s (беседа %s)\nДата: %s\nСтатус: %s%s\n\n%s" % (
        r["id"], "новый" if r["status"] == "new" else "в работе" if r["status"] == "work" else "закрыт", mention(r["uid"]),
        (r["peer"] - CHAT_BASE) if r["peer"] > CHAT_BASE else "ЛС", fmt_ts(r["ts"]), r["status"], (" · взял: " + mention(r["taker"])) if r["taker"] else "", r["text"][:1500])


@cmd("reports", 101, "— список открытых тикетов поддержки от пользователей", pm=True)
def c_reports(ctx):
    rows = q("SELECT * FROM reports WHERE status<>'closed' ORDER BY id DESC LIMIT 20")
    ctx.say("🎫 Открытые тикеты (%d):\n%s" % (len(rows), "\n".join("№%d · %s · %s" % (r["id"], nm(r["uid"]), r["text"][:60].replace("\n", " ")) for r in rows)) if rows else "Открытых тикетов нет.")


@cmd("getreport", 101, "[номер тикета] — подробная карточка тикета с кнопками действий (взять в работу/закрыть)", pm=True)
def c_getreport(ctx):
    r = q("SELECT * FROM reports WHERE id=?", (int(ctx.args[0]),), one=True) if ctx.args and ctx.args[0].isdigit() else None
    if not r:
        return ctx.say("Формат: !getreport [номер]. Список: !reports")
    ctx.say(ticket_card(r), buttons_kb([[("Взять в работу", {"k": "rep", "a": "work", "i": r["id"]}, "primary"), ("Закрыть", {"k": "rep", "a": "close", "i": r["id"]}, "negative")]]))


@callback("rep")
def cb_rep(obj, p):
    if not C.is_ws(obj["user_id"]):
        return answer_event(obj, "Нет доступа.")
    st = "work" if p["a"] == "work" else "closed"
    ex("UPDATE reports SET status=?, taker=? WHERE id=?", (st, obj["user_id"], p["i"]))
    r = q("SELECT * FROM reports WHERE id=?", (p["i"],), one=True)
    api("messages.edit", peer_id=obj["peer_id"], conversation_message_id=obj["conversation_message_id"], message=ticket_card(r),
        keyboard=buttons_kb([[("Закрыть", {"k": "rep", "a": "close", "i": r["id"]}, "negative")]]) if st == "work" else json.dumps({"inline": True, "buttons": []}))
    if st == "closed":
        send(r["uid"] if r["peer"] < CHAT_BASE else r["peer"], "Ваш тикет №%d закрыт. Спасибо за обращение!" % r["id"])
    answer_event(obj, "Готово")


@cmd("getdialog", 101, "[номер тикета] — показать полный текст обращения пользователя из тикета", pm=True)
def c_getdialog(ctx):
    rid = int(ctx.args[0]) if ctx.args and ctx.args[0].isdigit() else 0
    rows = q("SELECT * FROM report_msgs WHERE rid=? ORDER BY id", (rid,))
    if not rows:
        return ctx.say("Тикет не найден.")
    load_names([r["uid"] for r in rows])
    ctx.say("💬 Тикет №%d:\n%s" % (rid, "\n".join("[%s] %s: %s" % (fmt_ts(r["ts"]), nm(r["uid"]), r["text"]) for r in rows)))


@cmd("ответ reply", 101, "[номер тикета] [текст] — ответить пользователю по тикету", pm=True)
def c_answer(ctx):
    r = q("SELECT * FROM reports WHERE id=?", (int(ctx.args[0]),), one=True) if ctx.args and ctx.args[0].isdigit() else None
    text = ctx.rest[len(ctx.args[0]):].strip() if r else ""
    if not r or not text:
        return ctx.say("Формат: !ответ [номер тикета] [текст]")
    ex("INSERT INTO report_msgs(rid,uid,text,ts) VALUES(?,?,?,?)", (r["id"], ctx.uid, text, int(time.time())))
    ex("UPDATE reports SET status='work', taker=? WHERE id=? AND status='new'", (ctx.uid, r["id"]))
    send(r["uid"] if r["peer"] < CHAT_BASE else r["peer"], "💬 Ответ по вашему тикету №%d:\n%s" % (r["id"], text))
    ctx.say("Ответ отправлен.")


@cmd("reportedit", 101, "toggle | notify [peerId] — настройки уведомлений о новых тикетах", pm=True)
def c_reportedit(ctx):
    if ctx.args and ctx.args[0].lower() == "toggle":
        v = "0" if kv_get("report_on", "1") == "1" else "1"
        kv_set("report_on", v)
        return ctx.say("Уведомления о тикетах %s." % ("включены" if v == "1" else "выключены"))
    if len(ctx.args) >= 2 and ctx.args[0].lower() == "notify" and ctx.args[1].isdigit():
        n = int(ctx.args[1])
        kv_set("report_peer", n + CHAT_BASE if n else 0)
        return ctx.say("Уведомления о тикетах: %s." % ("беседа %d" % n if n else "личные сообщения создателю"))
    ctx.say("Формат: !reportedit toggle | !reportedit notify [номер беседы]")
