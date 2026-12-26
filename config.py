"""
Модуль конфигурации для работы с несколькими учётными записями.
"""

import os
import sys
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional

from dotenv import load_dotenv


def get_base_dir() -> Path:
    """Получить базовую директорию (где находится exe или скрипт)."""
    if getattr(sys, 'frozen', False):
        # Запущено из EXE (PyInstaller)
        return Path(sys.executable).parent
    else:
        # Запущено из Python скрипта
        return Path(__file__).parent


@dataclass
class AccountConfig:
    """Конфигурация одной учётной записи."""
    index: int
    
    # УК Октябрьская
    jf54_email: str = ""
    jf54_password: str = ""
    jf54_base_url: str = "https://uk-sibiryak.jf54.ru"
    jf54_hot_meter_serial: str = ""  # Серийник ГВС
    jf54_cold_meter_serial: str = ""  # Серийник ХВ
    jf54_hot_keywords: list[str] = field(default_factory=lambda: ["ГВС", "горяч"])
    jf54_cold_keywords: list[str] = field(default_factory=lambda: ["Хол.вода"])
    
    # Новосибирскэнергосбыт
    nskes_login: str = ""
    nskes_password: str = ""
    nskes_meter_serial: str = "A012345"
    
    @property
    def has_jf54(self) -> bool:
        """Есть ли учётные данные для УК Октябрьская."""
        return bool(self.jf54_email and self.jf54_password)
    
    @property
    def has_nskes(self) -> bool:
        """Есть ли учётные данные для Новосибирскэнергосбыт."""
        return bool(self.nskes_login and self.nskes_password)
    
    @property
    def display_name(self) -> str:
        """Отображаемое имя для вкладки."""
        parts = []
        if self.has_jf54:
            parts.append(f"УК: {self.jf54_email}")
        if self.has_nskes:
            parts.append(f"НСК: {self.nskes_login}")
        return f"Аккаунт {self.index}" if not parts else " | ".join(parts)


def load_all_accounts() -> list[AccountConfig]:
    """Загрузка всех учётных записей из .env файла."""
    env_path = get_base_dir() / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    
    accounts = []
    index = 0
    
    while True:
        # Проверяем наличие хотя бы одного типа учётных данных
        jf54_email = os.getenv(f"JF54.EMAIL.{index}", "")
        nskes_login = os.getenv(f"NSKES_LOGIN.{index}", "")
        
        if not jf54_email and not nskes_login:
            break
        
        # Загружаем конфигурацию для этого индекса
        hot_keywords_str = os.getenv(f"JF54.HOT_WATER_KEYWORDS.{index}", "ГВС,горяч")
        cold_keywords_str = os.getenv(f"JF54.COLD_WATER_KEYWORDS.{index}", "Хол.вода")
        
        account = AccountConfig(
            index=index,
            jf54_email=jf54_email,
            jf54_password=os.getenv(f"JF54.PASSWORD.{index}", ""),
            jf54_base_url=os.getenv(f"JF54.BASE_URL.{index}", "https://uk-sibiryak.jf54.ru"),
            jf54_hot_meter_serial=os.getenv(f"JF54.HOT_METER_SERIAL.{index}", ""),
            jf54_cold_meter_serial=os.getenv(f"JF54.COLD_METER_SERIAL.{index}", ""),
            jf54_hot_keywords=[k.strip() for k in hot_keywords_str.split(",") if k.strip()],
            jf54_cold_keywords=[k.strip() for k in cold_keywords_str.split(",") if k.strip()],
            nskes_login=nskes_login,
            nskes_password=os.getenv(f"NSKES_PASSWORD.{index}", ""),
            nskes_meter_serial=os.getenv(f"NSKES_METER_SERIAL.{index}", "A012345"),
        )
        
        accounts.append(account)
        index += 1
    
    # Если нет учётных записей с номерами, пробуем загрузить старую конфигурацию
    if not accounts:
        # Поддержка старого формата (без номеров)
        email = os.getenv("EMAIL", "") or os.getenv("JF54.EMAIL", "")
        password = os.getenv("PASSWORD", "") or os.getenv("JF54.PASSWORD", "")
        
        if email or os.getenv("NSKES_LOGIN", ""):
            account = AccountConfig(
                index=0,
                jf54_email=email,
                jf54_password=password,
                jf54_base_url=os.getenv("BASE_URL", "https://uk-sibiryak.jf54.ru"),
                jf54_hot_keywords=[k.strip() for k in os.getenv("HOT_WATER_KEYWORDS", "ГВС,горяч").split(",")],
                jf54_cold_keywords=[k.strip() for k in os.getenv("COLD_WATER_KEYWORDS", "Хол.вода").split(",")],
                nskes_login=os.getenv("NSKES_LOGIN", ""),
                nskes_password=os.getenv("NSKES_PASSWORD", ""),
                nskes_meter_serial=os.getenv("NSKES_METER_SERIAL", "A012345"),
            )
            accounts.append(account)
    
    return accounts


def get_account_by_index(index: int) -> Optional[AccountConfig]:
    """Получить учётную запись по индексу."""
    accounts = load_all_accounts()
    for acc in accounts:
        if acc.index == index:
            return acc
    return None


if __name__ == "__main__":
    # Тест
    accounts = load_all_accounts()
    print(f"Загружено учётных записей: {len(accounts)}")
    for acc in accounts:
        print(f"\n{acc.display_name}")
        print(f"  УК Октябрьская: {'Есть' if acc.has_jf54 else 'Нет'}")
        print(f"  Новосибирскэнергосбыт: {'Есть' if acc.has_nskes else 'Нет'}")
