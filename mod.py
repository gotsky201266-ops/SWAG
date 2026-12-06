# -*- coding: utf-8 -*-
"""Команды: общие, помощник (20), модератор (40), администратор (60), ст. администратор (80)."""
import time

import core as C
from core import (ALL, CMDS, cmd, pager, send_paged, paginate, q, ex, mention, nm, load_names, fmt_ts, fmt_dur, parse_dur, prio, role_name,
                  find_role, set_prio, record, members, kick_user, delete_msgs, send, role_defs, unity_peers, chat, CREATOR_PRIO, NO_RIGHTS, ensure_chat)

SECTIONS = [("0", "Общие"), ("g", "Игры"), ("20", "Помощник"), ("40", "Модератор"), ("60", "Админ"), ("80", "Ст. админ"), ("100", "Владелец"), ("101", "Создатель")]
SECTION_TITLES = {"0": "Общие команды (доступны всем)", "g": "Игровые команды (при включённом !games)", "20": "Команды помощника (приоритет ≥ 20)",
                  "40": "Команды модератора (приоритет ≥ 40)", "60": "Команды администратора (приоритет ≥ 60)",
                  "80": "Команды старшего администратора (приоритет ≥ 80)", "100": "Команды владельца (приоритет 100)",
                  "101": "Команды для создателя бота и людей с супер-доступом"}


@pager("help")
def p_help(peer, viewer, arg, page):
    sec = arg or "0"
    lines = ["📖 " + SECTION_TITLES.get(sec, "Команды"), ""]
    for c in ALL:
        ok = c.games if sec == "g" else ((not c.games) and str(c.prio) == sec)
        if ok:
            lines.append("!%s %s" % (" / !".join(c.names), c.desc))
    lines += ["", "Вместо ID можно упомянуть пользователя, переслать его сообщение или дать ссылку на профиль."]
    row1 = [(l, s) for s, l in SECTIONS[:4]]
    row2 = [(l, s) for s, l in SECTIONS[4:]]
    return "\n".join(lines), 1, [row1, row2]


@cmd("помощь команды help", 0, "— список команд с кнопками", noprefix=True)
def c_help(ctx):
    send_paged(ctx, "help", "0")


@cmd("пинг статус ping", 0, "— проверка, что бот работает", noprefix=True)
def c_ping(ctx):
    t0 = time.time()
    ctx.say("🏓 Бот работает. Беседа: %d, ваша роль: %s." % (ctx.peer - C.CHAT_BASE, role_name(ctx.peer, ctx.level)))


@cmd("правила rules", 0, "— показывает правила беседы", noprefix=True)
def c_rules(ctx):
    r = chat(ctx.peer)["rules"]
    ctx.say("Правила беседы:\n" + r if r else "Правила беседы пока не заданы.")


@cmd("роли roles", 0, "— список ролей беседы с приоритетами", noprefix=True)
def c_roles(ctx):
    ctx.say("Список доступных ролей (в скобках указан приоритет):\n\n" + "\n".join("%s(%d);" % (r["name"], r["prio"]) for r in role_defs(ctx.peer)))


@cmd("админы admins staff", 0, "— список администрации беседы", noprefix=True)
def c_admins(ctx):
    rows = q("SELECT uid,prio FROM roles WHERE peer=? AND prio>0 ORDER BY prio DESC", (ctx.peer,))
    c = chat(ctx.peer)
    ids = [r["uid"] for r in rows] + ([c["owner"]] if c["owner"] else [])
    load_names(ids)
    lines = ["Администрация беседы:"]
    if c["owner"]:
        lines.append("%s — %s" % (mention(c["owner"]), role_name(ctx.peer, 100)))
    for r in rows:
        if r["uid"] != c["owner"]:
            lines.append("%s — %s (%d)" % (mention(r["uid"]), role_name(ctx.peer, r["prio"]), r["prio"]))
    ctx.say("\n".join(lines) if len(lines) > 1 else "В беседе пока нет администрации.")


@cmd("онлайн online", 0, "— список участников онлайн")
def c_online(ctx):
    on = [m for m in members(ctx.peer, True) if m["online"]]
    ctx.say("🟢 Онлайн (%d):\n%s" % (len(on), "\n".join("• " + mention(m["id"]) for m in on[:60])) if on else "Сейчас никого онлайн.")


@cmd("thereid myid", 0, "— узнать ID текущей беседы")
def c_thereid(ctx):
    ctx.say("ID этой беседы: %d" % ctx.peer)


def history_lines(uid, peer=None, limit=15):
    rows = q("SELECT * FROM punish WHERE uid=? %s ORDER BY id DESC LIMIT ?" % ("AND peer=?" if peer else ""), (uid, peer, limit) if peer else (uid, limit))
    load_names([r["by"] for r in rows])
    return ["%d. %s · %s%s%s" % (i, fmt_ts(r["ts"]), r["kind"], (" · " + mention(r["by"])) if r["by"] else " · авто", (" · " + r["details"]) if r["details"] else "")
            for i, r in enumerate(rows, 1)]


@cmd("history история", 0, "— история своих наказаний (администрации: !history [ID])")
def c_history(ctx):
    t, _ = ctx.target()
    if t and t != ctx.uid:
        if ctx.level < 60:
            return ctx.say(C.role_deny_text(ctx.peer, 60, ctx.level))
    else:
        t = ctx.uid
    lines = history_lines(t, ctx.peer)
    ctx.say("История наказаний %s:\n%s" % (mention(t), "\n".join(lines)) if lines else "Наказаний нет. Так держать!")


@cmd("упоминать", 0, "/ !неупоминать — включить/выключить упоминание себя в !вызов")
def c_mentionon(ctx):
    ex("INSERT OR IGNORE INTO users(uid) VALUES(?)", (ctx.uid,))
    ex("UPDATE users SET noping=0 WHERE uid=?", (ctx.uid,))
    ctx.say("Теперь вы будете упомянуты в !вызов и !гвызов.")


@cmd("неупоминать", 0, "")
def c_mentionoff(ctx):
    ex("INSERT OR IGNORE INTO users(uid) VALUES(?)", (ctx.uid,))
    ex("UPDATE users SET noping=1 WHERE uid=?", (ctx.uid,))
    ctx.say("Вы больше не будете упомянуты в !вызов и !гвызов.")


# ═══════════ помощник (20) ═══════════
def parse_target_args(ctx):
    t, rest = ctx.target()
    return t, rest, ctx.need(t)


@cmd("мут mute", 20, "[ID] (минуты) (причина) — заглушить пользователя. Пример: !мут @ivan 30 Флуд")
def c_mute(ctx):
    t, rest, err = parse_target_args(ctx)
    if err:
        return ctx.say(err)
    sec, reason = 30 * 60, rest
    if rest:
        s = parse_dur([rest[0]])
        if s:
            sec, reason = s, rest[1:]
    reason = " ".join(reason)
    now = int(time.time())
    ex("INSERT OR REPLACE INTO mutes(peer,uid,until,by,ts,reason) VALUES(?,?,?,?,?,?)", (ctx.peer, t, now + sec, ctx.uid, now, reason))
    record(ctx.peer, t, "мут", ctx.uid, "%s %s" % (fmt_dur(sec), reason))
    ctx.say("🔇 %s замучен на %s.%s" % (mention(t), fmt_dur(sec), (" Причина: %s." % reason) if reason else ""))


@cmd("унмут unmute", 20, "[ID] — снять мут")
def c_unmute(ctx):
    t, _ = ctx.target()
    if t is None:
        return ctx.say("Укажите пользователя.")
    ok = ex("DELETE FROM mutes WHERE peer=? AND uid=?", (ctx.peer, t)).rowcount > 0
    if ok:
        record(ctx.peer, t, "размут", ctx.uid)
    ctx.say("🔊 С %s снят мут." % mention(t) if ok else "У пользователя нет мута.")


@cmd("кик kick", 20, "[ID] (причина) — исключить пользователя из беседы")
def c_kick(ctx):
    t, rest, err = parse_target_args(ctx)
    if err:
        return ctx.say(err)
    if not kick_user(ctx.peer, t):
        return ctx.say(NO_RIGHTS + "\n(или пользователя уже нет в беседе)")
    record(ctx.peer, t, "кик", ctx.uid, " ".join(rest))
    ctx.say("👢 %s исключён из беседы.%s" % (mention(t), (" Причина: %s." % " ".join(rest)) if rest else ""))


def add_warn(ctx, t, reason):
    ex("INSERT INTO warns(peer,uid,by,ts,reason,active) VALUES(?,?,?,?,?,1)", (ctx.peer, t, ctx.uid, int(time.time()), reason))
    record(ctx.peer, t, "предупреждение", ctx.uid, reason)
    n = q("SELECT COUNT(*) c FROM warns WHERE peer=? AND uid=? AND active=1", (ctx.peer, t), one=True)["c"]
    c = chat(ctx.peer)
    text = "%s получил предупреждение (%d/%d).%s" % (mention(t), n, c["maxwarns"], (" Причина: %s." % reason) if reason else "")
    if n >= c["maxwarns"]:
        ex("UPDATE warns SET active=0 WHERE peer=? AND uid=?", (ctx.peer, t))
        if c["warn_action"] == "ban":
            ex("INSERT OR REPLACE INTO bans(peer,uid,until,by,ts,reason) VALUES(?,?,?,?,?,?)", (ctx.peer, t, 0, 0, int(time.time()), "лимит предупреждений"))
            kick_user(ctx.peer, t)
            record(ctx.peer, t, "бан", 0, "лимит предупреждений")
            text += "\n🚫 Лимит предупреждений: пользователь заблокирован."
        else:
            kick_user(ctx.peer, t)
            record(ctx.peer, t, "кик", 0, "лимит предупреждений")
            text += "\n👢 Лимит предупреждений: пользователь исключён."
    return text


@cmd("пред варн warn", 20, "[ID] (причина) — выдать предупреждение. Пример: !пред @ivan Оскорбления")
def c_warn(ctx):
    t, rest, err = parse_target_args(ctx)
    if err:
        return ctx.say(err)
    ctx.say(add_warn(ctx, t, " ".join(rest)))


@cmd("унварн снятьпред unwarn", 20, "[ID] — снять последнее предупреждение")
def c_unwarn(ctx):
    t, _ = ctx.target()
    if t is None:
        return ctx.say("Укажите пользователя.")
    r = q("SELECT id FROM warns WHERE peer=? AND uid=? AND active=1 ORDER BY id DESC LIMIT 1", (ctx.peer, t), one=True)
    if not r:
        return ctx.say("У пользователя нет активных предупреждений.")
    ex("UPDATE warns SET active=0 WHERE id=?", (r["id"],))
    record(ctx.peer, t, "снято предупреждение", ctx.uid)
    n = q("SELECT COUNT(*) c FROM warns WHERE peer=? AND uid=? AND active=1", (ctx.peer, t), one=True)["c"]
    ctx.say("✅ Предупреждение снято. У %s осталось: %d/%d." % (mention(t), n, chat(ctx.peer)["maxwarns"]))


@cmd("предупреждения getwarns", 20, "[ID] — количество активных предупреждений")
def c_getwarns(ctx):
    t, _ = ctx.target()
    t = t or ctx.uid
    n = q("SELECT COUNT(*) c FROM warns WHERE peer=? AND uid=? AND active=1", (ctx.peer, t), one=True)["c"]
    ctx.say("%s: активных предупреждений %d/%d." % (mention(t), n, chat(ctx.peer)["maxwarns"]))


@cmd("getwarn", 20, "[ID] — подробный список предупреждений пользователя")
def c_getwarn(ctx):
    t, _ = ctx.target()
    t = t or ctx.uid
    rows = q("SELECT * FROM warns WHERE peer=? AND uid=? AND active=1 ORDER BY id", (ctx.peer, t))
    if not rows:
        return ctx.say("У пользователя нет предупреждений.")
    load_names([r["by"] for r in rows])
    ctx.say("Пользователь имеет предупреждения.\n" + "\n".join("%d. Выдал: %s | %d | %s%s" % (i, nm(r["by"]), r["by"], fmt_ts(r["ts"]), (" | " + r["reason"]) if r["reason"] else "")
                                                         for i, r in enumerate(rows, 1)))


@cmd("getban", 20, "[ID] — подробный список банов пользователя")
def c_getban(ctx):
    t, _ = ctx.target()
    t = t or ctx.uid
    r = C.active_row("bans", ctx.peer, t)
    if not r:
        return ctx.say("Пользователь не находится в списке заблокированных.")
    ctx.say("Информация о блокировке %s:\nПользователь находится в списке заблокированных.\nЗаблокировал: %s\nДата блокировки: %s\nСрок блокировки: %s\nПричина: %s" % (
        nm(t), nm(r["by"]) if r["by"] else "автоматически", fmt_ts(r["ts"]), ("до " + fmt_ts(r["until"])) if r["until"] else "навсегда", r["reason"] or "не указана"))


@cmd("getmute", 20, "[ID] — подробный список мутов пользователя")
def c_getmute(ctx):
    t, _ = ctx.target()
    t = t or ctx.uid
    r = C.active_row("mutes", ctx.peer, t)
    if not r:
        return ctx.say("У пользователя нет мута.")
    ctx.say("Информация о муте %s:\nЗамутил: %s\nДата мута: %s\nИстекает: до %s\nПричина: %s" % (
        nm(t), nm(r["by"]) if r["by"] else "автоматически", fmt_ts(r["ts"]), fmt_ts(r["until"]), r["reason"] or "не указана"))


@pager("warnlist")
def p_warnlist(peer, viewer, arg, page):
    rows = q("SELECT uid, COUNT(*) c FROM warns WHERE peer=? AND active=1 GROUP BY uid ORDER BY c DESC, uid", (peer,))
    items, pages, page = paginate(rows, page, 10)
    load_names([r["uid"] for r in items])
    mx = chat(peer)["maxwarns"]
    if not rows:
        return "Активных предупреждений нет.", 1, None
    base = (page - 1) * 10
    return "⚠️ Участники с предупреждениями (стр. %d/%d):\n%s" % (page, pages, "\n".join("%d. %s — %d/%d" % (base + i, mention(r["uid"]), r["c"], mx) for i, r in enumerate(items, 1))), pages, None


@cmd("warnlist преды", 20, "— постраничный список всех, у кого есть варны")
def c_warnlist(ctx):
    send_paged(ctx, "warnlist")


@cmd("бан ban", 20, "[ID] (дни) (причина) — заблокировать в беседе. Пример: !бан @ivan 7 Спам")
def c_ban(ctx):
    t, rest, err = parse_target_args(ctx)
    if err:
        return ctx.say(err)
    days, reason = 0, rest
    if rest and rest[0].isdigit():
        days, reason = min(int(rest[0]), 3650), rest[1:]
    reason = " ".join(reason)
    now = int(time.time())
    ex("INSERT OR REPLACE INTO bans(peer,uid,until,by,ts,reason) VALUES(?,?,?,?,?,?)", (ctx.peer, t, now + days * 86400 if days else 0, ctx.uid, now, reason))
    kicked = kick_user(ctx.peer, t)
    record(ctx.peer, t, "бан", ctx.uid, "%s %s" % ("%d дн" % days if days else "навсегда", reason))
    text = "🚫 %s заблокирован %s.%s" % (mention(t), ("на %d дн" % days) if days else "навсегда", (" Причина: %s." % reason) if reason else "")
    if not kicked:
        text += "\n(Не удалось исключить сразу: нет прав или человека нет в беседе. Блокировка сработает при входе.)"
    ctx.say(text)


@cmd("унбан unban", 20, "[ID] — снять блокировку")
def c_unban(ctx):
    t, _ = ctx.target()
    if t is None:
        return ctx.say("Укажите пользователя (ID, ссылка или упоминание).")
    ok = ex("DELETE FROM bans WHERE peer=? AND uid=?", (ctx.peer, t)).rowcount > 0
    if ok:
        record(ctx.peer, t, "разбан", ctx.uid)
    ctx.say("✅ %s разблокирован." % mention(t) if ok else "Этот пользователь не заблокирован.")


@cmd("ник nick", 20, "[ID] — узнать никнейм пользователя")
def c_nick(ctx):
    t, _ = ctx.target()
    t = t or ctx.uid
    r = q("SELECT nick FROM nicks WHERE peer=? AND uid=?", (ctx.peer, t), one=True)
    ctx.say("Ник %s: %s" % (mention(t), r["nick"]) if r else "У %s нет никнейма." % mention(t))


def set_nick_in(peers, uid, nick):
    for p in peers:
        if nick:
            ex("INSERT OR REPLACE INTO nicks(peer,uid,nick) VALUES(?,?,?)", (p, uid, nick))
        else:
            ex("DELETE FROM nicks WHERE peer=? AND uid=?", (p, uid))


@cmd("сник setnick", 20, "[ID] [никнейм] — установить никнейм")
def c_setnick(ctx):
    t, rest = ctx.target()
    nick = " ".join(rest).strip()
    if t is None or not 1 <= len(nick) <= 30:
        return ctx.say("Формат: !сник [ID] [никнейм] (до 30 символов).")
    if t != ctx.uid and prio(ctx.peer, t) >= ctx.level:
        return ctx.say("Вы не можете применить наказание к пользователю, роль которого выше или равна вашей.")
    set_nick_in([ctx.peer], t, nick)
    ctx.say("✅ Никнейм %s: %s" % (mention(t), nick))


@cmd("рник delnick", 20, "[ID] — удалить никнейм")
def c_delnick(ctx):
    t, _ = ctx.target()
    if t is None:
        return ctx.say("Укажите пользователя.")
    set_nick_in([ctx.peer], t, "")
    ctx.say("✅ Никнейм %s удалён." % mention(t))


@pager("nlist")
def p_nlist(peer, viewer, arg, page):
    rows = q("SELECT uid,nick FROM nicks WHERE peer=? ORDER BY nick COLLATE NOCASE", (peer,))
    if not rows:
        return "Никнеймов пока нет.", 1, None
    items, pages, page = paginate(rows, page, 15)
    base = (page - 1) * 15
    return "📛 Никнеймы (стр. %d/%d):\n%s" % (page, pages, "\n".join("%d. %s — %s" % (base + i, r["nick"], mention(r["uid"])) for i, r in enumerate(items, 1))), pages, None


@cmd("нлист nlist", 20, "— постраничный список всех никнеймов")
def c_nlist(ctx):
    load_names([r["uid"] for r in q("SELECT uid FROM nicks WHERE peer=?", (ctx.peer,))][:200])
    send_paged(ctx, "nlist")


@cmd("безников nonicks", 20, "— список участников без никнейма")
def c_nonicks(ctx):
    have = {r["uid"] for r in q("SELECT uid FROM nicks WHERE peer=?", (ctx.peer,))}
    no = [m for m in members(ctx.peer, True) if m["id"] not in have]
    ctx.say("Без никнейма (%d):\n%s" % (len(no), "\n".join("• " + mention(m["id"]) for m in no[:80])) if no else "У всех есть никнеймы.")


def mention_all(peer, text):
    ms = members(peer, True)
    off = {r["uid"] for r in q("SELECT uid FROM users WHERE noping=1")}
    ids = [m["id"] for m in ms if m["id"] not in off]
    head = text or "Общий сбор!"
    for i in range(0, max(len(ids), 1), 40):
        chunk = ids[i:i + 40]
        send(peer, (head if i == 0 else "…") + "\n" + " ".join("[id%d|.]" % u for u in chunk), ping=True)
    return len(ids)


@cmd("вызов call", 20, "(текст) — упомянуть всех участников беседы")
def c_call(ctx):
    mention_all(ctx.peer, ("📣 " + ctx.rest) if ctx.rest else "")


@cmd("чатинфо chatinfo", 20, "— статистика по беседе (участники, сообщения и т.д.)")
def c_chatinfo(ctx):
    r = q("SELECT COUNT(*) c, COALESCE(SUM(msgs),0) m, COALESCE(SUM(chars),0) ch, COALESCE(SUM(stickers),0) s FROM stats WHERE peer=?", (ctx.peer,), one=True)
    c = chat(ctx.peer)
    try:
        total = len(members(ctx.peer))
    except Exception:
        total = r["c"]
    ctx.say("ℹ️ Беседа %d\nУчастников: %d (писали: %d)\nСообщений: %d · символов: %d · стикеров: %d\nВладелец: %s\nАктивных предупреждений: %d · мутов: %d · банов: %d\nИгры: %s · автомодерация: %s" % (
        ctx.peer - C.CHAT_BASE, total, r["c"], r["m"], r["ch"], r["s"], mention(c["owner"]) if c["owner"] else "не определён",
        q("SELECT COUNT(*) c FROM warns WHERE peer=? AND active=1", (ctx.peer,), one=True)["c"],
        q("SELECT COUNT(*) c FROM mutes WHERE peer=?", (ctx.peer,), one=True)["c"], q("SELECT COUNT(*) c FROM bans WHERE peer=?", (ctx.peer,), one=True)["c"],
        "вкл" if c["games"] else "выкл", "вкл" if c["automod"] else "выкл"))


@cmd("reg", 20, "[ID] — дата регистрации пользователя в беседе")
def c_reg(ctx):
    t, _ = ctx.target()
    t = t or ctx.uid
    r = q("SELECT first FROM stats WHERE peer=? AND uid=?", (ctx.peer, t), one=True)
    ctx.say("%s в беседе с %s." % (mention(t), fmt_ts(r["first"])) if r else "Пользователь ещё не писал в беседе.")


# ═══════════ модератор (40) ═══════════
def assign_role(ctx, t, newp, peers):
    """Выдаёт/снимает роль. Возвращает текст ошибки или None."""
    if t is None or t < 0:
        return "Укажите пользователя."
    if t == ctx.uid:
        return "Свою роль менять нельзя."
    if prio(ctx.peer, t) >= ctx.level:
        return "Вы не можете изменить роль пользователя, роль которого выше или равна вашей."
    if newp >= ctx.level:
        return "Вы можете выдавать только роли ниже своей."
    for p in peers:
        set_prio(p, t, newp)
    record(ctx.peer, t, "роль", ctx.uid, str(newp))
    return None


@cmd("role роль", 40, "[ID] [название/приоритет роли] — выдать роль")
def c_role(ctx):
    t, rest = ctx.target()
    r = find_role(ctx.peer, " ".join(rest)) if rest else None
    if t is None or not r or r[0] in (0, 100):
        return ctx.say("Формат: !role [ID] [название/приоритет]. Список ролей: !роли")
    err = assign_role(ctx, t, r[0], [ctx.peer])
    ctx.say(err or "Пользователю выдана роль «%s»." % r[1])


@cmd("removerole снятьроль", 40, "[ID] — снять все роли с пользователя")
def c_removerole(ctx):
    t, _ = ctx.target()
    err = assign_role(ctx, t, 0, [ctx.peer])
    ctx.say(err or "С пользователя сняты все роли.")


@cmd("помощник helper", 40, "[ID] — быстро назначить роль «Помощник»")
def c_helper(ctx):
    t, _ = ctx.target()
    err = assign_role(ctx, t, 20, [ctx.peer])
    ctx.say(err or "Пользователю выдана роль «%s»." % role_name(ctx.peer, 20))


@cmd("модер moder", 40, "[ID] — быстро назначить роль «Модератор»")
def c_moder(ctx):
    t, _ = ctx.target()
    err = assign_role(ctx, t, 40, [ctx.peer])
    ctx.say(err or "Пользователю выдана роль «%s»." % role_name(ctx.peer, 40))


@cmd("тишина quiet", 40, "[30 минут / 2 часа / 30 дней] — режим тишины (писать могут только пользователи с ролью). Повтор или «выкл» отключает")
def c_quiet(ctx):
    c = chat(ctx.peer)
    low = [a.lower() for a in ctx.args]
    if (not ctx.args and C.quiet_on(c)) or (low and low[0] in ("выкл", "off", "0")):
        ex("UPDATE chats SET quiet_until=0 WHERE peer=?", (ctx.peer,))
        record(ctx.peer, ctx.uid, "тишина выкл", ctx.uid)
        return ctx.say("🔊 Режим тишины выключен.")
    sec = C.parse_dur(ctx.args) if ctx.args else None
    if ctx.args and not sec:
        return ctx.say("Формат: !тишина [30 минут / 2 часа / 30 дней] или без срока (бессрочно).")
    ex("UPDATE chats SET quiet_until=? WHERE peer=?", (int(time.time()) + sec if sec else -1, ctx.peer))
    record(ctx.peer, ctx.uid, "тишина", ctx.uid, fmt_dur(sec) if sec else "бессрочно")
    ctx.say("🤫 Режим тишины включён %s. Писать смогут только участники с назначенной ролью — сообщения остальных будут удаляться." % (("на " + fmt_dur(sec)) if sec else "бессрочно"))


@cmd("понику bynick", 40, "[часть ника] — найти пользователя по никнейму")
def c_bynick(ctx):
    if not ctx.rest:
        return ctx.say("Формат: !понику [часть ника]")
    rows = q("SELECT uid,nick FROM nicks WHERE peer=? AND nick LIKE ? LIMIT 15", (ctx.peer, "%" + ctx.rest + "%"))
    load_names([r["uid"] for r in rows])
    ctx.say("\n".join("%s — %s" % (r["nick"], mention(r["uid"])) for r in rows) if rows else "Никого не нашёл.")


@cmd("gzov", 40, "(текст) — упомянуть всех во всех беседах объединения")
def c_gzov(ctx):
    n = 0
    for p in unity_peers(ctx.peer):
        try:
            n += mention_all(p, "📣 " + (ctx.rest or "Общий сбор!"))
        except Exception:
            pass
    ctx.say("Вызвано участников: %d" % n)


@cmd("gkick", 40, "[ID] — исключить пользователя из всех бесед объединения")
def c_gkick(ctx):
    t, rest, err = parse_target_args(ctx)
    if err:
        return ctx.say(err)
    n = 0
    for p in unity_peers(ctx.peer):
        try:
            n += 1 if kick_user(p, t) else 0
        except Exception:
            pass
    record(ctx.peer, t, "gkick", ctx.uid, " ".join(rest))
    ctx.say("👢 %s исключён из бесед объединения: %d." % (mention(t), n))


@cmd("gsnick", 40, "[ID] [ник] — установить никнейм во всех беседах объединения")
def c_gsnick(ctx):
    t, rest = ctx.target()
    nick = " ".join(rest).strip()
    if t is None or not 1 <= len(nick) <= 30:
        return ctx.say("Формат: !gsnick [ID] [ник]")
    set_nick_in(unity_peers(ctx.peer), t, nick)
    ctx.say("✅ Никнейм %s установлен во всех беседах объединения." % mention(t))


# ═══════════ администратор (60) ═══════════
@cmd("gban", 60, "[ID] (дни) (причина) — заблокировать во всех беседах объединения")
def c_gban(ctx):
    t, rest, err = parse_target_args(ctx)
    if err:
        return ctx.say(err)
    days, reason = 0, rest
    if rest and rest[0].isdigit():
        days, reason = min(int(rest[0]), 3650), rest[1:]
    reason = " ".join(reason)
    now = int(time.time())
    for p in unity_peers(ctx.peer):
        ex("INSERT OR REPLACE INTO bans(peer,uid,until,by,ts,reason) VALUES(?,?,?,?,?,?)", (p, t, now + days * 86400 if days else 0, ctx.uid, now, reason))
        try:
            kick_user(p, t)
        except Exception:
            pass
    record(ctx.peer, t, "gban", ctx.uid, reason)
    ctx.say("🚫 %s заблокирован во всех беседах объединения %s." % (mention(t), ("на %d дн" % days) if days else "навсегда"))


@cmd("gunban", 60, "[ID] — снять блокировку во всех беседах объединения")
def c_gunban(ctx):
    t, _ = ctx.target()
    if t is None:
        return ctx.say("Укажите пользователя.")
    for p in unity_peers(ctx.peer):
        ex("DELETE FROM bans WHERE peer=? AND uid=?", (p, t))
    record(ctx.peer, t, "gunban", ctx.uid)
    ctx.say("✅ %s разблокирован во всех беседах объединения." % mention(t))


@cmd("grole", 60, "[ID] [роль] — выдать роль во всех беседах объединения")
def c_grole(ctx):
    t, rest = ctx.target()
    r = find_role(ctx.peer, " ".join(rest)) if rest else None
    if t is None or not r or r[0] in (0, 100):
        return ctx.say("Формат: !grole [ID] [название/приоритет]")
    err = assign_role(ctx, t, r[0], unity_peers(ctx.peer))
    ctx.say(err or "Пользователю выдана роль «%s» во всех беседах объединения." % r[1])


@cmd("гмодер gmoder", 60, "[ID] — назначить роль «Модератор» во всех беседах объединения")
def c_gmoder(ctx):
    t, _ = ctx.target()
    err = assign_role(ctx, t, 40, unity_peers(ctx.peer))
    ctx.say(err or "Роль «%s» выдана во всех беседах объединения." % role_name(ctx.peer, 40))


@cmd("гпомощник ghelper", 60, "[ID] — назначить роль «Помощник» во всех беседах объединения")
def c_ghelper(ctx):
    t, _ = ctx.target()
    err = assign_role(ctx, t, 20, unity_peers(ctx.peer))
    ctx.say(err or "Роль «%s» выдана во всех беседах объединения." % role_name(ctx.peer, 20))


@cmd("удалить del", 60, "(пересланное сообщение) — удалить сообщение")
def c_del(ctx):
    m = ctx.msg
    target = (m.get("reply_message") or (m.get("fwd_messages") or [None])[0])
    if not target or not target.get("conversation_message_id"):
        return ctx.say("Перешлите сообщение, которое нужно удалить, вместе с командой.")
    if delete_msgs(ctx.peer, [target["conversation_message_id"], ctx.cmid]):
        send(ctx.peer, "Сообщение удалено.")
    else:
        ctx.say(NO_RIGHTS)


@cmd("gm", 60, "[ID] — выдать иммунитет от наказаний (защита работает, пока у наказывающего роль не ниже вашей)")
def c_gm(ctx):
    t, _ = ctx.target()
    if t is None or t < 0:
        return ctx.say("Укажите пользователя.")
    ex("INSERT OR REPLACE INTO immune(peer,uid,need,by,ts) VALUES(?,?,?,?,?)", (ctx.peer, t, ctx.level, ctx.uid, int(time.time())))
    ctx.say("%s получил иммунитет. Выдал: %s Роль, необходимая для взаимодействия (блокировка/мут/исключение/предупреждение): %s и выше." % (
        mention(t), mention(ctx.uid), role_name(ctx.peer, ctx.level)))


@cmd("removegm", 60, "[ID] — снять иммунитет (если позволяет роль)")
def c_removegm(ctx):
    t, _ = ctx.target()
    r = q("SELECT need FROM immune WHERE peer=? AND uid=?", (ctx.peer, t), one=True) if t else None
    if not r:
        return ctx.say("У пользователя нет иммунитета.")
    if r["need"] > ctx.level:
        return ctx.say("Иммунитет выдан ролью выше вашей: снять его нельзя.")
    ex("DELETE FROM immune WHERE peer=? AND uid=?", (ctx.peer, t))
    ctx.say("Иммунитет с %s снят." % mention(t))


@cmd("gms", 60, "— список всех, у кого есть иммунитет")
def c_gms(ctx):
    rows = q("SELECT * FROM immune WHERE peer=?", (ctx.peer,))
    if not rows:
        return ctx.say("Иммунитет ни у кого не выдан.")
    load_names([r["uid"] for r in rows] + [r["by"] for r in rows])
    ctx.say("Список пользователей, имеющих иммунитет:\n" + "\n".join("%d. %s (%d приоритет), выдал: %s." % (i, nm(r["uid"]), r["need"], nm(r["by"])) for i, r in enumerate(rows, 1)))


# ═══════════ старший администратор (80) ═══════════
@cmd("pin", 80, "(пересланное сообщение) — закрепить сообщение")
def c_pin(ctx):
    m = ctx.msg
    t = m.get("reply_message") or (m.get("fwd_messages") or [None])[0]
    if not t or not t.get("conversation_message_id"):
        return ctx.say("Перешлите сообщение, которое нужно закрепить.")
    C.api("messages.pin", peer_id=ctx.peer, conversation_message_id=t["conversation_message_id"])
    ctx.say("📌 Сообщение закреплено.")


@cmd("unpin", 80, "— открепить сообщение")
def c_unpin(ctx):
    C.api("messages.unpin", peer_id=ctx.peer)
    ctx.say("Сообщение откреплено.")


@cmd("admin админ", 80, "[ID] — назначить администратором")
def c_admin(ctx):
    t, _ = ctx.target()
    err = assign_role(ctx, t, 60, [ctx.peer])
    ctx.say(err or "Пользователю выдана роль «%s»." % role_name(ctx.peer, 60))


@cmd("gadmin", 80, "[ID] — назначить администратором во всех беседах объединения")
def c_gadmin(ctx):
    t, _ = ctx.target()
    err = assign_role(ctx, t, 60, unity_peers(ctx.peer))
    ctx.say(err or "Роль «%s» выдана во всех беседах объединения." % role_name(ctx.peer, 60))


def do_newrole(ctx, peers):
    if len(ctx.args) < 2 or not ctx.args[0].isdigit():
        return ctx.say("Формат: !newrole [приоритет 1-99] [название]")
    p, name = int(ctx.args[0]), " ".join(ctx.args[1:]).strip()
    if not 1 <= p <= 99 or p >= ctx.level and ctx.level < 100 or not 2 <= len(name) <= 30:
        return ctx.say("Приоритет должен быть от 1 до 99 и ниже вашего, название — 2-30 символов.")
    for pe in peers:
        ensure_chat(pe)
        ex("INSERT OR REPLACE INTO roledef(peer,prio,name) VALUES(?,?,?)", (pe, p, name))
    ctx.say("✅ Роль «%s» (%d) создана/переименована." % (name, p))


@cmd("newrole", 80, "[приоритет] [название] — создать новую роль или переименовать существующую по приоритету")
def c_newrole(ctx):
    do_newrole(ctx, [ctx.peer])


@cmd("gnewrole", 80, "[приоритет] [название] — то же самое, но во всех беседах объединения")
def c_gnewrole(ctx):
    do_newrole(ctx, unity_peers(ctx.peer))


@cmd("delrole", 80, "[приоритет] — удалить роль с указанным приоритетом")
def c_delrole(ctx):
    if not ctx.args or not ctx.args[0].isdigit():
        return ctx.say("Формат: !delrole [приоритет]")
    p = int(ctx.args[0])
    if p in (0, 100) or p >= ctx.level:
        return ctx.say("Эту роль удалить нельзя.")
    if not ex("DELETE FROM roledef WHERE peer=? AND prio=?", (ctx.peer, p)).rowcount:
        return ctx.say("Роли с таким приоритетом нет.")
    n = ex("DELETE FROM roles WHERE peer=? AND prio=?", (ctx.peer, p)).rowcount
    ctx.say("🗑 Роль удалена. Участников лишились роли: %d." % n)


@cmd("welcome приветствие", 80, "[текст] — установить приветственное сообщение для новых участников ({name} — имя; пусто = выключить)")
def c_welcome(ctx):
    ex("UPDATE chats SET welcome=? WHERE peer=?", (ctx.rest[:1000], ctx.peer))
    ctx.say("✅ Приветствие сохранено." if ctx.rest else "Приветствие выключено.")


@cmd("setrules", 80, "[текст] — установить правила беседы")
def c_setrules(ctx):
    if not ctx.rest:
        return ctx.say("Формат: !setrules [текст правил]")
    ex("UPDATE chats SET rules=? WHERE peer=?", (ctx.rest[:3000], ctx.peer))
    ctx.say("✅ Правила сохранены.")


@cmd("delrules", 80, "— удалить правила")
def c_delrules(ctx):
    ex("UPDATE chats SET rules='' WHERE peer=?", (ctx.peer,))
    ctx.say("Правила удалены.")


@cmd("неактив inactive", 80, "[дни] (кик) — показать/исключить неактивных. Пример: !неактив 3")
def c_inactive(ctx):
    if not ctx.args or not ctx.args[0].isdigit() or not 1 <= int(ctx.args[0]) <= 3650:
        return ctx.say("Необходимо указать, за какой период нужно показать/исключить неактивных пользователей.")
    days = int(ctx.args[0])
    limit = time.time() - days * 86400
    seen = {r["uid"]: r["last"] for r in q("SELECT uid,last FROM stats WHERE peer=?", (ctx.peer,))}
    bad = [m["id"] for m in members(ctx.peer, True) if seen.get(m["id"], 0) < limit and prio(ctx.peer, m["id"]) < ctx.level and m["id"] != ctx.uid]
    if len(ctx.args) > 1 and ctx.args[1].lower() in ("кик", "kick"):
        n = sum(1 for u in bad if kick_user(ctx.peer, u))
        record(ctx.peer, ctx.uid, "чистка неактивных", ctx.uid, "%d дн, исключено %d" % (days, n))
        return ctx.say("👢 Исключено неактивных (более %d дн.): %d." % (days, n))
    load_names(bad[:60])
    ctx.say("Неактивные более %d дн. (%d):\n%s\n\nИсключить: !неактив %d кик" % (days, len(bad), "\n".join("• " + mention(u) for u in bad[:60]), days) if bad else "Неактивных нет.")
