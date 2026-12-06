# -*- coding: utf-8 -*-
"""Игровые команды: баланс, бонус, казино, переводы, топы, страны, браки, пиво и др."""
import json
import random
import time

import core as C
from core import (cmd, pager, callback, send_paged, paginate, q, ex, mention, nm, load_names, money, parse_money, buttons_kb, answer_event, api,
                  fmt_ts, prio, send)


def urow(uid):
    ex("INSERT OR IGNORE INTO users(uid) VALUES(?)", (uid,))
    return q("SELECT * FROM users WHERE uid=?", (uid,), one=True)


def add_balance(uid, n):
    urow(uid)
    ex("UPDATE users SET balance=balance+? WHERE uid=?", (n, uid))


def spouse(uid):
    r = q("SELECT * FROM marriages WHERE a=? OR b=?", (uid, uid), one=True)
    if not r:
        return None
    return r["b"] if r["a"] == uid else r["a"]


# ═══════════ профиль, бонус, переводы ═══════════
@cmd("профиль проф profile", 0, "[ID/ссылка] — игровой профиль: баланс, страна, семейный статус, дата регистрации", games=True, noprefix=True)
def c_profile(ctx):
    t, _ = ctx.target()
    t = t or ctx.uid
    u = urow(t)
    country = q("SELECT name FROM countries WHERE id=?", (u["country"],), one=True) if u["country"] else None
    sp = spouse(t)
    st = q("SELECT first,msgs FROM stats WHERE peer=? AND uid=?", (ctx.peer, t), one=True)
    ctx.say("👤 Профиль: %s\n💰 Баланс: %s\n🌍 Страна: %s\n💍 Семейный статус: %s\n🍺 Выпито пива: %.1f л.\n📅 Регистрация в беседе: %s\n💬 Сообщений: %d\n🎖 Роль: %s" % (
        mention(t), money(u["balance"]), country["name"] if country else "нет гражданства", ("в браке с " + mention(sp)) if sp else "не в браке",
        u["beer_ml"] / 1000.0, fmt_ts(st["first"]) if st else "—", st["msgs"] if st else 0, C.role_name(ctx.peer, prio(ctx.peer, t))))


@cmd("бонус bonus", 0, "— ежедневный бонус 1 000 ₽ (раз в 24 часа)", games=True, noprefix=True)
def c_bonus(ctx):
    u = urow(ctx.uid)
    left = u["bonus_ts"] + 86400 - time.time()
    if left > 0:
        return ctx.say("🎁 Бонус уже получен. Следующий через %s." % C.fmt_dur(left))
    ex("UPDATE users SET balance=balance+1000, bonus_ts=? WHERE uid=?", (int(time.time()), ctx.uid))
    ctx.say("Вы получили ежедневный бонус: %s!" % money(1000))


@cmd("перевод transfer", 0, "[ID] [сумма] — перевести монеты другому пользователю (5000, 5к, 1кк)", games=True)
def c_transfer(ctx):
    t, rest = ctx.target()
    u = urow(ctx.uid)
    amount = parse_money(rest[0], u["balance"]) if rest else None
    if t is None or t < 0 or t == ctx.uid or not amount:
        return ctx.say("Формат: !перевод [ID] [сумма]. Себе и сообществам переводить нельзя.")
    if amount > u["balance"]:
        return ctx.say("Недостаточно средств. Ваш баланс: %s." % money(u["balance"]))
    ex("UPDATE users SET balance=balance-? WHERE uid=?", (amount, ctx.uid))
    add_balance(t, amount)
    ctx.say("Перевод выполнен: %s рублей отправлено пользователю %s." % ("{:,}".format(amount).replace(",", " "), mention(t)))


MULT = [(0.1, 18), (0.3, 20), (0.5, 20), (1.0, 14), (1.5, 14), (2.0, 10), (2.5, 4)]


@cmd("казино casino", 0, "[ставка] — казино: множитель от 0.1× до 2.5× (примеры: !казино 5к, !казино 1кк)", games=True)
def c_casino(ctx):
    u = urow(ctx.uid)
    bet = parse_money(ctx.args[0], u["balance"]) if ctx.args else None
    if not bet:
        return ctx.say("Формат: !казино [ставка] (например 500, 5к, 1кк, все)")
    if bet > u["balance"]:
        return ctx.say("Недостаточно средств. Ваш баланс: %s." % money(u["balance"]))
    mult = random.choices([m for m, _ in MULT], [w for _, w in MULT])[0]
    win = int(bet * mult)
    ex("UPDATE users SET balance=balance-?+? WHERE uid=?", (bet, win, ctx.uid))
    diff = win - bet
    ctx.say("🎰 %s: множитель ×%s\n%s\nБаланс: %s" % (mention(ctx.uid), mult, ("✅ Выигрыш: +" + money(diff)) if diff > 0 else (("➖ Возврат без прибыли") if diff == 0 else ("❌ Потеряно: " + money(-diff))),
                                                    money(urow(ctx.uid)["balance"])))


@cmd("givemoney", 80, "[ID] [сумма] — выдать монеты пользователю (не более 5 миллионов в сутки)", games=True)
def c_givemoney(ctx):
    t, rest = ctx.target()
    amount = parse_money(rest[0]) if rest else None
    if t is None or t < 0 or not amount:
        return ctx.say("Формат: !givemoney [ID] [сумма]")
    u = urow(ctx.uid)
    day = int(time.time() // 86400)
    given = u["given"] if u["given_day"] == day else 0
    if ctx.level < C.CREATOR_PRIO and given + amount > 5000000:
        return ctx.say("Лимит выдачи: 5 000 000 ₽ в сутки. Вы уже выдали %s." % money(given))
    ex("UPDATE users SET given=?, given_day=? WHERE uid=?", (given + amount, day, ctx.uid))
    add_balance(t, amount)
    C.record(ctx.peer, t, "выдача монет", ctx.uid, str(amount))
    ctx.say("✅ %s получил %s." % (mention(t), money(amount)))


# ═══════════ топы ═══════════
TOPS = {"bal": "балансу", "msgs": "сообщениям", "chars": "символам", "stick": "стикерам", "beer": "выпитому пиву"}


def top_rows(peer, key):
    if key == "bal":
        return q("SELECT u.uid uid, u.balance v FROM users u JOIN stats s ON s.uid=u.uid AND s.peer=? WHERE u.balance>0 ORDER BY v DESC LIMIT 100", (peer,))
    if key == "beer":
        return q("SELECT u.uid uid, u.beer_ml v FROM users u JOIN stats s ON s.uid=u.uid AND s.peer=? WHERE u.beer_ml>0 ORDER BY v DESC LIMIT 100", (peer,))
    col = {"msgs": "msgs", "chars": "chars", "stick": "stickers"}[key]
    return q("SELECT uid, %s v FROM stats WHERE peer=? AND %s>0 ORDER BY v DESC LIMIT 100" % (col, col), (peer,))


def fmt_val(key, v):
    return money(v) if key == "bal" else ("%.1f л." % (v / 1000.0) if key == "beer" else "{:,}".format(v).replace(",", " "))


@pager("top")
def p_top(peer, viewer, arg, page):
    key = arg if arg in TOPS else "bal"
    rows = top_rows(peer, key)
    items, pages, page = paginate(rows, page, 10)
    load_names([r["uid"] for r in items])
    base = (page - 1) * 10
    body = "\n".join("%d. %s — %s" % (base + i, nm(r["uid"]), fmt_val(key, r["v"])) for i, r in enumerate(items, 1)) or "Пока никого нет."
    extra = [[("Баланс", "bal"), ("Сообщения", "msgs"), ("Символы", "chars")], [("Стикеры", "stick"), ("Пиво", "beer")]]
    return "👑 Список лучших игроков по %s:\n%s" % (TOPS[key], body), pages, extra


@cmd("топ top", 0, "— топ игроков по балансу/сообщениям и т.д. (в беседе, где написана команда)", games=True, noprefix=True)
def c_top(ctx):
    send_paged(ctx, "top", "bal")


@pager("atop")
def p_atop(peer, viewer, arg, page):
    key = arg if arg in ("bal", "msgs") else "bal"
    if key == "bal":
        rows = q("SELECT uid, balance v FROM users WHERE balance>0 ORDER BY v DESC LIMIT 100")
    else:
        rows = q("SELECT uid, SUM(msgs) v FROM stats GROUP BY uid ORDER BY v DESC LIMIT 100")
    items, pages, page = paginate(rows, page, 10)
    load_names([r["uid"] for r in items])
    base = (page - 1) * 10
    return "🌐 Глобальный топ по %s:\n%s" % ("балансу" if key == "bal" else "сообщениям", "\n".join("%d. %s — %s" % (base + i, nm(r["uid"]), fmt_val(key, r["v"])) for i, r in enumerate(items, 1)) or "Пока никого нет."), pages, [[("Баланс", "bal"), ("Сообщения", "msgs")]]


@cmd("atop", 0, "— топ игроков по балансу/сообщениям и т.д. (во всех беседах, где есть бот)", games=True)
def c_atop(ctx):
    send_paged(ctx, "atop", "bal")


# ═══════════ страны ═══════════
@cmd("гражданство citizenship", 0, "[ID/название] — получить/сменить гражданство или основать новую страну", games=True)
def c_citizen(ctx):
    if not ctx.args:
        return ctx.say("Формат: !гражданство [название страны или ID гражданина]. Список: !страны")
    urow(ctx.uid)
    t, rest = ctx.target()
    if t and t > 0 and not rest:
        c = urow(t)["country"]
        if not c:
            return ctx.say("У этого пользователя нет гражданства.")
        ex("UPDATE users SET country=? WHERE uid=?", (c, ctx.uid))
        return ctx.say("🌍 Вы получили гражданство страны «%s»." % q("SELECT name FROM countries WHERE id=?", (c,), one=True)["name"])
    name = " ".join(ctx.args).strip()
    if not 2 <= len(name) <= 30:
        return ctx.say("Название страны: от 2 до 30 символов.")
    r = q("SELECT * FROM countries WHERE name=?", (name,), one=True)
    if r:
        ex("UPDATE users SET country=? WHERE uid=?", (r["id"], ctx.uid))
        return ctx.say("🌍 Вы получили гражданство страны «%s»." % r["name"])
    cur = ex("INSERT INTO countries(name,founder) VALUES(?,?)", (name, ctx.uid))
    ex("UPDATE users SET country=? WHERE uid=?", (cur.lastrowid, ctx.uid))
    ctx.say("🏳️ Вы основали новую страну «%s» и стали её первым гражданином!" % name)


@cmd("страна country", 0, "— посмотреть своё текущее гражданство", games=True)
def c_country(ctx):
    c = urow(ctx.uid)["country"]
    r = q("SELECT * FROM countries WHERE id=?", (c,), one=True) if c else None
    if not r:
        return ctx.say("У вас нет гражданства. Получите: !гражданство [название]")
    n = q("SELECT COUNT(*) c FROM users WHERE country=?", (c,), one=True)["c"]
    ctx.say("🌍 Ваша страна: %s\nОснователь: %s\nГраждан: %d" % (r["name"], mention(r["founder"]), n))


@pager("countries")
def p_countries(peer, viewer, arg, page):
    rows = q("SELECT c.name name, COUNT(u.uid) n FROM countries c LEFT JOIN users u ON u.country=c.id GROUP BY c.id ORDER BY n DESC, c.name")
    if not rows:
        return "Стран пока нет. Основать: !гражданство [название]", 1, None
    items, pages, page = paginate(rows, page, 10)
    base = (page - 1) * 10
    return "🌍 Страны (стр. %d/%d):\n%s" % (page, pages, "\n".join("%d. %s — граждан: %d" % (base + i, r["name"], r["n"]) for i, r in enumerate(items, 1))), pages, None


@cmd("страны countries", 0, "[страница] — полный список стран с количеством граждан", games=True)
def c_countries(ctx):
    send_paged(ctx, "countries", "", int(ctx.args[0]) if ctx.args and ctx.args[0].isdigit() else 1)


# ═══════════ браки ═══════════
@cmd("брак marry", 0, "[ID/ссылка] — сделать предложение о браке", games=True)
def c_marry(ctx):
    t, _ = ctx.target()
    if t is None or t < 0 or t == ctx.uid:
        return ctx.say("Укажите, с кем хотите вступить в брак: !брак [ID]")
    if spouse(ctx.uid):
        return ctx.say("Вы уже в браке. Сначала !развод.")
    if spouse(t):
        return ctx.say("Этот пользователь уже в браке.")
    kb = buttons_kb([[("Принять", {"k": "marry", "a": "y", "f": ctx.uid, "t": t}, "positive"), ("Отклонить", {"k": "marry", "a": "n", "f": ctx.uid, "t": t}, "negative")]])
    ctx.say("💍 %s, %s делает вам предложение руки и сердца!" % (mention(t), mention(ctx.uid)), kb, ping=True)


@callback("marry")
def cb_marry(obj, p):
    if obj["user_id"] != p["t"]:
        return answer_event(obj, "Это предложение адресовано не вам.")
    if p["a"] == "n":
        text = "💔 %s отклонил(а) предложение." % mention(p["t"])
    elif spouse(p["f"]) or spouse(p["t"]):
        text = "Кто-то из вас уже в браке."
    else:
        ex("INSERT INTO marriages(peer,a,b,ts) VALUES(?,?,?,?)", (obj["peer_id"], p["f"], p["t"], int(time.time())))
        text = "💒 Поздравляем! %s и %s теперь в браке!" % (mention(p["f"]), mention(p["t"]))
    api("messages.edit", peer_id=obj["peer_id"], conversation_message_id=obj["conversation_message_id"], message=text, keyboard=json.dumps({"inline": True, "buttons": []}))
    answer_event(obj)


@cmd("развод divorce", 0, "— расторгнуть текущий брак", games=True)
def c_divorce(ctx):
    sp = spouse(ctx.uid)
    if not sp:
        return ctx.say("Вы не в браке.")
    ex("DELETE FROM marriages WHERE a=? OR b=?", (ctx.uid, ctx.uid))
    ctx.say("💔 Брак с %s расторгнут." % mention(sp))


@pager("marriages")
def p_marriages(peer, viewer, arg, page):
    rows = q("SELECT * FROM marriages WHERE peer=? ORDER BY ts", (peer,))
    if not rows:
        return "В беседе пока нет браков.", 1, None
    items, pages, page = paginate(rows, page, 10)
    load_names([r["a"] for r in items] + [r["b"] for r in items])
    base = (page - 1) * 10
    return "💍 Браки беседы (стр. %d/%d):\n%s" % (page, pages, "\n".join("%d. %s + %s — с %s" % (base + i, nm(r["a"]), nm(r["b"]), fmt_ts(r["ts"])) for i, r in enumerate(items, 1))), pages, None


@cmd("браки marriages", 0, "[страница] — список всех активных браков в беседе", games=True)
def c_marriages(ctx):
    send_paged(ctx, "marriages", "", int(ctx.args[0]) if ctx.args and ctx.args[0].isdigit() else 1)


# ═══════════ развлечения ═══════════
@cmd("поцелуй kiss", 0, "[ID/ссылка] — поцеловать участника беседы", games=True)
def c_kiss(ctx):
    t, _ = ctx.target()
    ctx.say("💋 %s поцеловал(а) %s" % (mention(ctx.uid), mention(t)) if t and t != ctx.uid and t > 0 else "Укажите, кого целуем: !поцелуй [ID]")


@cmd("обнять hug", 0, "[ID/ссылка] — обнять участника беседы", games=True)
def c_hug(ctx):
    t, _ = ctx.target()
    ctx.say("🤗 %s обнял(а) %s" % (mention(ctx.uid), mention(t)) if t and t != ctx.uid and t > 0 else "Укажите, кого обнимаем: !обнять [ID]")


@cmd("попытка try", 0, "[действие] — попробовать выполнить действие с шансом 50/50", games=True)
def c_try(ctx):
    if not ctx.rest:
        return ctx.say("Формат: !попытка [действие]")
    ctx.say("🎲 %s пытается %s — %s" % (mention(ctx.uid), ctx.rest[:200], random.choice(["✅ получилось!", "❌ не получилось."])))


BEER = [(100, 25), (200, 25), (300, 18), (400, 12), (500, 10), (700, 6), (1000, 4)]


@cmd("пиво beer", 0, "— выпить пиво (раз в 30 минут)", games=True, noprefix=True)
def c_beer(ctx):
    u = urow(ctx.uid)
    left = u["beer_ts"] + 1800 - time.time()
    if left > 0:
        return ctx.say("🍺 %s, вы уже пили недавно. Следующая попытка: через %d мин." % (nm(ctx.uid), int(left // 60) + 1))
    ml = random.choices([m for m, _ in BEER], [w for _, w in BEER])[0]
    ex("UPDATE users SET beer_ml=beer_ml+?, beer_ts=? WHERE uid=?", (ml, int(time.time()), ctx.uid))
    total = urow(ctx.uid)["beer_ml"]
    ctx.say("🍻 %s выпил %.1f л. пива! Всего — %.1f л.\nСледующая попытка: через 30 мин." % (nm(ctx.uid), ml / 1000.0, total / 1000.0))
