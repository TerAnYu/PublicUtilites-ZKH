"""
Клиент для личного кабинета Новосибирскэнергосбыт (narod.nskes.ru).
Автоматизация ввода показаний счётчиков электроэнергии.
"""

import re
import json
from dataclasses import dataclass
from typing import Optional

import httpx
from bs4 import BeautifulSoup

from logger import get_logger


@dataclass
class NarodMeter:
    """Прибор учёта в системе Новосибирскэнергосбыт."""
    serial_number: str      # Серийный номер (например, "A012345")
    contract_id: str        # ID договора (contractId)
    abon_id: str            # ID абонента
    meter_reading: int      #Last показание
    date_reading: str       # Дата последнего показания
    verification_date: str  # Дата поверки
    unit: str               # Единица измерения (кВт*ч)
    can_enter: bool         # Можно ли передать показания
    device_number: int      # Номер устройства (для формы)
    service_name: str       # Название услуги (электропотребление)
    debt_amount: float      # Задолженность
    company: str = ""       # Название организации


@dataclass
class NarodAccount:
    """Лицевой счёт в системе Новосибирскэнергосбыт."""
    account_id: str         # ID лицевого счёта
    address: str            # Адрес
    contracts: list[NarodMeter]  # Договоры и счётчики


class NarodClient:
    """Клиент для работы с личным кабинетом Новосибирскэнергосбыт."""

    BASE_URL = "https://narod.nskes.ru"

    def __init__(self):
        self.client = httpx.Client(
            follow_redirects=True,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
                "X-Requested-With": "XMLHttpRequest",
            },
            timeout=30.0,
        )
        self.authenticated = False
        self.csrf_token: Optional[str] = None
        self.logger = get_logger()

    def _get_csrf_token(self) -> Optional[str]:
        """Получение CSRF-токена из cookies."""
        # Получаем токен из cookie
        csrf_cookie = self.client.cookies.get("_csrf-lk")
        if csrf_cookie:
            # Формат: hash:i:{i:0;s:8:"_csrf-lk";i:1;s:32:"TOKEN";}
            match = re.search(r's:32:"([^"]+)"', csrf_cookie)
            if match:
                return match.group(1)
        
        # Пробуем получить из HTML
        response = self.client.get(self.BASE_URL)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")
            meta = soup.find("meta", {"name": "csrf-token"})
            if meta:
                content = meta.get("content")
                return str(content) if content else None

        return None

    def login(self, login: str, password: str) -> bool:
        """Авторизация в системе."""
        self.logger.info(f"Энергосбыт: авторизация ({login})")
        self.logger.debug(f"Энергосбыт: login={login}, password={password}")
        
        # Сначала получаем CSRF-токен
        login_page = self.client.get(f"{self.BASE_URL}/login/")
        self.logger.debug(f"Энергосбыт: страница логина статус={login_page.status_code}")

        csrf_token = None
        if login_page.status_code == 200:
            soup = BeautifulSoup(login_page.text, "lxml")
            # Ищем CSRF-токен в форме или meta
            csrf_input = soup.find("input", {"name": "_csrf-lk"})
            if csrf_input:
                value = csrf_input.get("value")
                csrf_token = str(value) if value else None

            # Или из meta-тега
            if not csrf_token:
                meta = soup.find("meta", {"name": "csrf-token"})
                if meta:
                    content = meta.get("content")
                    csrf_token = str(content) if content else None

        # Получаем токен из cookie
        csrf_cookie = self.client.cookies.get("_csrf-lk")
        if csrf_cookie:
            # Формат: hash:i:{i:0;s:8:"_csrf-lk";i:1;s:32:"TOKEN";}
            match = re.search(r's:32:"([^"]+)"', csrf_cookie)
            if match:
                csrf_token = match.group(1)

        if not csrf_token:
            # Пробуем получить из ответа
            csrf_token = self._extract_csrf_from_response(login_page.text)

        if not csrf_token:
            self.logger.error("Энергосбыт: CSRF-токен не получен")
            return False

        self.csrf_token = csrf_token
        self.logger.debug(f"Энергосбыт: CSRF-токен получен")

        # Авторизация
        files = {
            "_csrf-lk": (None, csrf_token),
            "type_login": (None, "email"),
            "Login[login]": (None, login),
            "Login[password]": (None, password),
        }

        headers = {
            "X-CSRF-Token": csrf_token,
            "X-PJAX": "true",
            "X-PJAX-Container": "#p0",
        }

        response = self.client.post(
            f"{self.BASE_URL}/login/",
            files=files,
            headers=headers,
        )
        self.logger.debug(f"Энергосбыт: ответ логина статус={response.status_code}")

        # Проверяем успешность авторизации
        # При успешной авторизации происходит редирект (302) и устанавливается cookie advanced-lk
        advanced_lk = self.client.cookies.get("advanced-lk")
        if advanced_lk and advanced_lk != "deleted":
            self.authenticated = True
            self.logger.info(f"Энергосбыт: авторизация успешна (cookie advanced-lk)")
            return True

        # Также проверяем статус ответа (может быть 200 после редиректа)
        if response.status_code in (200, 302) and self.client.cookies.get("advanced-lk"):
            self.authenticated = True
            self.logger.info(f"Энергосбыт: авторизация успешна (статус + cookie)")
            return True

        self.logger.warning(f"Энергосбыт: авторизация не удалась")
        return False

        return False

    def _extract_csrf_from_response(self, html: str) -> Optional[str]:
        """Извлечение CSRF-токена из HTML."""
        # Ищем в JavaScript
        match = re.search(r'_csrf-lk["\s:]+([A-Za-z0-9_\-]+=*)', html)
        if match:
            return match.group(1)
        return None

    def get_accounts(self) -> list[NarodAccount]:
        """Получение списка лицевых счетов и счётчиков."""
        if not self.authenticated:
            return []

        headers = {
            "X-CSRF-Token": self.csrf_token or "",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        }

        response = self.client.get(
            f"{self.BASE_URL}/debts/get-accounts/",
            headers=headers,
        )

        if response.status_code != 200:
            return []

        try:
            data = response.json()
        except json.JSONDecodeError:
            return []

        accounts = []
        items = data.get("items", [])

        for item in items:
            account_id = item.get("id", "")
            address = item.get("address", "")
            contracts = []

            for contract in item.get("contracts", []):
                contract_id = contract.get("id", "")
                abon_id = contract.get("abonentId", "")
                debt_amount = contract.get("debtAmount", 0)
                prod_name = contract.get("prodName", "")
                company = contract.get("company", "")

                for device in contract.get("meterDevices", []):
                    meter = NarodMeter(
                        serial_number=device.get("serialNumber", ""),
                        contract_id=contract_id,
                        abon_id=abon_id,
                        meter_reading=device.get("meterReading", 0),
                        date_reading=device.get("dateMeterReading", ""),
                        verification_date=device.get("dateStateVerification", ""),
                        unit=device.get("unit", "кВт*ч"),
                        can_enter=device.get("canEnterMeterReadings", False),
                        device_number=device.get("phase", 1),
                        service_name=prod_name,
                        debt_amount=debt_amount,
                        company=company,
                    )
                    contracts.append(meter)

            account = NarodAccount(
                account_id=account_id,
                address=address,
                contracts=contracts,
            )
            accounts.append(account)

        return accounts

    def submit_reading(self, contract_id: str, device_number: int, value: int) -> dict:
        """
        Передача показания счётчика.

        Args:
            contract_id: ID договора (contractId)
            device_number: Номер устройства (phase/number)
            value: Новое показание

        Returns:
            dict с результатом (Error, ErrorText или success)
        """
        if not self.authenticated:
            self.logger.warning("Энергосбыт: отмена отправки (не авторизован)")
            return {"Error": True, "ErrorText": "Не авторизован"}

        self.logger.info(f"Энергосбыт: отправка показания {value} (contract={contract_id}, device={device_number})")

        # Получаем свежий CSRF токен со страницы ввода показаний
        page_url = f"{self.BASE_URL}/debts/enter-meter-readings/"
        self.logger.info(f"Энергосбыт: получение CSRF токена с {page_url}?contractId={contract_id}")

        page_response = self.client.get(
            page_url,
            params={"contractId": contract_id},
            headers={"X-Requested-With": "XMLHttpRequest"}
        )
        self.logger.info(f"Энергосбыт: страница ввода статус={page_response.status_code}, размер={len(page_response.text)}")

        # Извлекаем CSRF токен из ответа
        fresh_csrf_token = self.csrf_token
        if page_response.status_code == 200:
            # Пробуем найти токен в HTML
            soup = BeautifulSoup(page_response.text, "lxml")
            csrf_meta = soup.find("meta", {"name": "csrf-token"})
            if csrf_meta:
                fresh_csrf_token = str(csrf_meta.get("content", ""))
                self.logger.info(f"Энергосбыт: CSRF токен из meta-тега")
            else:
                # Или из cookie
                csrf_cookie = self.client.cookies.get("_csrf-lk")
                if csrf_cookie:
                    match = re.search(r's:32:"([^"]+)"', csrf_cookie)
                    if match:
                        fresh_csrf_token = match.group(1)
                        self.logger.info(f"Энергосбыт: CSRF токен из cookie")

        self.logger.info(f"Энергосбыт: CSRF токен = {fresh_csrf_token[:30] if fresh_csrf_token else 'None'}...")

        headers = {
            "X-CSRF-Token": fresh_csrf_token or "",
            "X-Requested-With": "XMLHttpRequest",
            "Origin": self.BASE_URL,
            "Referer": f"{self.BASE_URL}/",
        }

        url = f"{self.BASE_URL}/debts/enter-meter-readings/"
        
        # Шаг 1: Расчёт (предпросмотр) с calculate=1
        files_calculate = {
            "calculate": (None, "1"),
            f"EnterMeterReadings[readings][{device_number}]": (None, str(value)),
        }
        
        self.logger.info(f"Энергосбыт: шаг 1 - расчёт (calculate=1)")
        calc_response = self.client.post(
            url,
            params={"contractId": contract_id},
            files=files_calculate,
            headers=headers,
        )
        
        self.logger.info(f"Энергосбыт: расчёт статус={calc_response.status_code}")
        self.logger.info(f"Энергосбыт: расчёт ответ: {calc_response.text[:500]}")
        
        if calc_response.status_code != 200:
            return {"Error": True, "ErrorText": f"Ошибка расчёта: HTTP {calc_response.status_code}"}
        
        # Шаг 2: Реальная передача показания (БЕЗ calculate)
        files_submit = {
            "remember": (None, "1"),
            f"EnterMeterReadings[readings][{device_number}]": (None, str(value)),
        }
        
        self.logger.info(f"Энергосбыт: шаг 2 - передача показания (без calculate)")
        response = self.client.post(
            url,
            params={"contractId": contract_id},
            files=files_submit,
            headers=headers,
        )

        self.logger.info(f"Энергосбыт: ответ статус={response.status_code}")
        self.logger.info(f"Энергосбыт: тело ответа: {response.text[:1000]}")

        if response.status_code != 200:
            self.logger.error(f"Энергосбыт: HTTP ошибка {response.status_code}")
            # Пробуем распарсить как JSON
            try:
                result = response.json()
                error_text = result.get("ErrorText", result.get("error", str(result)))
                return {"Error": True, "ErrorText": f"HTTP {response.status_code}: {error_text}"}
            except Exception:
                return {"Error": True, "ErrorText": f"HTTP {response.status_code}: {response.text[:200]}"}

        try:
            result = response.json()
            if result.get("Error"):
                self.logger.error(f"Энергосбыт: ошибка - {result.get('ErrorText', 'неизвестная')}")
            else:
                self.logger.info(f"Энергосбыт: показание успешно передано")
            return result
        except json.JSONDecodeError:
            self.logger.error(f"Энергосбыт: не удалось распарсить JSON ответ")
            return {"Error": True, "ErrorText": f"Неверный формат ответа: {response.text[:200]}"}

    def logout(self) -> None:
        """Выход из системы."""
        if self.authenticated:
            self.client.post(
                f"{self.BASE_URL}/logout/",
                headers={"X-CSRF-Token": self.csrf_token or ""},
            )
            self.authenticated = False

    def close(self) -> None:
        """Закрытие соединения."""
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


def print_narod_accounts(accounts: list[NarodAccount]) -> None:
    """Вывод информации о лицевых счетах и счётчиках."""
    if not accounts:
        print("Лицевые счета не найдены")
        return

    for account in accounts:
        print("\n" + "=" * 80)
        print(f"Лицевой счёт: {account.account_id}")
        print(f"Адрес: {account.address}")
        print("-" * 80)

        for meter in account.contracts:
            company_str = f" ({meter.company})" if meter.company else ""
            print(f"  Прибор: {meter.serial_number}")
            print(f"  Организация: {meter.service_name}{company_str}")
            print(f"  Последнее показание: {meter.meter_reading} {meter.unit} (от {meter.date_reading})")
            print(f"  Дата поверки: {meter.verification_date}")
            print(f"  Задолженность: {meter.debt_amount:.2f} руб.")
            print(f"  Можно передать показания: {'Да' if meter.can_enter else 'Нет'}")
            print("-" * 80)


def find_meter_by_serial(accounts: list[NarodAccount], serial: str) -> Optional[NarodMeter]:
    """Поиск счётчика по серийному номеру."""
    for account in accounts:
        for meter in account.contracts:
            if meter.serial_number.lower() == serial.lower():
                return meter
    return None


if __name__ == "__main__":
    print("Модуль клиента Новосибирскэнергосбыт. Используйте как библиотеку.")
