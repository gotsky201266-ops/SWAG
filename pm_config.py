# -*- coding: utf-8 -*-
"""Настройки бота. Впишите ключ сообщества и свой числовой VK ID."""
import os

TOKEN = os.environ.get("VK_TOKEN", "ВСТАВЬТЕ_ТОКЕН_СООБЩЕСТВА")   # ключ доступа сообщества
OWNER_ID = int(os.environ.get("VK_OWNER", "0"))                    # создатель бота (ваш VK ID)
DB_PATH = os.environ.get("VK_DB", "manager.db")
BOT_NAME = "GAME"                                                  # как бот называет себя
