"""
Клиент для личного кабинета ЖКХ УК Октябрьская.
Автоматизация ввода показаний счётчиков воды.
"""

import re
import sys
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from logger import get_logger


@dataclass
class Meter:
    """Прибор учёта."""
    service: str          # Название услуги
    serial: str           # Серийный номер
    verification_date: str  # Дата поверки
    last_reading_date: str  # Дата последнего показания
    last_value: float     # Последнее показание
    meter_id: str         # ID счётчика в системе
    min_value: float      # Минимальное допустимое значение
    max_value: float      # Максимальное допустимое значение
    value_max: float      # Абсолютный максимум


@dataclass
class AccountInfo:
    """Информация о лицевом счёте."""
    number: str           # Номер лицевого счёта
    address: str          # Адрес
    residents: str        # Количество проживающих
    area: str             # Общая площадь
    organization: str     # Обслуживающая организация
    debt: str             # Задолженность
    last_payment: str     # Последний платёж


class UKZhkhClient:
    """Клиент для работы с личным кабинетом ЖКХ."""

    def __init__(self, base_url: str = "https://uk-sibiryak.jf54.ru"):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(
            follow_redirects=True,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            },
            timeout=30.0,
        )
        self.authenticated = False
        self.redirect_url: Optional[str] = None
        self.logger = get_logger()

    def login(self, email: str, password: str) -> bool:
        """Авторизация в системе."""
        auth_url = f"{self.base_url}/account/authenticate"

        self.logger.info(f"Водоканал: авторизация ({email})")
        self.logger.debug(f"Водоканал: URL={auth_url}, email={email}, password={password}")

        data = {
            "AuthForm[email]": email,
            "AuthForm[password]": password,
            "AuthForm[rememberMe]": "0",
            "yt0": "Войти в систему",
        }

        response = self.client.post(auth_url, data=data)
        self.logger.debug(f"Водоканал: статус={response.status_code}, url={response.url}")

        if response.status_code == 200 and "Войти в систему" in response.text:
            self.logger.warning("Водоканал: авторизация не удалась (страница логина)")
            return False

        if response.status_code in (301, 302) or "location" in str(response.headers).lower():
            final_url = str(response.url)
            if "authenticate" not in final_url:
                self.authenticated = True
                self.redirect_url = final_url
                self.logger.info(f"Водоканал: авторизация успешна, redirect={final_url}")
                return True

        self.authenticated = "выход" in response.text.lower() or "личные данные" in response.text.lower()
        if self.authenticated:
            self.redirect_url = str(response.url)
            self.logger.info(f"Водоканал: авторизация успешна (по содержимому)")

        return self.authenticated

    def get_account_info(self) -> Optional[AccountInfo]:
        """Получение информации о лицевом счёте."""
        if not self.authenticated:
            return None

        url = self.redirect_url or f"{self.base_url}/"
        response = self.client.get(url)

        if response.status_code != 200:
            return None

        soup = BeautifulSoup(response.text, "lxml")

        info = AccountInfo(
            number="",
            address="",
            residents="",
            area="",
            organization="",
            debt="",
            last_payment="",
        )

        blockinfo = soup.find("div", class_="blockinfo")
        if not blockinfo:
            return info

        text = blockinfo.get_text()

        number_match = re.search(r"Номер:\s*(\d+)", text)
        if number_match:
            info.number = number_match.group(1)

        address_match = re.search(r"Адрес:\s*(.+?)(?:\n|$)", text)
        if address_match:
            info.address = address_match.group(1).strip()

        residents_match = re.search(r"Количество проживающих:\s*(\d+\s*чел\.?)", text)
        if residents_match:
            info.residents = residents_match.group(1).strip()

        area_match = re.search(r"Общая площадь:\s*([\d.]+\s*м\.кв\.?)", text)
        if area_match:
            info.area = area_match.group(1).strip()

        org_link = blockinfo.find("a")
        if org_link:
            info.organization = org_link.get_text().strip()

        debt_match = re.search(r"Итого к оплате.*?([\d,.]+\s*руб\.?)", text, re.DOTALL)
        if debt_match:
            info.debt = debt_match.group(1).strip()
        elif "0.00" in text or "0,00" in text:
            info.debt = "0.00 руб."

        payment_match = re.search(r"Последний платеж.*?([\d.,]+\s*руб\.?)", text, re.DOTALL)
        if payment_match:
            info.last_payment = payment_match.group(1).strip()

        ls_info = soup.find("div", class_="ls-info")
        if ls_info:
            link = ls_info.find("a")
            if link:
                info.address = link.get_text().strip()

        return info

    def get_meters(self) -> list[Meter]:
        """Получение списка счётчиков."""
        if not self.authenticated:
            return []

        pu_url = self.redirect_url or self.base_url
        base = pu_url.rstrip("/")
        if "octyabrskaya" not in base:
            base = base.replace("uk-sibiryak", "octyabrskaya")

        pu_url = f"{base}/ls/pu"
        response = self.client.get(pu_url)

        if response.status_code != 200:
            return []

        soup = BeautifulSoup(response.text, "lxml")
        meters = []

        table = soup.find("table", class_="items")
        if not table:
            return meters

        rows = table.find("tbody")
        if not rows:
            return meters

        for row in rows.find_all("tr"):
            cells = row.find_all("td")
            if len(cells) < 6:
                continue

            service = cells[0].get_text().strip()
            serial = cells[1].get_text().strip()
            verification_date = cells[2].get_text().strip()
            last_reading_date = cells[3].get_text().strip()
            last_value_text = cells[4].get_text().strip()

            try:
                last_value = float(last_value_text.replace(",", "."))
            except ValueError:
                continue

            value_input = cells[5].find("input", {"type": "text"})
            if not value_input:
                continue

            name_val = value_input.get("name", "")
            meter_id = str(name_val).replace("values[", "").replace("]", "") if name_val else ""

            min_val_str = str(value_input.get("minvalue", "0") or "0")
            max_val_str = str(value_input.get("maxvalue", "99999") or "99999")
            value_max_str = str(value_input.get("valuemax", "99999") or "99999")
            
            min_val = float(min_val_str.replace(",", "."))
            max_val = float(max_val_str.replace(",", "."))
            value_max = float(value_max_str.replace(",", "."))

            meter = Meter(
                service=service,
                serial=serial,
                verification_date=verification_date,
                last_reading_date=last_reading_date,
                last_value=last_value,
                meter_id=meter_id,
                min_value=min_val,
                max_value=max_val,
                value_max=value_max,
            )
            meters.append(meter)

        return meters

    def submit_readings(self, readings: dict[str, float]) -> bool:
        """
        Отправка показаний.
        readings: dict с meter_id -> новое значение
        """
        if not self.authenticated or not readings:
            self.logger.warning("Водоканал: отмена отправки (не авторизован или нет показаний)")
            return False

        pu_url = self.redirect_url or self.base_url
        base = pu_url.rstrip("/")
        if "octyabrskaya" not in base:
            base = base.replace("uk-sibiryak", "octyabrskaya")

        pu_url = f"{base}/ls/pu"
        self.logger.info(f"Водоканал: отправка показаний на {pu_url}")

        meters = self.get_meters()
        meters_dict = {m.meter_id: m for m in meters}

        data = {}
        from datetime import datetime
        current_date = datetime.now().strftime("%d.%m.%Y")

        for meter_id, new_value in readings.items():
            if meter_id not in meters_dict:
                self.logger.warning(f"Водоканал: счётчик {meter_id} не найден")
                continue

            meter = meters_dict[meter_id]
            self.logger.info(f"Водоканал: {meter.service} ({meter.serial}): {meter.last_value} -> {new_value}")

            data[f"values[{meter_id}]"] = str(new_value)
            data[f"groups[{meter_id}]"] = ""
            data[f"serials[{meter_id}]"] = meter.serial
            data[f"prev[{meter_id}]"] = str(meter.last_value)
            data[f"max[{meter_id}]"] = str(meter.value_max)
            data[f"dates[{meter_id}]"] = current_date

        data["yt0"] = "Передать показания"
        self.logger.debug(f"Водоканал: данные запроса: {data}")

        response = self.client.post(pu_url, data=data)
        self.logger.info(f"Водоканал: ответ {response.status_code}")
        self.logger.debug(f"Водоканал: тело ответа: {response.text[:500]}")

        success = response.status_code == 200
        if success:
            self.logger.info("Водоканал: показания успешно переданы")
        else:
            self.logger.error(f"Водоканал: ошибка отправки показаний (статус {response.status_code})")
        
        return success

    def logout(self) -> None:
        """Выход из системы."""
        if not self.authenticated:
            return

        base = self.redirect_url or self.base_url
        base = base.rstrip("/")
        if "octyabrskaya" not in base:
            base = base.replace("uk-sibiryak", "octyabrskaya")

        logout_url = f"{base}/account/logout"
        self.client.get(logout_url)
        self.authenticated = False

    def close(self) -> None:
        """Закрытие соединения."""
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


def find_meter_by_keywords(meters: list[Meter], keywords: list[str]) -> Optional[Meter]:
    """Поиск счётчика по ключевым словам в названии услуги."""
    for meter in meters:
        service_lower = meter.service.lower()
        for keyword in keywords:
            if keyword.lower() in service_lower:
                return meter
    return None


def find_meter_by_serial(meters: list[Meter], serial: str) -> Optional[Meter]:
    """Поиск счётчика по серийному номеру."""
    if not serial:
        return None
    serial_lower = serial.lower()
    for meter in meters:
        if meter.serial.lower() == serial_lower:
            return meter
    return None


def print_meters_table(meters: list[Meter]) -> None:
    """Вывод таблицы счётчиков в консоль."""
    if not meters:
        print("Счётчики не найдены")
        return

    print("\n" + "=" * 100)
    print(f"{'Услуга':<40} {'Серийный номер':<15} {'Последнее':<12} {'Диапазон':<20}")
    print("-" * 100)

    for meter in meters:
        range_str = f"{meter.min_value:.0f} - {meter.max_value:.0f}"
        print(f"{meter.service:<40} {meter.serial:<15} {meter.last_value:<12.4f} {range_str:<20}")

    print("=" * 100 + "\n")


def print_account_info(info: AccountInfo) -> None:
    """Вывод информации о лицевом счёте."""
    print("\n" + "-" * 50)
    print("Информация о лицевом счёте:")
    print("-" * 50)
    print(f"Номер:              {info.number}")
    print(f"Адрес:              {info.address}")
    print(f"Проживающих:        {info.residents}")
    print(f"Площадь:            {info.area}")
    print(f"Организация:        {info.organization}")
    print(f"Задолженность:      {info.debt}")
    print(f"Последний платёж:   {info.last_payment}")
    print("-" * 50 + "\n")


if __name__ == "__main__":
    print("Модуль клиента ЖКХ. Используйте как библиотеку или запустите main_gui.py / main_cli.py")
