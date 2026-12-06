# PLAY MANAGER — единый VK-бот: RPG + чат-менеджер + глобальные роли
import os, sys, time, re, sqlite3, traceback
from pathlib import Path
from dotenv import load_dotenv
from vk_api import VkApi
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType

BASE = Path(__file__).resolve().parent
os.chdir(BASE)
load_dotenv(BASE / '.env')

import pm_config
pm_config.TOKEN = os.getenv('VK_TOKEN', pm_config.TOKEN)
pm_config.OWNER_ID = int(os.getenv('VK_OWNER', str(pm_config.OWNER_ID or 0)))
pm_config.DB_PATH = os.getenv('MANAGER_DB', 'manager.db')
import core
import mod, fun, admin  # регистрация команд чат-менеджера
import db as game_db
from commands import route as game_route
from utils.helpers import get_name, send
from config.settings import ADMIN_IDS as CONFIG_ADMINS

TOKEN = os.getenv('VK_TOKEN', '')
GROUP_ID = int(os.getenv('VK_GROUP_ID', '0'))
OWNER_ID = int(os.getenv('VK_OWNER', '0'))
if not TOKEN or not GROUP_ID:
    raise SystemExit('Укажи VK_TOKEN и VK_GROUP_ID в переменных Railway/GitHub Secrets.')
if not OWNER_ID:
    raise SystemExit('Укажи VK_OWNER — числовой VK ID основного владельца.')

# Одна SQLite-БД для глобальных ролей/банов; игровые и чатовые таблицы — отдельные БД исходников.
GLOBAL_DB = os.getenv('GLOBAL_DB', 'global.db')
gcon = sqlite3.connect(GLOBAL_DB, check_same_thread=False)
gcon.row_factory = sqlite3.Row
gcon.executescript('''
CREATE TABLE IF NOT EXISTS global_roles(uid INTEGER PRIMARY KEY, role INTEGER NOT NULL, by_uid INTEGER, changed INTEGER);
CREATE TABLE IF NOT EXISTS global_bans(uid INTEGER PRIMARY KEY, reason TEXT, by_uid INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS global_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, actor INTEGER, action TEXT, target INTEGER, details TEXT, ts INTEGER);
'''); gcon.commit()
ROLES = {1:'Владелец бота (основной)',2:'Владелец бота (не основной)',3:'Разработчик бота',4:'Специальный руководитель',5:'Основной зам. специального руководителя',6:'Зам. специального руководителя'}

def grow(uid):
    if uid == OWNER_ID: return 1
    row=gcon.execute('SELECT role FROM global_roles WHERE uid=?',(uid,)).fetchone()
    return int(row['role']) if row else 0

def glog(actor, action, target=0, details=''):
    gcon.execute('INSERT INTO global_logs(actor,action,target,details,ts) VALUES(?,?,?,?,?)',(actor,action,target,details,int(time.time())))
    gcon.commit()

def reply(peer, text):
    try: core.send(peer, text)
    except Exception: pass

def norm(s): return re.sub(r'\\s+',' ',s.strip()).lower()

def global_commands(msg, body):
    uid, peer = msg['from_id'], msg['peer_id']
    bits=body.split(); cmd=bits[0].lower(); args=bits[1:]
    rank=grow(uid)
    if cmd in ('игровые','игры-команды'):
        reply(peer, '🎮 ИГРОВЫЕ КОМАНДЫ\n/help · /баланс · /профиль · /топ · /работа · /бонус · /ставка <сумма> · /дуэль\n/магазин · /купить <предмет> · /инвентарь · /использовать <предмет> · /использовать-все <предмет> · /экипировать <предмет>\n/квесты · /выполнить-квесты · /босс · /создать-босса · /атака\n/игры · /кнб <вариант> · /число <число> · /рулетка <ставка> · /монетка <орёл/решка>\n/вызов <ID> <ставка> · /принять · /отклонить · /бой · /pvp · /отменить · /сезон\n/клан · /создать-клан <название> · /клан-участники · /клан-пригласить <ID> · /клан-выйти · /клан-топ · /клан-распустить · /клан-принять · /клан-найти · /клан-казна · /клан-отклонить · /клан-кикнуть <ID>')
        return True
    if cmd in ('help','хелп','start','старт'):
        reply(peer,'📚 PLAY MANAGER\n/игровые — игровые команды\n/help — общая помощь\n/ghelp — глобальные и административные команды\n/помощь — команды чат-менеджера.')
        return True
    if cmd in ('ghelp','гпомощь'):
        lines=['🌐 ГЛОБАЛЬНАЯ СПРАВКА','/ghelp — эта справка','/gstaff — глобальный состав','/ginfo — информация о боте','/gstats — статистика','/glogs — журнал действий']
        if rank==1: lines += ['/grole <ID> <1-6> — назначить глобальную роль','/grrole <ID> — снять глобальную роль','/gban <ID> <причина> — глобальная блокировка','/gunban <ID> — снять глобальную блокировку','/gresetrole — (не используется)']
        lines += ['', '🎮 RPG-АДМИНИСТРИРОВАНИЕ (основной владелец и ADMIN_IDS):','/админка · /статистика · /игроки · /выдать <ID> <сумма> · /бан <ID> · /разбан <ID> · /мут <ID> <минуты>','/проверить <ID> · /очистить <ID> · /сбросить-сезон · /сбросить-босса · /рассылка <текст> · /обновить-имена','/ограничить · /открыть · /приветствие <текст> · /прощание <текст> · /настройки-беседы · /уведомления <вход/выход> <вкл/выкл>']
        if rank==1: lines += ['', '👑 ГЛОБАЛЬНОЕ УПРАВЛЕНИЕ: /grole · /grrole · /gban · /gunban']
        reply(peer,'\n'.join(lines)); return True
    if cmd in ('gstaff','состав'):
        rows=gcon.execute('SELECT uid,role FROM global_roles ORDER BY role,uid').fetchall()
        lines=['👥 ГЛОБАЛЬНЫЙ СОСТАВ',f'{OWNER_ID} — {ROLES[1]}']
        lines += [f"{r['uid']} — {ROLES.get(r['role'],'Неизвестно')}" for r in rows]
        reply(peer,'\n'.join(lines)); return True
    if cmd=='ginfo':
        reply(peer, f'PLAY MANAGER\nVK Group ID: {GROUP_ID}\nОсновной владелец: {OWNER_ID}\nГлобальных сотрудников: {gcon.execute("SELECT COUNT(*) FROM global_roles").fetchone()[0]}'); return True
    if cmd=='gstats':
        reply(peer, f"📊 PLAY MANAGER\nГлобальных ролей: {gcon.execute('SELECT COUNT(*) FROM global_roles').fetchone()[0]}\nГлобальных блокировок: {gcon.execute('SELECT COUNT(*) FROM global_bans').fetchone()[0]}"); return True
    if cmd=='glogs':
        if rank>4: reply(peer,'⛔ Недостаточно прав.'); return True
        rows=gcon.execute('SELECT * FROM global_logs ORDER BY id DESC LIMIT 15').fetchall()
        reply(peer,'🧾 ЖУРНАЛ\n'+'\n'.join(f"#{r['id']} {r['actor']} → {r['action']} {r['target']} {r['details']}" for r in rows) if rows else 'Журнал пуст.'); return True
    if cmd in ('grole','grrole','gban','gunban'):
        if rank!=1: reply(peer,'⛔ Команда доступна только основному владельцу.'); return True
        if not args or not args[0].isdigit(): reply(peer,'Формат: /'+cmd+' <VK ID>'+(' <1-6>' if cmd=='grole' else ' [причина]' if cmd=='gban' else '')); return True
        target=int(args[0])
        if target==OWNER_ID: reply(peer,'Нельзя изменять роль/статус основного владельца.'); return True
        if cmd=='grole':
            if len(args)<2 or not args[1].isdigit() or int(args[1]) not in ROLES: reply(peer,'Укажи роль от 1 до 6.'); return True
            role=int(args[1]); gcon.execute('INSERT OR REPLACE INTO global_roles(uid,role,by_uid,changed) VALUES(?,?,?,?)',(target,role,uid,int(time.time()))); gcon.commit(); glog(uid,'назначена роль '+ROLES[role],target)
            reply(peer,f'✅ Пользователю {target} назначена роль: {ROLES[role]}.'); return True
        if cmd=='grrole':
            gcon.execute('DELETE FROM global_roles WHERE uid=?',(target,)); gcon.commit(); glog(uid,'снята глобальная роль',target); reply(peer,f'✅ Глобальная роль пользователя {target} снята.'); return True
        if cmd=='gban':
            reason=' '.join(args[1:]) or 'Не указана'; gcon.execute('INSERT OR REPLACE INTO global_bans(uid,reason,by_uid,ts) VALUES(?,?,?,?)',(target,reason,uid,int(time.time()))); gcon.commit(); glog(uid,'глобальная блокировка',target,reason); reply(peer,f'⛔ Пользователь {target} внесён в глобальный бан.'); return True
        gcon.execute('DELETE FROM global_bans WHERE uid=?',(target,)); gcon.commit(); glog(uid,'снята глобальная блокировка',target); reply(peer,f'✅ Глобальная блокировка {target} снята.'); return True
    return False

# Игровой роутер исходника использует команды без префикса и с пробелами внутри.
ALIASES={'использовать-все':'использовать все','создать-клан':'создать клан','клан-участники':'клан участники','клан-пригласить':'клан пригласить','клан-выйти':'клан выйти','клан-топ':'клан топ','клан-распустить':'клан распустить','клан-принять':'клан принять','клан-найти':'клан найти','клан-казна':'клан казна','клан-отклонить':'клан отклонить','клан-кикнуть':'клан кикнуть','создать-босса':'создать босса','сбросить-сезон':'сбросить сезон','сбросить-босса':'сбросить босса','настройки-беседы':'настройки беседы'}
RPG_ADMIN_NAMES={'админка','статистика','игроки','выдать','бан','разбан','мут','проверить','очистить','сбросить-сезон','сбросить-босса','рассылка','обновить-имена','ограничить','открыть','приветствие','прощание','настройки-беседы','уведомления'}

def process(msg):
    uid=msg.get('from_id',0); peer=msg.get('peer_id',0)
    if uid<0: return
    if gcon.execute('SELECT 1 FROM global_bans WHERE uid=?',(uid,)).fetchone():
        return
    text=(msg.get('text') or '').strip()
    if not text.startswith('/'):
        # Чат-менеджер исходника поддерживает только команды с префиксом; обычные сообщения нужны для статистики/автомода.
        core.handle_message(msg); return
    body=text[1:].strip()
    if not body: return
    if global_commands(msg,body): return
    first=body.split()[0].lower()
    mapped=ALIASES.get(first,first)
    rest=body[len(body.split()[0]):].strip()
    rpg_text=(mapped+' '+rest).strip()
    if first in RPG_ADMIN_NAMES and grow(uid)!=1 and uid not in CONFIG_ADMINS:
        reply(peer,'⛔ Эта команда доступна только основному владельцу или ID из ADMIN_IDS.'); return
    try:
        player=game_db.get_player(uid, lambda u:get_name(api,u))
        player['last_peer_id']=peer
        handled=game_route(rpg_text.lower(),uid,peer,rpg_text,player,api,list(set(CONFIG_ADMINS+[OWNER_ID])))
        if handled: return
    except Exception:
        traceback.print_exc(); reply(peer,'⚠️ Ошибка игровой команды. Проверьте логи Railway.'); return
    # Команды чат-менеджера: его собственный роутер тоже понимает /.
    core.handle_message(msg)

session=VkApi(token=TOKEN)
api=session.get_api()

def main():
    core.init_db(pm_config.DB_PATH)
    game_db.init_db(); game_db.init_chat_settings_table()
    print(f'PLAY MANAGER запущен | группа {GROUP_ID} | основной владелец {OWNER_ID}',flush=True)
    while True:
        try:
            poll=VkBotLongPoll(session,GROUP_ID)
            for event in poll.listen():
                if event.type==VkBotEventType.MESSAGE_NEW:
                    process(event.obj['message'])
                elif event.type==VkBotEventType.MESSAGE_EVENT:
                    try: core.handle_event(event.obj)
                    except Exception: traceback.print_exc()
        except KeyboardInterrupt: break
        except Exception:
            traceback.print_exc(); time.sleep(5)

if __name__=='__main__': main()
