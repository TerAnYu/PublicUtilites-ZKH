"""
Скрипт для сборки exe-файла из Python проекта.
Использует PyInstaller для создания standalone приложения.

Запуск:
    python build_exe.py          # Собрать GUI версию
    python build_exe.py --cli    # Собрать CLI версию
    python build_exe.py --all    # Собрать обе версии
"""

import os
import sys
import subprocess
import shutil
from pathlib import Path


def clean_build():
    """Очистка предыдущих сборок."""
    dirs_to_remove = ["build", "dist", "__pycache__"]
    
    for d in dirs_to_remove:
        path = Path(d)
        if path.exists():
            try:
                shutil.rmtree(path)
                print(f"Удалена директория: {d}")
            except PermissionError:
                print(f"Предупреждение: не удалось удалить {d} (файл занят)")
    
    for pattern in ["*.spec"]:
        for path in Path(".").glob(pattern):
            try:
                path.unlink()
                print(f"Удалён файл: {path}")
            except PermissionError:
                print(f"Предупреждение: не удалось удалить {path} (файл занят)")


def build_gui():
    """Сборка GUI версии."""
    print("\n" + "="*60)
    print("Сборка GUI версии (zhkh_meters_gui.exe)")
    print("="*60)
    
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",           # Один файл
        "--windowed",          # Без консоли (GUI приложение)
        "--name", "zhkh_meters_gui",
        "--hidden-import", "lxml.etree",
        "--hidden-import", "lxml._elementpath",
        "--hidden-import", "logger",
        "main_gui.py"
    ]
    
    result = subprocess.run(cmd, capture_output=False)
    
    if result.returncode == 0:
        print("\n✓ GUI версия успешно собрана!")
        print("  Файл: dist/zhkh_meters_gui.exe")
    else:
        print("\n✗ Ошибка при сборке GUI версии")
    
    return result.returncode == 0


def build_cli():
    """Сборка CLI версии."""
    print("\n" + "="*60)
    print("Сборка CLI версии (zhkh_meters_cli.exe)")
    print("="*60)
    
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",           # Один файл
        "--console",           # С консолью (CLI приложение)
        "--name", "zhkh_meters_cli",
        "--hidden-import", "lxml.etree",
        "--hidden-import", "lxml._elementpath",
        "--hidden-import", "logger",
        "main_cli.py"
    ]
    
    result = subprocess.run(cmd, capture_output=False)
    
    if result.returncode == 0:
        print("\n✓ CLI версия успешно собрана!")
        print("  Файл: dist/zhkh_meters_cli.exe")
    else:
        print("\n✗ Ошибка при сборке CLI версии")
    
    return result.returncode == 0


def copy_env_example():
    """Копирование .env.example в dist (только если .env ещё нет)."""
    import shutil
    
    env_dst = Path("dist/.env")
    env_example_dst = Path("dist/.env.example")
    
    # Если .env уже существует в dist, ничего не копируем
    if env_dst.exists():
        print("\n✓ .env уже существует в dist/ — пропускаем копирование")
        return
    
    # Копируем .env.example
    src = Path(".env.example")
    if src.exists():
        shutil.copy(src, env_example_dst)
        print("\n✓ Скопирован .env.example в dist/")

    # Создаём пустой .env
    env_dst.write_text("# Скопируйте содержимое из .env.example и заполните реальные данные\n", encoding="utf-8")
    print("✓ Создан пустой .env в dist/")


def create_readme_for_exe():
    """Создание README для exe файлов."""
    readme_content = """# ЖКХ - Передача показаний (EXE версия)

## Файлы

- `zhkh_meters_gui.exe` - GUI версия (графический интерфейс)
- `zhkh_meters_cli.exe` - CLI версия (командная строка)

## Настройка

1. Создайте файл `.env` рядом с exe файлом:

```env
# Учётная запись 0
JF54.EMAIL.0=email@example.com
JF54.PASSWORD.0=password
JF54.BASE_URL.0=https://uk-sibiryak.jf54.ru
JF54.HOT_METER_SERIAL.0=серийник_гвс
JF54.COLD_METER_SERIAL.0=серийник_хв
JF54.HOT_WATER_KEYWORDS.0=ГВС,горяч
JF54.COLD_WATER_KEYWORDS.0=Хол.вода
NSKES_LOGIN.0=login
NSKES_PASSWORD.0=password
NSKES_METER_SERIAL.0=серийник_электричество
```

2. Запустите exe файл

## GUI версия

Просто запустите `zhkh_meters_gui.exe`

## CLI версия

```cmd
# Показать учётные записи
zhkh_meters_cli.exe --list

# Передать показания (все сервисы)
zhkh_meters_cli.exe --account 0 --hot 805 --cold 129 --electric 108300

# Только Водоканал
zhkh_meters_cli.exe --account 0 --service jf54 --hot 805 --cold 129

# Только Энергосбыт
zhkh_meters_cli.exe --account 0 --service nskes --electric 108300

# Сухой прогон (без отправки)
zhkh_meters_cli.exe --account 0 --hot 805 --dry-run
```

## Примечания

- EXE файлы содержат все необходимые библиотеки
- При первом запуске может потребоваться время на распаковку
- Файл `.env` должен находиться в той же директории, что и exe
"""
    
    with open("dist/README.md", "w", encoding="utf-8") as f:
        f.write(readme_content)
    
    print("\n✓ Создан dist/README.md")


def main():
    """Главная функция."""
    print("="*60)
    print("Сборка ЖКХ приложения в EXE")
    print("="*60)
    
    # Проверка аргументов
    build_gui_flag = "--cli" not in sys.argv or "--all" in sys.argv
    build_cli_flag = "--cli" in sys.argv or "--all" in sys.argv
    
    # Очистка
    print("\nОчистка предыдущих сборок...")
    clean_build()
    
    # Создание директории dist
    os.makedirs("dist", exist_ok=True)
    
    # Сборка
    success = True
    
    if build_gui_flag:
        if not build_gui():
            success = False
    
    if build_cli_flag:
        if not build_cli():
            success = False
    
    if success:
        copy_env_example()
        create_readme_for_exe()
        print("\n" + "="*60)
        print("✓ Сборка завершена успешно!")
        print("="*60)
        print("\nФайлы в директории dist/:")
        for f in os.listdir("dist"):
            size = os.path.getsize(f"dist/{f}")
            print(f"  {f} ({size / 1024 / 1024:.1f} MB)")
    else:
        print("\n" + "="*60)
        print("✗ Сборка завершена с ошибками")
        print("="*60)
        sys.exit(1)


if __name__ == "__main__":
    main()
