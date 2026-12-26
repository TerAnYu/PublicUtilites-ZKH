"""
CLI-клиент для личных кабинетов ЖКХ с поддержкой нескольких учётных записей.
Поддерживает два сервиса:
  - jf54: УК Октябрьская (octyabrskaya.jf54.ru) - вода
  - nskes: Новосибирскэнергосбыт (narod.nskes.ru) - электричество

Использование:
    # Показать все учётные записи
    python main_cli.py --list

    # УК Октябрьская - показать счётчики (первая учётная запись)
    python main_cli.py --service jf54 --account 0 --show-only

    # УК Октябрьская - передать показания по ключевым словам
    python main_cli.py --service jf54 --account 0 --hot 800 --cold 130

    # УК Октябрьская - передать показания по серийным номерам
    python main_cli.py --service jf54 --account 0 --hot-serial 12345678-90 --hot-value 800

    # Новосибирскэнергосбыт - передать показание
    python main_cli.py --service nskes --account 0 --electric 108277

    # Передать для всех учётных записей
    python main_cli.py --all-accounts --hot 800 --cold 130 --electric 108300

    # Dry-run
    python main_cli.py --service jf54 --account 0 --hot 800 --dry-run
"""

import argparse
import sys
from pathlib import Path

from config import load_all_accounts, AccountConfig
from uk_zhkh import UKZhkhClient, find_meter_by_keywords, find_meter_by_serial, print_meters_table, print_account_info, Meter
from nskes_client import NarodClient, NarodMeter, print_narod_accounts, find_meter_by_serial as nskes_find_by_serial


def find_cold_water_meter(meters: list[Meter], keywords: list[str], hot_keywords: list[str]) -> Meter | None:
    """Поиск счётчика холодной воды (исключая ГВС)."""
    for meter in meters:
        service_lower = meter.service.lower()
        is_hot = any(kw.lower() in service_lower for kw in hot_keywords)
        if is_hot:
            continue
        for keyword in keywords:
            if keyword.lower() in service_lower:
                return meter
    return None


def parse_args():
    """Разбор аргументов командной строки."""
    parser = argparse.ArgumentParser(
        description="CLI-клиент для личных кабинетов ЖКХ",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Выбор учётной записи
    parser.add_argument("--list", "-l", action="store_true", help="Показать все учётные записи")
    parser.add_argument("--account", "-a", type=int, default=0, help="Индекс учётной записи (по умолчанию 0)")

    # Учётные данные (переопределяют .env)
    parser.add_argument("--jf54-email", help="Email для Водоканал (переопределяет .env)")
    parser.add_argument("--jf54-password", help="Пароль для Водоканал (переопределяет .env)")
    parser.add_argument("--nskes-login", help="Логин для Энергосбыт (переопределяет .env)")
    parser.add_argument("--nskes-password", help="Пароль для Энергосбыт (переопределяет .env)")

    # Выбор сервиса
    parser.add_argument("--service", "-s", choices=["jf54", "nskes"], help="Сервис: jf54 (УК) или nskes (НСК)")

    # УК Октябрьская - по ключевым словам
    parser.add_argument("--hot", "-H", type=float, help="Показание горячей воды (поиск по ключевым словам)")
    parser.add_argument("--cold", "-C", type=float, help="Показание холодной воды (поиск по ключевым словам)")

    # УК Октябрьская - по серийным номерам
    parser.add_argument("--hot-serial", help="Серийный номер счётчика ГВС")
    parser.add_argument("--hot-value", type=float, help="Показание для счётчика ГВС")
    parser.add_argument("--cold-serial", help="Серийный номер счётчика ХВ")
    parser.add_argument("--cold-value", type=float, help="Показание для счётчика ХВ")

    # Новосибирскэнергосбыт
    parser.add_argument("--electric", "-E", type=int, help="Показание электроэнергии (кВт*ч)")

    # Общие
    parser.add_argument("--dry-run", "-n", action="store_true", help="Показать изменения без отправки")
    parser.add_argument("--show-only", action="store_true", help="Только показать счётчики")

    return parser.parse_args()


def list_accounts():
    """Вывод списка учётных записей."""
    accounts = load_all_accounts()
    if not accounts:
        print("Учётные записи не найдены в .env файле")
        return

    print(f"\nНайдено {len(accounts)} учётных записей:\n")
    for acc in accounts:
        print(f"  [{acc.index}] {acc.display_name}")
        if acc.has_jf54:
            print(f"      УК: {acc.jf54_email}")
            if acc.jf54_hot_meter_serial:
                print(f"      ГВС серийник: {acc.jf54_hot_meter_serial}")
            if acc.jf54_cold_meter_serial:
                print(f"      ХВ серийник: {acc.jf54_cold_meter_serial}")
        if acc.has_nskes:
            print(f"      НСК: {acc.nskes_login} (счётчик: {acc.nskes_meter_serial})")
        print()


def handle_jf54_service(account: AccountConfig, args):
    """Обработка сервиса Водоканал (jf54)."""
    # Используем учётные данные из аргументов или из конфигурации
    email = args.jf54_email or account.jf54_email
    password = args.jf54_password or account.jf54_password
    
    if not email or not password:
        print(f"Учётная запись {account.index} не имеет данных Водоканал")
        return

    print(f"Подключение к Водоканал ({account.jf54_base_url})...")

    with UKZhkhClient(account.jf54_base_url) as client:
        if not client.login(email, password):
            print("Ошибка авторизации в Водоканал")
            return

        print("Авторизация успешна!")

        info = client.get_account_info()
        if info:
            print_account_info(info)

        meters = client.get_meters()
        if not meters:
            print("Счётчики не найдены")
            return

        print_meters_table(meters)

        if args.show_only:
            return

        readings = {}

        # Обработка по серийным номерам (приоритет)
        if args.hot_serial and args.hot_value is not None:
            meter = find_meter_by_serial(meters, args.hot_serial)
            if meter:
                readings[meter.meter_id] = args.hot_value
                print(f"ГВС ({meter.serial}): {meter.last_value} -> {args.hot_value}")
            else:
                print(f"Предупреждение: счётчик ГВС с серийником {args.hot_serial} не найден")

        if args.cold_serial and args.cold_value is not None:
            meter = find_meter_by_serial(meters, args.cold_serial)
            if meter:
                readings[meter.meter_id] = args.cold_value
                print(f"ХВ ({meter.serial}): {meter.last_value} -> {args.cold_value}")
            else:
                print(f"Предупреждение: счётчик ХВ с серийником {args.cold_serial} не найден")

        # Обработка по ключевым словам (если не указаны серийники)
        if args.hot is not None and not args.hot_serial:
            meter = find_meter_by_keywords(meters, account.jf54_hot_keywords)
            if meter:
                readings[meter.meter_id] = args.hot
                print(f"ГВС ({meter.service}): {meter.last_value} -> {args.hot}")
            else:
                print("Предупреждение: счётчик горячей воды не найден по ключевым словам")

        if args.cold is not None and not args.cold_serial:
            meter = find_cold_water_meter(meters, account.jf54_cold_keywords, account.jf54_hot_keywords)
            if meter:
                readings[meter.meter_id] = args.cold
                print(f"ХВ ({meter.service}): {meter.last_value} -> {args.cold}")
            else:
                print("Предупреждение: счётчик холодной воды не найден по ключевым словам")

        if not readings:
            print("Нет новых показаний для передачи")
            return

        if args.dry_run:
            print("\n[DRY RUN] Будут переданы следующие показания:")
            for meter_id, value in readings.items():
                meter = next((m for m in meters if m.meter_id == meter_id), None)
                if meter:
                    print(f"  {meter.service} ({meter.serial}): {meter.last_value} -> {value}")
            print("[DRY RUN] Данные НЕ отправлены")
        else:
            print("\nОтправка показаний...")
            if client.submit_readings(readings):
                print("Показания успешно переданы!")
            else:
                print("Ошибка при передаче показаний")


def handle_nskes_service(account: AccountConfig, args):
    """Обработка сервиса Энергосбыт (nskes)."""
    # Используем учётные данные из аргументов или из конфигурации
    login = args.nskes_login or account.nskes_login
    password = args.nskes_password or account.nskes_password
    
    if not login or not password:
        print(f"Учётная запись {account.index} не имеет данных Энергосбыт")
        return

    print("Подключение к Энергосбыт...")

    with NarodClient() as client:
        if not client.login(login, password):
            print("Ошибка авторизации в Энергосбыт")
            return

        print("Авторизация успешна!")

        accounts = client.get_accounts()
        if not accounts:
            print("Лицевые счета не найдены")
            return

        print_narod_accounts(accounts)

        if args.show_only:
            return

        if args.electric is not None:
            # Поиск по серийнику из конфигурации
            meter = nskes_find_by_serial(accounts, account.nskes_meter_serial)
            if not meter:
                # Берём первый доступный
                for acc in accounts:
                    for m in acc.contracts:
                        if m.can_enter:
                            meter = m
                            break
                    if meter:
                        break

            if meter:
                print(f"\nПередача показания для счётчика {meter.serial_number}:")
                print(f"  Последнее: {meter.meter_reading} {meter.unit}")
                print(f"  Новое: {args.electric} {meter.unit}")

                if args.dry_run:
                    print("\n[DRY RUN] Данные НЕ отправлены")
                else:
                    result = client.submit_reading(meter.contract_id, meter.device_number, args.electric)
                    if result.get("Error"):
                        print(f"\nОшибка: {result.get('ErrorText', 'Неизвестная ошибка')}")
                    else:
                        print("\nПоказание успешно передано!")
            else:
                print("Предупреждение: счётчик электроэнергии не найден")
        else:
            print("Нет новых показаний для передачи")


def main():
    args = parse_args()

    if args.list:
        list_accounts()
        return

    accounts = load_all_accounts()
    if not accounts:
        print("Учётные записи не найдены. Заполните .env файл.")
        sys.exit(1)

    # Всегда работаем с конкретной учётной записью
    if args.account >= len(accounts):
        print(f"Учётная запись {args.account} не найдена. Всего записей: {len(accounts)}")
        sys.exit(1)

    account = accounts[args.account]
    print(f"Учётная запись {account.index}: {account.display_name}\n")

    if args.service == "jf54":
        handle_jf54_service(account, args)
    elif args.service == "nskes":
        handle_nskes_service(account, args)
    else:
        # Оба сервиса
        if account.has_jf54:
            handle_jf54_service(account, args)
        if account.has_nskes:
            handle_nskes_service(account, args)


if __name__ == "__main__":
    main()
