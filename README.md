<img src="assets/logo.svg" alt="Bazaltix Portal" width="72" height="72">

# Bazaltix Portal

**0.1.0** · [English](#english) · [Roadmap](ROADMAP.md) · [MIT](LICENSE) · `#EAB308`

Личный кабинет для обмена документами и сообщениями между компанией и её клиентами. Один контейнер с SQLite работает самостоятельно. CRM, Docs и Desk подключаются независимо друг от друга.

![Кабинет клиента с тестовыми данными](assets/preview.png)

## Установка на Linux

Нужны Docker с Compose v2 и OpenSSL.

```bash
git clone https://github.com/pvtarget-glitch/Bazaltix-Portal.git
cd Bazaltix-Portal
./setup.sh
```

Откройте [127.0.0.1:8120](http://127.0.0.1:8120). Логин администратора `admin`. Скрипт один раз покажет сгенерированный пароль и сохранит его в `.env`. Не публикуйте этот файл. Для обновления существующей установки используйте `git pull --ff-only && ./setup.sh` после резервного копирования.

## Проверка за несколько минут

1. Нажмите «Пригласить клиента». Укажите имя и уникальный логин, например `anna`. Скопируйте ссылку. Передайте её лично получателю. Автоматической рассылки нет.
2. Для проверки откройте ссылку в приватном окне. Установите пароль от 12 символов. Приглашение действует 24 часа и погашается после успешной активации. Логин виден в профиле. Адрес почты как логин не проверяется.
3. В обычном окне выберите клиента, откройте «Документы», загрузите отчёт и проверьте адресата перед подтверждением. В приватном окне обновите страницу или дождитесь проверки новых событий через 20 секунд.
4. Скачайте файл со стороны клиента и задайте вопрос в «Переписке». Клиент также может загрузить свой файл для компании. Контакт в профиле редактируется обеими сторонами через API и клиентом через интерфейс.
5. Нажмите «Отозвать доступ». Сеансы клиента станут недействительными, его архив останется на сервере. «Новое приглашение» заменяет старую ссылку, отключает старый пароль и позволяет снова войти в тот же кабинет. Перед повторной выдачей проверьте личность получателя.

Кнопка «Объявление для всех» публикует текст для всех нынешних и будущих клиентов. Переписка и документы привязаны к одному клиенту. Лента событий показывает непрочитанные публикации. Отозванная публикация остаётся в истории администратора. Отзыв файла удаляет его содержимое из рабочей таблицы и не затрагивает уже скачанные копии и резервные архивы.

## Интеграции

Сначала запустите Portal автономно. Затем добавьте нужные строки из [.env.example](.env.example) в уже созданный `.env`. Для установки на одном Docker-хосте проверьте имена сетей через `docker network ls`. Подключите только сети работающих приложений.

```dotenv
CRM_NETWORK=bazaltix-crm_default
CRM_KEY=
DOCS_NETWORK=bazaltix-docs_default
DESK_NETWORK=bazaltix-desk_default
```

Для отдельного сервера вместо переменной NETWORK задайте соответствующую CRM_URL, DOCS_URL или DESK_URL вида `https://docs.example.org`, без пути и суффикса /api. Используйте доверенные адреса. После правок выполните `./setup.sh`. Для отключения уберите соответствующие переменные и повторите запуск.

### Заказы CRM

Создайте отдельный ключ с правом `orders:status` и укажите его в CRM_KEY. В карточке клиента привяжите UUID заказа и задайте понятное название. Перед подтверждением сверьте заказ и получателя в CRM. API сообщает только ID и текущий этап. Принадлежность проверяет администратор. Один заказ одновременно привязывается к одному кабинету. Кнопка «Обновить этап» запрашивает актуальный статус. При отключении остаются последние сохранённые статусы.

### Документы Docs

В разделе «Документы» выберите «Из Bazaltix Docs». Проверьте получателя, адрес Docs и номер документа. Укажите формат PDF или DOCX и пароль администратора Docs. Portal входит в Docs для этой операции, скачивает один файл по номеру, завершает сеанс и не записывает пароль Docs в БД. Получатель видит локальную копию. Последующие изменения в Docs не меняют её.

### Поддержка Desk

Клиент создаёт обращение в разделе «Поддержка». В Desk поступают имя, контакт, тема и текст обращения. Для получения ответов откройте переписку по обращению. Клиент может ответить текстом и скачать вложения поддержки. Администратор Portal может открыть клиентскую часть переписки, оператор отвечает из Desk. Внутренние заметки остаются в Desk. При отключении Desk видны сохранённые темы и статусы. Для загрузки самой переписки нужен доступный Desk.

## Эксплуатация

- Адрес приглашения формируется из текущего адреса браузера. Ссылка на 127.0.0.1 подходит только для проверки на том же компьютере. Для внешнего доступа разместите Portal на отдельном домене за HTTPS-прокси и открывайте панель по этому адресу перед выдачей приглашения.
- Порт по умолчанию опубликован на loopback. Установите лимит тела запроса на прокси не меньше 14 МиБ из-за передачи файлов в base64. Предусмотрите ограничение частоты запросов по IP, мониторинг диска и антивирусную проверку. Лимит одного файла 10 МиБ. Проверяются размер и расширение, содержимое не сканируется.
- Установка рассчитана на одну компанию, одного администратора и один процесс Uvicorn. Сеансы действуют до 12 часов и сбрасываются при перезапуске.
- В томе `portal_data` хранятся файлы, личные данные, сообщения и ключи доступа к обращениям Desk. Встроенного шифрования диска нет. Не открывайте том и резервные копии посторонним. Не записывайте тела запросов и заголовки авторизации в логи.
- [Проверка сервера](http://127.0.0.1:8120/api/health) · [Манифест Foundation](http://127.0.0.1:8120/.well-known/bazaltix.json).

### Резервная копия

```bash
backup="$HOME/portal-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -m 700 "$backup" && docker compose stop portal && docker compose cp portal:/app/data/. "$backup/"
docker compose start portal
```

### Разработка

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m unittest -v
export ADMIN_PASSWORD="$(openssl rand -hex 16)"
printf '%s\n' "$ADMIN_PASSWORD"
uvicorn main:app --host 127.0.0.1 --port 8120
```

## English

Bazaltix Portal is a standalone, single-company client portal with a Russian interface. Run `./setup.sh` with Docker Compose v2 and OpenSSL. Sign in as `admin` at [localhost:8120](http://127.0.0.1:8120) using the generated password. Keep .env private. Deliver the single-use 24-hour invitation directly to its recipient. Open Portal through its public HTTPS origin before creating external invitations.

Clients can exchange files and messages with the company and receive announcements. CRM status lookups, individual Docs copies and Desk conversations are optional. The administrator explicitly verifies recipients. Local copies remain available offline from the source. Back up the entire /app/data volume while the service is stopped. Payment history and appointment booking are on the [roadmap](ROADMAP.md#english).

## Bazaltix

[Каталог приложений · Application catalog](https://github.com/pvtarget-glitch/Bazaltix-Foundation/blob/main/CATALOG.md)

[Foundation](https://github.com/pvtarget-glitch/Bazaltix-Foundation) · [CMS](https://github.com/pvtarget-glitch/Bazaltix-CMS) · [CRM](https://github.com/pvtarget-glitch/Bazaltix-CRM) · [Forms](https://github.com/pvtarget-glitch/Bazaltix-Forms) · [Docs](https://github.com/pvtarget-glitch/Bazaltix-Docs) · [Desk](https://github.com/pvtarget-glitch/Bazaltix-Desk) · [Analytics](https://github.com/pvtarget-glitch/Bazaltix-Analytics) · [Monitor](https://github.com/pvtarget-glitch/Bazaltix-Monitor) · [Hub](https://github.com/pvtarget-glitch/Bazaltix-Hub) · [Flow](https://github.com/pvtarget-glitch/Bazaltix-Flow)
