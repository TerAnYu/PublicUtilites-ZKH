"""
GUI-клиент для личных кабинетов ЖКХ с поддержкой нескольких учётных записей.
Каждая учётная запись отображается на отдельной вкладке.

Для включения debug лога установите переменную окружения:
    set ZHKH_DEBUG=1
или запустите:
    ZHKH_DEBUG=1 python main_gui.py
"""

import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
import threading

from config import load_all_accounts, AccountConfig
from uk_zhkh import UKZhkhClient, Meter, AccountInfo, find_meter_by_keywords, find_meter_by_serial
from nskes_client import NarodClient, NarodMeter
from logger import get_logger


class AccountTab:
    """Вкладка для одной учётной записи."""

    def __init__(self, parent: ttk.Notebook, account: AccountConfig, app):
        self.logger = get_logger()
        self.logger.info(f"Создание вкладки для аккаунта {account.index}")
        
        self.account = account
        self.app = app

        # Клиенты
        self.uk_client: UKZhkhClient | None = None
        self.nskes_client: NarodClient | None = None

        # Данные
        self.uk_meters: list[Meter] = []
        self.nskes_meters: list[NarodMeter] = []
        self.uk_account_info: AccountInfo | None = None
        self.nskes_account_id: str = ""
        self.nskes_address: str = ""
        self.nskes_debt: float = 0

        # Поля ввода
        self.entry_vars: dict[str, dict] = {}

        # Создание вкладки
        self.logger.info(f"Создание frame для аккаунта {account.index}")
        self.frame = ttk.Frame(parent)
        parent.add(self.frame, text=f"Аккаунт {account.index}")

        self.logger.info(f"Создание виджетов для аккаунта {account.index}")
        self._create_widgets()
        
        self.logger.info(f"Запуск подключения для аккаунта {account.index}")
        self._connect()
        
        self.logger.info(f"Вкладка для аккаунта {account.index} создана")

    def _create_widgets(self):
        """Создание виджетов вкладки."""
        main_frame = ttk.Frame(self.frame, padding="10")
        main_frame.pack(fill="both", expand=True)

        # Информация о лицевых счетах
        info_frame = ttk.LabelFrame(main_frame, text="Информация о лицевых счетах", padding="10")
        info_frame.pack(fill="x", pady=(0, 10))

        # Водоканал (УК)
        if self.account.has_jf54:
            uk_frame = ttk.Frame(info_frame)
            uk_frame.pack(fill="x", pady=(0, 5))
            ttk.Label(uk_frame, text="Водоканал:", font=("Arial", 10, "bold")).pack(side="left")
            self.uk_info_label = ttk.Label(uk_frame, text="Подключение...", font=("Arial", 10))
            self.uk_info_label.pack(side="left", padx=(10, 0))

        # Энергосбыт
        if self.account.has_nskes:
            nskes_frame = ttk.Frame(info_frame)
            nskes_frame.pack(fill="x")
            ttk.Label(nskes_frame, text="Энергосбыт:", font=("Arial", 10, "bold")).pack(side="left")
            self.nskes_info_label = ttk.Label(nskes_frame, text="Подключение...", font=("Arial", 10))
            self.nskes_info_label.pack(side="left", padx=(10, 0))

        # Таблица счётчиков
        meters_frame = ttk.LabelFrame(main_frame, text="Счётчики (введите показания)", padding="10")
        meters_frame.pack(fill="both", expand=True, pady=(0, 10))

        # Canvas с прокруткой
        canvas_frame = ttk.Frame(meters_frame)
        canvas_frame.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(canvas_frame)
        scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.canvas.yview)
        
        self.meters_container = ttk.Frame(self.canvas)
        self.meters_container.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )

        self.canvas.create_window((0, 0), window=self.meters_container, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Заголовки
        headers = ["Сервис", "Услуга", "Серийный номер", "Последнее", "Новое"]
        widths = [100, 180, 100, 120, 120]
        
        for col, (header, width) in enumerate(zip(headers, widths)):
            lbl = ttk.Label(self.meters_container, text=header, font=("Arial", 10, "bold"),
                            relief="ridge", anchor="center", width=width // 7)
            lbl.grid(row=0, column=col, sticky="nsew", padx=1, pady=(0, 2))
            self.meters_container.columnconfigure(col, weight=1 if col in [1, 2] else 0)

        # Кнопки
        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(fill="x")

        self.submit_this_btn = ttk.Button(btn_frame, text="Передать показания этой учётной записи", 
                                          command=self._submit_this_account)
        self.submit_this_btn.pack(side="right", padx=(5, 0))

        self.refresh_btn = ttk.Button(btn_frame, text="Обновить", command=self._refresh)
        self.refresh_btn.pack(side="right", padx=(5, 0))

    def _connect(self):
        """Подключение к сервисам."""
        threading.Thread(target=self._do_connect, daemon=True).start()

    def _do_connect(self):
        """Выполнение подключения."""
        # УК Октябрьская
        if self.account.has_jf54:
            try:
                self.uk_client = UKZhkhClient(self.account.jf54_base_url)
                if self.uk_client.login(self.account.jf54_email, self.account.jf54_password):
                    self.uk_account_info = self.uk_client.get_account_info()
                    self.uk_meters = self.uk_client.get_meters()
                    self.app.root.after(0, self._update_ui)
                    self.app.root.after(0, lambda: self.app.status_var.set(f"Аккаунт {self.account.index}: УК подключено"))
                else:
                    self.app.root.after(0, lambda: self.app.status_var.set(f"Аккаунт {self.account.index}: УК ошибка авторизации"))
            except Exception as e:
                self.app.root.after(0, lambda: self.app.status_var.set(f"Аккаунт {self.account.index}: УК ошибка - {e}"))

        # Новосибирскэнергосбыт
        if self.account.has_nskes:
            try:
                self.nskes_client = NarodClient()
                if self.nskes_client.login(self.account.nskes_login, self.account.nskes_password):
                    accounts = self.nskes_client.get_accounts()
                    for acc in accounts:
                        self.nskes_meters.extend(acc.contracts)
                        self.nskes_account_id = acc.account_id
                        self.nskes_address = acc.address
                        if acc.contracts:
                            self.nskes_debt = acc.contracts[0].debt_amount
                    self.app.root.after(0, self._update_ui)
                    self.app.root.after(0, lambda: self.app.status_var.set(f"Аккаунт {self.account.index}: оба сервиса подключены"))
                else:
                    self.app.root.after(0, lambda: self.app.status_var.set(f"Аккаунт {self.account.index}: НСК ошибка авторизации"))
            except Exception as e:
                self.app.root.after(0, lambda: self.app.status_var.set(f"Аккаунт {self.account.index}: НСК ошибка - {e}"))

    def _update_ui(self):
        """Обновление интерфейса."""
        # Информация о счетах
        if self.account.has_jf54 and self.uk_account_info:
            org_name = self.uk_account_info.organization if self.uk_account_info.organization else "Водоканал"
            self.uk_info_label.config(
                text=f"{org_name} | ЛС {self.uk_account_info.number}, {self.uk_account_info.address}, {self.uk_account_info.debt}"
            )
        
        if self.account.has_nskes and self.nskes_account_id:
            nskes_company = self.nskes_meters[0].company if self.nskes_meters and self.nskes_meters[0].company else "Энергосбыт"
            self.nskes_info_label.config(
                text=f"{nskes_company} | ЛС {self.nskes_account_id}, {self.nskes_address}, {self.nskes_debt:.2f} руб."
            )

        # Очистка старых полей
        for widget in self.meters_container.grid_slaves():
            if int(str(widget.grid_info().get("row", 0))) > 0:
                widget.destroy()
        self.entry_vars.clear()

        row_idx = 1

        # Счётчики УК (Водоканал)
        uk_org_name = self.uk_account_info.organization if self.uk_account_info and self.uk_account_info.organization else "Водоканал"
        for meter in self.uk_meters:
            ttk.Label(self.meters_container, text=uk_org_name, anchor="w").grid(
                row=row_idx, column=0, sticky="nsew", padx=2, pady=2)
            ttk.Label(self.meters_container, text=meter.service, anchor="w").grid(
                row=row_idx, column=1, sticky="nsew", padx=2, pady=2)
            ttk.Label(self.meters_container, text=meter.serial, anchor="center").grid(
                row=row_idx, column=2, sticky="nsew", padx=2, pady=2)
            ttk.Label(self.meters_container, text=f"{meter.last_value:.4f}", anchor="center").grid(
                row=row_idx, column=3, sticky="nsew", padx=2, pady=2)

            entry_var = tk.StringVar()
            entry = ttk.Entry(self.meters_container, textvariable=entry_var, width=15,
                              font=("Arial", 11), justify="center")
            entry.grid(row=row_idx, column=4, sticky="nsew", padx=2, pady=2)
            self.entry_vars[f"uk_{meter.meter_id}"] = {"var": entry_var, "meter": meter, "entry": entry}
            row_idx += 1

        # Счётчики НСК (Энергосбыт)
        for meter in self.nskes_meters:
            nskes_org_name = meter.company if meter.company else "Энергосбыт"
            ttk.Label(self.meters_container, text=nskes_org_name, anchor="w").grid(
                row=row_idx, column=0, sticky="nsew", padx=2, pady=2)
            ttk.Label(self.meters_container, text=meter.service_name, anchor="w").grid(
                row=row_idx, column=1, sticky="nsew", padx=2, pady=2)
            ttk.Label(self.meters_container, text=meter.serial_number, anchor="center").grid(
                row=row_idx, column=2, sticky="nsew", padx=2, pady=2)
            ttk.Label(self.meters_container, text=f"{meter.meter_reading} {meter.unit}", anchor="center").grid(
                row=row_idx, column=3, sticky="nsew", padx=2, pady=2)

            entry_var = tk.StringVar()
            entry = ttk.Entry(self.meters_container, textvariable=entry_var, width=15,
                              font=("Arial", 11), justify="center")
            entry.grid(row=row_idx, column=4, sticky="nsew", padx=2, pady=2)
            self.entry_vars[f"nskes_{meter.contract_id}_{meter.device_number}"] = {"var": entry_var, "meter": meter, "entry": entry}
            row_idx += 1

        # Фокус на первое поле
        if self.entry_vars:
            first_key = next(iter(self.entry_vars))
            self.entry_vars[first_key]["entry"].focus_set()

    def _submit_this_account(self):
        """Отправка показаний этой учётной записи."""
        self.app.submit_account(self)

    def _refresh(self):
        """Обновление данных."""
        self.app.status_var.set(f"Аккаунт {self.account.index}: обновление...")
        threading.Thread(target=self._do_refresh, daemon=True).start()

    def _do_refresh(self):
        """Выполнение обновления."""
        try:
            # Небольшая задержка для обновления данных на сервере
            import time
            time.sleep(0.5)
            
            if self.uk_client and self.uk_client.authenticated:
                self.uk_account_info = self.uk_client.get_account_info()
                self.uk_meters = self.uk_client.get_meters()

            if self.nskes_client and self.nskes_client.authenticated:
                accounts = self.nskes_client.get_accounts()
                self.nskes_meters = []
                for acc in accounts:
                    self.nskes_meters.extend(acc.contracts)
                    self.nskes_account_id = acc.account_id
                    self.nskes_address = acc.address
                    if acc.contracts:
                        self.nskes_debt = acc.contracts[0].debt_amount

            self.app.root.after(0, self._update_ui)
            self.app.root.after(0, lambda: self.app.status_var.set(f"Аккаунт {self.account.index}: обновлено"))
        except Exception as e:
            self.app.root.after(0, lambda: self.app.status_var.set(f"Ошибка обновления: {e}"))

    def get_readings(self) -> tuple[dict, list]:
        """Получить введённые показания."""
        uk_readings = {}
        nskes_readings = []

        for key, data in self.entry_vars.items():
            value_text = data["var"].get().strip()
            if not value_text:
                continue

            meter = data["meter"]

            if key.startswith("uk_"):
                try:
                    new_value = float(value_text.replace(",", "."))
                    uk_readings[meter.meter_id] = new_value
                except ValueError:
                    continue
            elif key.startswith("nskes_"):
                try:
                    new_value = int(value_text)
                    nskes_readings.append((meter, new_value))
                except ValueError:
                    continue

        return uk_readings, nskes_readings

    def close(self):
        """Закрытие клиентов."""
        if self.uk_client:
            try:
                self.uk_client.logout()
                self.uk_client.close()
            except Exception:
                pass
        if self.nskes_client:
            try:
                self.nskes_client.logout()
                self.nskes_client.close()
            except Exception:
                pass


class ZhkhGuiApp:
    """Главное окно приложения с вкладками для каждой учётной записи."""

    def __init__(self, root: tk.Tk):
        self.logger = get_logger()
        self.logger.info("Инициализация ZhkhGuiApp...")
        
        self.root = root
        self.root.title("Личный кабинет ЖКХ - Несколько учётных записей")
        self.root.geometry("1050x700")
        self.root.minsize(950, 600)

        self.logger.info("Загрузка учётных записей...")
        self.accounts = load_all_accounts()
        self.logger.info(f"Загружено {len(self.accounts)} учётных записей")
        
        self.tabs: list[AccountTab] = []

        self.logger.info("Создание виджетов...")
        self._create_widgets()
        self.status_var.set(f"Загружено {len(self.accounts)} учётных записей")
        self.logger.info("Инициализация завершена")

    def _create_widgets(self):
        """Создание виджетов."""
        # Notebook (вкладки)
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)

        # Создаём вкладки для каждой учётной записи
        for account in self.accounts:
            tab = AccountTab(self.notebook, account, self)
            self.tabs.append(tab)

        # Кнопка "Передать все показания" (для всех учётных записей)
        btn_frame = ttk.Frame(self.root)
        btn_frame.pack(fill="x", padx=10, pady=(0, 10))

        self.submit_all_btn = ttk.Button(btn_frame, text="ПЕРЕДАТЬ ВСЕ ПОКАЗАНИЯ (все учётные записи)",
                                         command=self._submit_all_accounts)
        self.submit_all_btn.pack(side="right", padx=(5, 0))

        # Статус-бар
        self.status_var = tk.StringVar(value="Готово")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief="sunken", anchor="w")
        status_bar.pack(fill="x", side="bottom", padx=10, pady=(0, 10))

    def submit_account(self, tab: AccountTab):
        """Отправка показаний для одной учётной записи."""
        logger = get_logger()
        logger.info(f"=== Начало отправки для аккаунта {tab.account.index} ===")
        
        uk_readings, nskes_readings = tab.get_readings()
        logger.info(f"Показания УК: {uk_readings}")
        logger.info(f"Показания НСК: {[(m.serial_number, v) for m, v in nskes_readings]}")

        if not uk_readings and not nskes_readings:
            messagebox.showinfo("Информация", "Нет заполненных показаний для передачи.")
            return

        # Формируем текст подтверждения
        confirm_text = f"Передать показания для аккаунта {tab.account.index}?\n\n"
        for meter in tab.uk_meters:
            if meter.meter_id in uk_readings:
                confirm_text += f"  УК: {meter.service} ({meter.serial}): {meter.last_value} → {uk_readings[meter.meter_id]}\n"
        for meter, value in nskes_readings:
            confirm_text += f"  НСК: {meter.service_name} ({meter.serial_number}): {meter.meter_reading} → {value}\n"

        if not messagebox.askyesno("Подтверждение", confirm_text):
            logger.info("Отправка отменена пользователем")
            return

        self.status_var.set(f"Аккаунт {tab.account.index}: отправка...")
        tab.submit_this_btn.config(state="disabled")

        def do_submit():
            success = []
            errors = []

            if uk_readings and tab.uk_client:
                try:
                    logger.info(f"Отправка показаний в Водоканал: {uk_readings}")
                    # Получаем информацию о счётчиках для сообщения
                    meter_info = []
                    for meter in tab.uk_meters:
                        if meter.meter_id in uk_readings:
                            meter_info.append(f"{meter.serial}")
                    meters_str = ", ".join(meter_info) if meter_info else "все счётчики"
                    
                    if tab.uk_client.submit_readings(uk_readings):
                        success.append(f"Водоканал, ЛС {tab.uk_account_info.number if tab.uk_account_info else 'N/A'} ({meters_str}): передано")
                        logger.info("Водоканал: показания переданы успешно")
                    else:
                        errors.append(f"Водоканал, ЛС {tab.uk_account_info.number if tab.uk_account_info else 'N/A'} ({meters_str}): ошибка передачи")
                        logger.error("Водоканал: submit_readings вернул False")
                except Exception as e:
                    errors.append(f"Водоканал, ЛС {tab.uk_account_info.number if tab.uk_account_info else 'N/A'}: {e}")
                    logger.exception(f"Водоканал: исключение при отправке: {e}")

            for meter, value in nskes_readings:
                if tab.nskes_client:
                    try:
                        logger.info(f"Отправка показания в Энергосбыт: {meter.serial_number} = {value}")
                        result = tab.nskes_client.submit_reading(meter.contract_id, meter.device_number, value)
                        logger.debug(f"Энергосбыт: результат = {result}")
                        if result.get("Error"):
                            error_text = result.get('ErrorText', 'ошибка')
                            errors.append(f"Энергосбыт, ЛС {tab.nskes_account_id}, серийный номер: {meter.serial_number}\n{error_text}")
                            logger.error(f"Энергосбыт: ошибка - {error_text}")
                        else:
                            success.append(f"Энергосбыт, ЛС {tab.nskes_account_id}, {meter.serial_number}: передано")
                            logger.info(f"Энергосбыт: {meter.serial_number} передано успешно")
                    except Exception as e:
                        errors.append(f"Энергосбыт, ЛС {tab.nskes_account_id}, серийный номер: {meter.serial_number}\n{e}")
                        logger.exception(f"Энергосбыт: исключение при отправке: {e}")

            result_msg = ""
            if success:
                result_msg += "Успешно:\n" + "\n".join(success) + "\n\n"
            if errors:
                result_msg += "Ошибки:\n" + "\n".join(errors)

            logger.info(f"=== Результат отправки: успешно={len(success)}, ошибок={len(errors)} ===")

            if success:
                # Даём серверу время сохранить данные перед обновлением
                import time
                time.sleep(1)
                self.root.after(0, lambda: messagebox.showinfo("Результат", result_msg))
                self.root.after(0, tab._refresh)
            else:
                self.root.after(0, lambda: messagebox.showerror("Ошибка", result_msg))

            self.root.after(0, lambda: tab.submit_this_btn.config(state="normal"))
            self.root.after(0, lambda: self.status_var.set(f"Аккаунт {tab.account.index}: готово"))

        threading.Thread(target=do_submit, daemon=True).start()

    def _submit_all_accounts(self):
        """Отправка показаний для всех учётных записей."""
        all_readings = []
        for tab in self.tabs:
            uk_readings, nskes_readings = tab.get_readings()
            if uk_readings or nskes_readings:
                all_readings.append((tab, uk_readings, nskes_readings))

        if not all_readings:
            messagebox.showinfo("Информация", "Нет заполненных показаний для передачи.")
            return

        confirm_text = "Передать показания для всех учётных записей?\n\n"
        for tab, uk_readings, nskes_readings in all_readings:
            confirm_text += f"Аккаунт {tab.account.index}:\n"
            for meter in tab.uk_meters:
                if meter.meter_id in uk_readings:
                    confirm_text += f"  УК: {meter.service}: {uk_readings[meter.meter_id]}\n"
            for meter, value in nskes_readings:
                confirm_text += f"  НСК: {meter.serial_number}: {value}\n"
            confirm_text += "\n"

        if not messagebox.askyesno("Подтверждение", confirm_text):
            return

        self.status_var.set("Отправка для всех учётных записей...")
        self.submit_all_btn.config(state="disabled")

        def do_submit_all():
            total_success = 0
            total_errors = 0

            for tab, uk_readings, nskes_readings in all_readings:
                if uk_readings and tab.uk_client:
                    try:
                        if tab.uk_client.submit_readings(uk_readings):
                            total_success += len(uk_readings)
                        else:
                            total_errors += 1
                    except Exception:
                        total_errors += 1

                for meter, value in nskes_readings:
                    if tab.nskes_client:
                        try:
                            result = tab.nskes_client.submit_reading(meter.contract_id, meter.device_number, value)
                            if not result.get("Error"):
                                total_success += 1
                            else:
                                total_errors += 1
                        except Exception:
                            total_errors += 1

            # Даём серверу время сохранить данные перед обновлением
            import time
            time.sleep(1)
            
            self.root.after(0, lambda: messagebox.showinfo(
                "Результат",
                f"Отправлено успешно: {total_success}\nОшибок: {total_errors}"
            ))
            
            # Обновляем все вкладки
            for tab in all_readings:
                self.root.after(0, tab[0]._refresh)
            
            self.root.after(0, lambda: self.submit_all_btn.config(state="normal"))
            self.root.after(0, lambda: self.status_var.set("Все показания отправлены"))

        threading.Thread(target=do_submit_all, daemon=True).start()

    def on_close(self):
        """Закрытие приложения."""
        for tab in self.tabs:
            tab.close()
        self.root.destroy()


def main():
    logger = get_logger()
    logger.info("=== Запуск GUI приложения ===")
    
    try:
        root = tk.Tk()
        root.title("Личный кабинет ЖКХ - Загрузка...")
        
        # Показываем окно сразу
        root.deiconify()
        root.update()
        
        logger.info("Создание главного окна...")
        app = ZhkhGuiApp(root)
        root.protocol("WM_DELETE_WINDOW", app.on_close)
        
        logger.info("Запуск главного цикла...")
        root.mainloop()
    except Exception as e:
        logger.exception(f"Критическая ошибка: {e}")
        import traceback
        with open("zhkh_error.log", "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
