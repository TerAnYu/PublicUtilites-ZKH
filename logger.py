"""
Модуль логирования для ЖКХ приложения.
Поддерживает обычный и debug режимы.
"""

import logging
import os
import sys
from pathlib import Path
from datetime import datetime


def get_log_dir() -> Path:
    """Получить директорию для логов (рядом с exe или скриптом)."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    else:
        return Path(__file__).parent


def setup_logger(name: str = "zhkh", debug: bool = False) -> logging.Logger:
    """
    Настройка логгера.
    
    Args:
        name: Имя логгера
        debug: Если True, записывает всё включая чувствительные данные
    
    Returns:
        Настроенный логгер
    """
    logger = logging.getLogger(name)
    
    # Если уже настроен, не настраиваем повторно
    if logger.handlers:
        return logger
    
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    
    # Формат для обычного лога (без чувствительных данных)
    normal_formatter = logging.Formatter(
        '%(asctime)s [%(levelname)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Формат для debug лога (со всеми данными)
    debug_formatter = logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Обычный лог (всегда)
    log_dir = get_log_dir()
    normal_handler = logging.FileHandler(
        log_dir / "zhkh.log",
        encoding='utf-8'
    )
    normal_handler.setLevel(logging.INFO)
    normal_handler.setFormatter(normal_formatter)
    logger.addHandler(normal_handler)
    
    # Debug лог (только если debug=True)
    if debug:
        debug_handler = logging.FileHandler(
            log_dir / "zhkh_debug.log",
            encoding='utf-8'
        )
        debug_handler.setLevel(logging.DEBUG)
        debug_handler.setFormatter(debug_formatter)
        logger.addHandler(debug_handler)
    
    # Консольный вывод
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG if debug else logging.INFO)
    console_handler.setFormatter(normal_formatter)
    # Для Windows консоли - безопасно оборачиваем stream
    try:
        import io
        import sys
        if hasattr(sys.stdout, 'buffer') and sys.stdout.buffer is not None:
            console_handler.stream = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    except Exception:
        pass  # Используем стандартный stream
    logger.addHandler(console_handler)
    
    return logger


def log_sensitive(logger: logging.Logger, message: str, *args):
    """Запись чувствительных данных (только в debug лог)."""
    logger.debug(f"[SENSITIVE] {message}", *args)


def log_request(logger: logging.Logger, method: str, url: str, data: dict = None):
    """Запись HTTP запроса."""
    logger.info(f"HTTP {method} {url}")
    if data:
        logger.debug(f"Request data: {data}")


def log_response(logger: logging.Logger, status_code: int, text: str = None):
    """Запись HTTP ответа."""
    logger.info(f"Response: {status_code}")
    if text:
        logger.debug(f"Response body: {text[:500]}...")


# Глобальный логгер
_logger = None


def get_logger(debug: bool = None) -> logging.Logger:
    """Получить глобальный логгер."""
    global _logger
    if _logger is None:
        # Проверяем переменную окружения для debug режима
        if debug is None:
            debug = os.getenv("ZHKH_DEBUG", "").lower() in ("1", "true", "yes")
        _logger = setup_logger("zhkh", debug=debug)
    return _logger
