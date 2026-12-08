# Деплой на бесплатный сервер

> **Основной вариант — Bot-Hosting Free (без карты):** см. [`bot-hosting.md`](bot-hosting.md).
> Oracle Cloud и Termux ниже — альтернативы, если Bot-Hosting не подходит.

Бот работает через long polling: входящие порты не нужны, только исходящий HTTPS.
Поэтому подойдёт любой бесплатный Linux с постоянным диском.

## Вариант 1. Oracle Cloud Always Free (24/7)

Нужна карта только для верификации аккаунта. Деньги не списываются, если не
апгрейдить аккаунт.

1. Зарегистрируйся на https://signup.cloud.oracle.com/.
2. Создай VM: **Ubuntu 24.04**, shape `VM.Standard.E2.1.Micro` (1 ГБ RAM)
   или `VM.Standard.A1.Flex` (1–2 OCPU, 6–12 ГБ RAM).
3. Скачай SSH-ключ, зайди на сервер:

```bash
ssh ubuntu@<IP>
```

4. Установи Docker и git:

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-plugin git
sudo usermod -aG docker $USER
newgrp docker
```

5. Склонируй репозиторий:

```bash
sudo mkdir -p /opt/sundial
sudo chown $USER /opt/sundial
git clone https://github.com/Kukrynitza/sundial-bot.git /opt/sundial
```

> Проверь URL: он должен совпадать с твоим репозиторием.

6. Создай `.env`:

```bash
cd /opt/sundial
nano .env
```

```env
BOT_TOKEN=токен_из_BotFather
OWNER_ID=1837897327
PASS_RW_USE_GOOGLE_PROXY=1
```

7. Запусти:

```bash
docker compose up -d --build
docker compose logs -f
```

8. Обновление:

```bash
cd /opt/sundial
git pull
docker compose up -d --build
```

## Вариант 2. Старый Android + Termux (0 ₽, без карты)

1. Установи Termux из F-Droid.
2. Выполни:

```bash
pkg update && pkg upgrade -y
pkg install -y python git
git clone https://github.com/Kukrynitza/sundial-bot.git
cd sundial-bot
pip install -r requirements.txt
```

3. Создай `.env`:

```bash
nano .env
```

```env
BOT_TOKEN=токен_из_BotFather
OWNER_ID=1837897327
PASS_RW_USE_GOOGLE_PROXY=1
TZ=Europe/Minsk
```

4. Запусти в фоне:

```bash
termux-wake-lock
nohup python -m app.bot > bot.log 2>&1 &
```

5. Отключи оптимизацию батареи для Termux, иначе Android усыпит процесс.
6. Обновление:

```bash
cd sundial-bot
git pull
pkill -f "python -m app.bot"
nohup python -m app.bot > bot.log 2>&1 &
```

## Важно

- **Останови локального бота** перед запуском на сервере. Два polling-инстанса
  с одним токеном дадут `Conflict: terminated by other getUpdates request`.
- SQLite лежит в `./data/bot.db` и переживает перезапуски контейнера.
- Если `pass.rw.by` блокирует IP датацентра, сработает Google-fallback.
- AtlasBus работает с любого IP.
