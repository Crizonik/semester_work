import hashlib
import random


def main():
    filename = "breached_hashes.txt"
    num_random = 100_000

    print(f"🛠 Генерация {filename} ({num_random} записей + тестовые пароли)...")

    with open(filename, "w", encoding="utf-8") as f:
        # 1. Добавляем известные пароли для проверки
        known_passwords = ["12345", "password", "123456", "qwerty", "admin"]
        for pwd in known_passwords:
            sha1_hash = hashlib.sha1(pwd.encode('utf-8')).hexdigest().upper()
            count = random.randint(5000, 50000)  # Высокая популярность
            f.write(f"{sha1_hash}:{count}\n")
            print(f"   + Added known: {pwd} -> {sha1_hash[:5]}...")

        # 2. Генерируем случайные хеши для нагрузки
        for i in range(num_random):
            # Симулируем разные пароли
            pwd = f"user_{i}_random_salt_{random.getrandbits(128)}"
            sha1_hash = hashlib.sha1(pwd.encode('utf-8')).hexdigest().upper()
            count = random.randint(1, 100)
            f.write(f"{sha1_hash}:{count}\n")

    print(f"Готово! Файл {filename} создан.")


if __name__ == "__main__":
    main()