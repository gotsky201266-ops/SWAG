# -*- coding: utf-8 -*-
"""Ядро бота: VK API, база, роли и приоритеты, реестр команд, кнопки-страницы."""
import difflib
import json
import logging
import random
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from collections import defaultdict, deque

import pm_config as config

CHAT_BASE = 2000000000
API_V = "5.199"
OWNER_ID = config.OWNER_ID          # создатель бота
GROUP_ID = 0                        # заполняется при запуске
log = logging.getLogger("vkbot")
PREFIXES = ("!", "/")

DEFAULT_ROLES = [(0, "Участник"), (20, "Помощник"), (40, "Модератор"), (60, "Администратор"), (80, "Cт. администратор"), (100, "Владелец")]
CREATOR_PRIO = 101


# ═══════════════ VK API ═══════════════
class VKError(Exception):
    def __init__(self, code, msg):
        Exception.__init__(self, "VK %s: %s" % (code, msg))
        self.code, self.msg = code, msg


_rate = threading.Lock()
_last = [0.0]


def api(method, **params):
    params["access_token"] = config.TOKEN
    params["v"] = API_V
    with _rate:
        w = 0.055 - (time.time() - _last[0])
        if w > 0:
            time.sleep(w)
        _last[0] = time.time()
    req = urllib.request.Request("https://api.vk.com/method/" + method, data=urllib.parse.urlencode(params).encode("utf-8"))
    with urllib.request.urlopen(req, timeout=35) as r:
        resp = json.loads(r.read().decode("utf-8"))
    if "error" in resp:
        raise VKError(resp["error"].get("error_code"), resp["error"].get("error_msg"))
    return resp["response"]


# ═══════════════ БАЗА ДАННЫХ ═══════════════
_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(peer INTEGER PRIMARY KEY, added INTEGER, owner INTEGER DEFAULT 0, games INTEGER DEFAULT 1,
    automod INTEGER DEFAULT 1, quiet_until INTEGER DEFAULT 0, uved INTEGER DEFAULT 1, welcome TEXT DEFAULT '', rules TEXT DEFAULT '',
    unity INTEGER DEFAULT 0, maxwarns INTEGER DEFAULT 3, warn_action TEXT DEFAULT 'kick');
CREATE TABLE IF NOT EXISTS roledef(peer INTEGER, prio INTEGER, name TEXT, PRIMARY KEY(peer,prio));
CREATE TABLE IF NOT EXISTS roles(peer INTEGER, uid INTEGER, prio INTEGER, PRIMARY KEY(peer,uid));
CREATE TABLE IF NOT EXISTS immune(peer INTEGER, uid INTEGER, need INTEGER, by INTEGER, ts INTEGER, PRIMARY KEY(peer,uid));
CREATE TABLE IF NOT EXISTS warns(id INTEGER PRIMARY KEY AUTOINCREMENT, peer INTEGER, uid INTEGER, by INTEGER, ts INTEGER, reason TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS mutes(peer INTEGER, uid INTEGER, until INTEGER, by INTEGER, ts INTEGER, reason TEXT, PRIMARY KEY(peer,uid));
CREATE TABLE IF NOT EXISTS bans(peer INTEGER, uid INTEGER, until INTEGER, by INTEGER, ts INTEGER, reason TEXT, PRIMARY KEY(peer,uid));
CREATE TABLE IF NOT EXISTS punish(id INTEGER PRIMARY KEY AUTOINCREMENT, peer INTEGER, uid INTEGER, kind TEXT, by INTEGER, ts INTEGER, details TEXT);
CREATE INDEX IF NOT EXISTS ix_punish ON punish(uid);
CREATE TABLE IF NOT EXISTS nicks(peer INTEGER, uid INTEGER, nick TEXT, PRIMARY KEY(peer,uid));
CREATE TABLE IF NOT EXISTS stats(peer INTEGER, uid INTEGER, msgs INTEGER DEFAULT 0, chars INTEGER DEFAULT 0, stickers INTEGER DEFAULT 0,
    first INTEGER, last INTEGER, PRIMARY KEY(peer,uid));
CREATE TABLE IF NOT EXISTS users(uid INTEGER PRIMARY KEY, balance INTEGER DEFAULT 0, bonus_ts INTEGER DEFAULT 0, beer_ml INTEGER DEFAULT 0,
    beer_ts INTEGER DEFAULT 0, country INTEGER DEFAULT 0, noping INTEGER DEFAULT 0, given INTEGER DEFAULT 0, given_day INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS marriages(id INTEGER PRIMARY KEY AUTOINCREMENT, peer INTEGER, a INTEGER, b INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS countries(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE COLLATE NOCASE, founder INTEGER);
CREATE TABLE IF NOT EXISTS ws(uid INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS unities(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, owner INTEGER);
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, peer INTEGER, text TEXT, status TEXT DEFAULT 'new', taker INTEGER DEFAULT 0, ts INTEGER);
CREATE TABLE IF NOT EXISTS report_msgs(id INTEGER PRIMARY KEY AUTOINCREMENT, rid INTEGER, uid INTEGER, text TEXT, ts INTEGER);
CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY AUTOINCREMENT, peer INTEGER, kind TEXT, val TEXT, text TEXT, next_ts INTEGER, by INTEGER);
CREATE TABLE IF NOT EXISTS cmdprio(peer INTEGER, cmd TEXT, prio INTEGER, PRIMARY KEY(peer,cmd));
"""


def init_db(path):
    global _conn
    _conn = sqlite3.connect(path, check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    with _lock:
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA)
        _conn.commit()


def q(sql, a=(), one=False):
    with _lock:
        cur = _conn.execute(sql, a)
        return cur.fetchone() if one else cur.fetchall()


def ex(sql, a=()):
    with _lock:
        cur = _conn.execute(sql, a)
        _conn.commit()
        return cur


def kv_get(k, default=""):
    r = q("SELECT v FROM kv WHERE k=?", (k,), one=True)
    return r["v"] if r else default


def kv_set(k, v):
    ex("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", (k, str(v)))


# ═══════════════ ФОРМАТЫ ═══════════════
def fmt_ts(ts):
    return time.strftime("%d.%m.%Y %H:%M", time.gmtime(ts + 10800)) + " МСК"


def fmt_dur(sec):
    sec = int(sec)
    parts = []
    for name, size in (("дн", 86400), ("ч", 3600), ("мин", 60)):
        if sec >= size:
            parts.append("%d %s" % (sec // size, name))
            sec %= size
    return " ".join(parts) or "меньше минуты"


def money(n):
    return "{:,}".format(int(n)).replace(",", " ") + " ₽"


def parse_money(tok, balance=None):
    """'5000', '5к', '5.5к', '1кк', 'все' -> int или None."""
    t = tok.lower().replace(" ", "").replace(",", ".")
    if t in ("все", "всё", "all") and balance is not None:
        return balance
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(к+|k+)?", t)
    if not m:
        return None
    mult = 1000 ** len(m.group(2)) if m.group(2) else 1
    v = int(float(m.group(1)) * mult)
    return v if 0 < v <= 10 ** 15 else None


_UNITS = [("нед", 604800), ("w", 604800), ("дн", 86400), ("дей", 86400), ("д", 86400), ("d", 86400), ("час", 3600), ("ч", 3600), ("h", 3600),
          ("мин", 60), ("м", 60), ("m", 60)]


def parse_dur(tokens, default_unit=60):
    """['30','минут'] / ['2ч'] / ['45'] -> секунды или None. Число без единицы = default_unit секунд."""
    s = " ".join(tokens).lower().strip()
    m = re.fullmatch(r"(\d+)\s*([a-zа-я]*)", s)
    if not m:
        return None
    n, u = int(m.group(1)), m.group(2)
    mult = default_unit
    if u:
        for pre, size in _UNITS:
            if u.startswith(pre):
                mult = size
                break
        else:
            return None
    return min(n * mult, 3650 * 86400) if n > 0 else None


# ═══════════════ ИМЕНА ═══════════════
_names = {}
_nlock = threading.Lock()


def load_names(ids):
    need = [i for i in set(ids) if i and i > 0 and i not in _names]
    for i in range(0, len(need), 200):
        try:
            for u in api("users.get", user_ids=",".join(map(str, need[i:i + 200]))):
                with _nlock:
                    _names[u["id"]] = (u.get("first_name", "") + " " + u.get("last_name", "")).strip() or str(u["id"])
        except Exception as e:
            log.warning("users.get: %s", e)


def nm(uid):
    load_names([uid])
    return _names.get(uid, "id%d" % uid)


def mention(uid):
    return "[id%d|%s]" % (uid, nm(uid))


_mem = {}


def members(peer, fresh=False):
    c = _mem.get(peer)
    if c and not fresh and time.time() - c[0] < 60:
        return c[1]
    r = api("messages.getConversationMembers", peer_id=peer, fields="online")
    prof = {p["id"]: p for p in r.get("profiles", [])}
    out = []
    for it in r.get("items", []):
        i = it["member_id"]
        if i > 0:
            p = prof.get(i, {})
            n = (p.get("first_name", "") + " " + p.get("last_name", "")).strip()
            if n:
                _names[i] = n
            out.append({"id": i, "name": n or "id%d" % i, "online": bool(p.get("online")), "admin": bool(it.get("is_admin"))})
    _mem[peer] = (time.time(), out)
    return out


# ═══════════════ ОТПРАВКА ═══════════════
def send(peer, text, kb=None, ping=False):
    p = {"peer_id": peer, "message": text[:4000], "random_id": 0, "disable_mentions": 0 if ping else 1}
    if kb:
        p["keyboard"] = kb
    try:
        return api("messages.send", **p)
    except Exception as e:
        log.warning("send: %s", e)


def delete_msgs(peer, cmids):
    cmids = [c for c in cmids if c]
    if not cmids:
        return False
    try:
        api("messages.delete", peer_id=peer, cmids=",".join(map(str, cmids)), delete_for_all=1)
        return True
    except Exception as e:
        log.info("delete: %s", e)
        return False


def kick_user(peer, uid):
    try:
        api("messages.removeChatUser", chat_id=peer - CHAT_BASE, member_id=uid)
        return True
    except VKError as e:
        if e.code in (925, 15, 935):
            return False
        raise


NO_RIGHTS = "⚠️ Не хватает прав: выдайте сообществу администратора в беседе, тогда я смогу удалять сообщения и исключать участников."


# ═══════════════ БЕСЕДЫ, РОЛИ, ПРИОРИТЕТЫ ═══════════════
_known = set()


def ensure_chat(peer):
    if peer in _known:
        return
    if not q("SELECT 1 FROM chats WHERE peer=?", (peer,), one=True):
        ex("INSERT INTO chats(peer,added) VALUES(?,?)", (peer, int(time.time())))
        for p, n in DEFAULT_ROLES:
            ex("INSERT OR IGNORE INTO roledef(peer,prio,name) VALUES(?,?,?)", (peer, p, n))
        try:
            r = api("messages.getConversationsById", peer_ids=peer)
            owner = r["items"][0]["chat_settings"].get("owner_id", 0)
            if owner > 0:
                ex("UPDATE chats SET owner=? WHERE peer=?", (owner, peer))
        except Exception as e:
            log.info("getConversationsById: %s", e)
    _known.add(peer)


def chat(peer):
    ensure_chat(peer)
    return q("SELECT * FROM chats WHERE peer=?", (peer,), one=True)


def is_ws(uid):
    return uid == OWNER_ID or q("SELECT 1 FROM ws WHERE uid=?", (uid,), one=True) is not None


def prio(peer, uid):
    if uid == OWNER_ID:
        return CREATOR_PRIO
    if q("SELECT 1 FROM ws WHERE uid=?", (uid,), one=True):
        return 100
    c = q("SELECT owner FROM chats WHERE peer=?", (peer,), one=True)
    if c and c["owner"] == uid:
        return 100
    r = q("SELECT prio FROM roles WHERE peer=? AND uid=?", (peer, uid), one=True)
    return r["prio"] if r else 0


def role_name(peer, p):
    if p >= CREATOR_PRIO:
        return "Создатель"
    r = q("SELECT name FROM roledef WHERE peer=? AND prio<=? ORDER BY prio DESC LIMIT 1", (peer, p), one=True)
    return r["name"] if r else "Участник"


def role_defs(peer):
    ensure_chat(peer)
    return q("SELECT prio,name FROM roledef WHERE peer=? ORDER BY prio", (peer,))


def find_role(peer, token):
    """Роль по приоритету или названию -> (prio, name) или None."""
    token = token.strip().lower().strip("«»\"'")
    for r in role_defs(peer):
        if str(r["prio"]) == token or r["name"].lower() == token or r["name"].lower().replace(".", "").replace(" ", "") == token.replace(".", "").replace(" ", ""):
            return r["prio"], r["name"]
    for r in role_defs(peer):
        if r["name"].lower().startswith(token) and len(token) >= 3:
            return r["prio"], r["name"]
    return None


def set_prio(peer, uid, p):
    if p <= 0:
        ex("DELETE FROM roles WHERE peer=? AND uid=?", (peer, uid))
    else:
        ex("INSERT OR REPLACE INTO roles(peer,uid,prio) VALUES(?,?,?)", (peer, uid, p))


def unity_peers(peer):
    c = chat(peer)
    if not c["unity"]:
        return [peer]
    return [r["peer"] for r in q("SELECT peer FROM chats WHERE unity=?", (c["unity"],))]


# ═══════════════ ЖУРНАЛ НАКАЗАНИЙ ═══════════════
def record(peer, uid, kind, by, details=""):
    ex("INSERT INTO punish(peer,uid,kind,by,ts,details) VALUES(?,?,?,?,?,?)", (peer, uid, kind, by, int(time.time()), details[:200]))
    lc = int(kv_get("logchat", "0") or 0)
    if lc:
        send(lc, "📝 Беседа %d · %s · %s %s %s" % (peer - CHAT_BASE, mention(by) if by else "авто", kind, mention(uid), details))


# ═══════════════ РЕЕСТР КОМАНД ═══════════════
class Cmd(object):
    def __init__(self, names, prio, desc, games, noprefix, pm, fn):
        self.names, self.prio, self.desc, self.games, self.noprefix, self.pm, self.fn = names, prio, desc, games, noprefix, pm, fn
        self.canon = names[0]


CMDS = {}
ALL = []


def cmd(names, prio=0, desc="", games=False, noprefix=False, pm=False):
    def deco(fn):
        c = Cmd(names.split(), prio, desc, games, noprefix, pm, fn)
        ALL.append(c)
        for n in c.names:
            CMDS[n] = c
        return fn
    return deco


def eff_prio(peer, c):
    r = q("SELECT prio FROM cmdprio WHERE peer=? AND cmd=?", (peer, c.canon), one=True)
    if r:
        return r["prio"]
    r = q("SELECT prio FROM cmdprio WHERE peer=0 AND cmd=?", (c.canon,), one=True)
    return r["prio"] if r else c.prio


class Ctx(object):
    def __init__(self, msg, body, cmdobj=None):
        self.msg = msg
        self.peer = msg["peer_id"]
        self.uid = msg["from_id"]
        self.cmid = msg.get("conversation_message_id", 0)
        self.level = prio(self.peer, self.uid)
        parts = body.split()
        self.name = parts[0].lower() if parts else ""
        self.args = parts[1:]
        self.rest = body[len(parts[0]):].strip() if parts else ""
        self.cmd = cmdobj

    def say(self, text, kb=None, ping=False):
        return send(self.peer, text, kb, ping)

    def target(self, consume=True):
        """Пользователь из ответа/пересылки/упоминания/ID/ссылки. -> (uid|None, оставшиеся аргументы)."""
        m = self.msg
        if m.get("reply_message") and m["reply_message"].get("from_id", 0) > 0:
            return m["reply_message"]["from_id"], self.args
        if m.get("fwd_messages") and m["fwd_messages"][0].get("from_id", 0) > 0:
            return m["fwd_messages"][0]["from_id"], self.args
        if self.args:
            u = resolve_user(self.args[0])
            if u:
                return u, self.args[1:]
        return None, self.args

    def need(self, who):
        """Проверка цели наказания. Возвращает текст отказа или None."""
        if who is None:
            return "Укажите пользователя: упоминанием, пересланным сообщением или ID."
        if who < 0:
            return "Сообществам наказания не выдаются."
        if who == self.uid:
            return "Вы не можете применить наказание к самому себе."
        tp = prio(self.peer, who)
        if tp >= CREATOR_PRIO or tp >= self.level:
            return "Вы не можете применить наказание к пользователю, роль которого выше или равна вашей."
        im = q("SELECT need FROM immune WHERE peer=? AND uid=?", (self.peer, who), one=True)
        if im and self.level < im["need"]:
            return "У пользователя иммунитет. Роль, необходимая для взаимодействия: %s и выше." % role_name(self.peer, im["need"])
        return None


def resolve_user(token):
    token = token.strip()
    m = re.match(r"^\[(?:id|club)(\d+)\|", token)
    if m:
        return int(m.group(1)) if token.startswith("[id") else -int(m.group(1))
    if token.isdigit():
        return int(token)
    name = re.sub(r"^(https?://)?(m\.)?vk\.(com|ru)/", "", token.lstrip("@"))
    m = re.fullmatch(r"id(\d+)", name)
    if m:
        return int(m.group(1))
    if not re.fullmatch(r"[A-Za-z0-9_.]{2,32}", name):
        return None
    try:
        r = api("utils.resolveScreenName", screen_name=name)
        if r and r.get("type") == "user":
            return r["object_id"]
    except Exception:
        pass
    return None


# ═══════════════ КНОПКИ И СТРАНИЦЫ ═══════════════
PAGERS = {}      # kind -> fn(peer, viewer, arg, page) -> (text, pages, extra_rows)
CALLBACKS = {}   # kind -> fn(obj, payload)


def pager(kind):
    def deco(fn):
        PAGERS[kind] = fn
        return fn
    return deco


def callback(kind):
    def deco(fn):
        CALLBACKS[kind] = fn
        return fn
    return deco


def make_kb(kind, viewer, arg, page, pages, extra=None):
    rows = []
    for row in (extra or []):
        rows.append([{"action": {"type": "callback", "label": lbl[:40],
                                 "payload": json.dumps({"k": kind, "u": viewer, "a": a, "p": 1}, ensure_ascii=False)}, "color": "primary"} for lbl, a in row])
    if pages > 1:
        nav = []
        if page > 1:
            nav.append({"action": {"type": "callback", "label": "← Назад", "payload": json.dumps({"k": kind, "u": viewer, "a": arg, "p": page - 1}, ensure_ascii=False)}, "color": "secondary"})
        if page < pages:
            nav.append({"action": {"type": "callback", "label": "Далее →", "payload": json.dumps({"k": kind, "u": viewer, "a": arg, "p": page + 1}, ensure_ascii=False)}, "color": "secondary"})
        rows.append(nav)
    return json.dumps({"inline": True, "buttons": rows}, ensure_ascii=False) if rows else None


def buttons_kb(rows):
    """rows: [[(label, payload_dict, color)]] -> JSON inline-клавиатуры."""
    return json.dumps({"inline": True, "buttons": [[{"action": {"type": "callback", "label": l[:40], "payload": json.dumps(p, ensure_ascii=False)}, "color": c}
                                                    for l, p, c in row] for row in rows]}, ensure_ascii=False)


def send_paged(ctx, kind, arg="", page=1):
    text, pages, extra = PAGERS[kind](ctx.peer, ctx.uid, arg, page)
    ctx.say(text, make_kb(kind, ctx.uid, arg, page, pages, extra))


def paginate(items, page, per=10):
    pages = max(1, (len(items) + per - 1) // per)
    page = min(max(1, page), pages)
    return items[(page - 1) * per: page * per], pages, page


def answer_event(obj, text=None):
    p = {"event_id": obj["event_id"], "user_id": obj["user_id"], "peer_id": obj["peer_id"]}
    if text:
        p["event_data"] = json.dumps({"type": "show_snackbar", "text": text[:90]}, ensure_ascii=False)
    try:
        api("messages.sendMessageEventAnswer", **p)
    except Exception as e:
        log.info("event answer: %s", e)


def handle_event(obj):
    try:
        payload = obj.get("payload")
        if isinstance(payload, str):
            payload = json.loads(payload)
        kind = payload.get("k")
        if kind in PAGERS:
            if payload.get("u") and payload["u"] != obj["user_id"]:
                return answer_event(obj, "Это не ваша кнопка, вызовите команду сами.")
            text, pages, extra = PAGERS[kind](obj["peer_id"], obj["user_id"], payload.get("a", ""), int(payload.get("p", 1)))
            api("messages.edit", peer_id=obj["peer_id"], conversation_message_id=obj["conversation_message_id"], message=text[:4000],
                keyboard=make_kb(kind, obj["user_id"], payload.get("a", ""), int(payload.get("p", 1)), pages, extra) or json.dumps({"inline": True, "buttons": []}))
            return answer_event(obj)
        if kind in CALLBACKS:
            return CALLBACKS[kind](obj, payload)
        answer_event(obj)
    except Exception:
        log.exception("event")
        answer_event(obj, "Ошибка")


# ═══════════════ ОБРАБОТКА СООБЩЕНИЙ ═══════════════
_URL = re.compile(r"(https?://|www\.|vk\.cc/|t\.me/|\b[a-z0-9-]+\.(ru|com|net|org|me|xyz|io|gg|su|рф|info|biz|ly)\b)", re.I)
_flood = defaultdict(lambda: deque(maxlen=30))
_flock = threading.Lock()


def touch_stat(peer, uid, msg):
    text = msg.get("text") or ""
    st = sum(1 for a in msg.get("attachments", []) if a.get("type") == "sticker")
    now = int(time.time())
    with _lock:
        _conn.execute("INSERT OR IGNORE INTO stats(peer,uid,msgs,chars,stickers,first,last) VALUES(?,?,0,0,0,?,?)", (peer, uid, now, now))
        _conn.execute("UPDATE stats SET msgs=msgs+1, chars=chars+?, stickers=stickers+?, last=? WHERE peer=? AND uid=?", (len(text), st, now, peer, uid))
        _conn.commit()


def active_row(table, peer, uid):
    r = q("SELECT * FROM %s WHERE peer=? AND uid=?" % table, (peer, uid), one=True)
    if r and r["until"] and r["until"] <= time.time():
        ex("DELETE FROM %s WHERE peer=? AND uid=?" % table, (peer, uid))
        return None
    return r


def quiet_on(c):
    return c["quiet_until"] == -1 or c["quiet_until"] > time.time()


def enforce(ctx, text):
    """Мут, бан, тишина, автомодерация. True — сообщение удалено."""
    peer, uid = ctx.peer, ctx.uid
    if active_row("bans", peer, uid):
        kick_user(peer, uid)
        return True
    if active_row("mutes", peer, uid):
        delete_msgs(peer, [ctx.cmid])
        return True
    if ctx.level > 0:
        return False
    c = chat(peer)
    if quiet_on(c):
        delete_msgs(peer, [ctx.cmid])
        return True
    if c["automod"]:
        if text and _URL.search(text):
            delete_msgs(peer, [ctx.cmid])
            send(peer, "🧹 %s, реклама и ссылки в беседе запрещены." % mention(uid))
            return True
        now = time.time()
        with _flock:
            dq = _flood[(peer, uid)]
            dq.append(now)
            hits = sum(1 for x in dq if now - x <= 8)
            if hits >= 6:
                dq.clear()
            else:
                hits = 0
        if hits:
            ex("INSERT OR REPLACE INTO mutes(peer,uid,until,by,ts,reason) VALUES(?,?,?,?,?,?)", (peer, uid, int(now) + 600, 0, int(now), "флуд"))
            record(peer, uid, "мут", 0, "10 мин, флуд")
            delete_msgs(peer, [ctx.cmid])
            send(peer, "🔇 %s замучен на 10 мин за флуд." % mention(uid))
            return True
    return False


def parse_command(text):
    """-> (тело команды, был_префикс) или (None, False)."""
    t = text.strip()
    m = re.match(r"^\[club\d+\|[^\]]*\]\s*,?\s*", t)
    if m:
        return t[m.end():].lstrip("".join(PREFIXES)), True
    if t and t[0] in PREFIXES:
        return t[1:], True
    return t, False


def role_deny_text(peer, need, have):
    return "🤖 У Вас недостаточно высокий приоритет для использования этой команды. Необходимая роль: '%s' (№%d), ваша роль: '%s' (№%d)." % (
        role_name(peer, need), need, role_name(peer, have), have)


def run_command(ctx, c):
    need = eff_prio(ctx.peer, c)
    if ctx.level < need:
        return ctx.say(role_deny_text(ctx.peer, need, ctx.level))
    if c.games and not chat(ctx.peer)["games"]:
        return ctx.say("🎮 Игры и экономика в этой беседе выключены владельцем.")
    try:
        c.fn(ctx)
    except VKError as e:
        log.warning("cmd %s: %s", c.canon, e)
        ctx.say(NO_RIGHTS if e.code in (925, 15) else "⚠️ Ошибка VK: %s" % e.msg)
    except Exception:
        log.exception("cmd %s", c.canon)
        ctx.say("⚠️ Что-то пошло не так, попробуйте ещё раз.")


def handle_action(msg, on_join=None):
    peer, act = msg["peer_id"], msg["action"]
    ensure_chat(peer)
    typ, member = act.get("type"), act.get("member_id", 0)
    if typ == "chat_invite_user":
        if member == -GROUP_ID:
            return send(peer, "👋 Всем привет! Я чат-менеджер. Выдайте мне администратора в беседе, затем владелец может написать !setup. Список команд: !помощь")
        if member > 0:
            if active_row("bans", peer, member):
                if kick_user(peer, member):
                    send(peer, "🚫 %s в списке заблокированных, исключён." % mention(member))
                return
            w = chat(peer)["welcome"]
            if w:
                send(peer, w.replace("{name}", mention(member)))


def handle_message(msg):
    peer, uid = msg["peer_id"], msg["from_id"]
    if uid < 0:
        return
    if peer < CHAT_BASE:
        return handle_private(msg)
    if msg.get("action"):
        return handle_action(msg)
    ensure_chat(peer)
    text = msg.get("text", "") or ""
    ctx = Ctx(msg, text)
    touch_stat(peer, uid, msg)
    if enforce(ctx, text):
        return
    body, prefixed = parse_command(text)
    if not body or not body.split():
        return
    name = body.split()[0].lower()
    c = CMDS.get(name)
    if c is None:
        if prefixed and len(name) >= 3:
            near = difflib.get_close_matches(name, list(CMDS), n=3, cutoff=0.7)
            if near:
                ctx.say("🤔 Такой команды нет. Возможно, вы имели в виду: " + ", ".join("!" + n for n in dict.fromkeys(near)))
        return
    if not prefixed and not c.noprefix:
        return
    run_command(Ctx(msg, body, c), c)


def handle_private(msg):
    uid = msg["from_id"]
    body, prefixed = parse_command(msg.get("text", "") or "")
    ctx = Ctx(msg, body or "")
    c = CMDS.get(ctx.name)
    if c and c.pm and is_ws(uid):
        return run_command(Ctx(msg, body, c), c)
    if c and c.canon == "report":
        return run_command(Ctx(msg, body, c), c)
    send(msg["peer_id"], "Привет! Я чат-менеджер для бесед. Добавьте сообщество в беседу и выдайте администратора, затем напишите !setup. Жалобы и идеи: /report текст.")
