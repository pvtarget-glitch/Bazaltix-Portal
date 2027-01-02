<img src="assets/logo.svg" alt="Bazaltix Portal" width="72" height="72">

# Bazaltix Portal

**0.6.1** · [English](#english) · [Roadmap](ROADMAP.md) · [MIT](LICENSE) · `#EAB308`

Личный кабинет для обмена документами и сообщениями между компанией и её клиентами. Один контейнер с SQLite работает самостоятельно. CRM, Docs и Desk подключаются независимо друг от друга.

![Кабинет клиента с тестовыми данными](assets/preview.png)

## Мастер сценариев

[Hub 0.26.0](https://github.com/pvtarget-glitch/Bazaltix-Hub#мастер-сценариев) и Flow 0.8.1 поддерживают предварительную проверку подключений. Агент Hub может связать Flow с Portal отдельным ключом PORTAL_FLOW_KEY. Запрос `GET /api/v1/flow/check` с этим ключом проверяет доступ Portal к статусам заказов CRM 1.1.0-beta.13. Flow сравнивает метку организации с собственной. Коды клиентов при проверке не расходуются. Подключение Hub необязательно.

## Код для заявки

Подключите Portal к CRM с правом orders:status. В [Hub 0.26.0](https://github.com/pvtarget-glitch/Bazaltix-Hub#ключи-интеграций) откройте «Интеграции → Ключи интеграций → Flow → Portal». Агент создаст ключ на обеих сторонах.

Без Hub задайте одинаковый отдельный `PORTAL_FLOW_KEY` в .env Portal и Flow. Используйте 64 строчных шестнадцатеричных символа, созданных командой `openssl rand -hex 32`. Перезапустите оба приложения через ./setup.sh.

В активном кабинете клиента откройте **Заказы → Код для заявки**. Код действует один час, новый заменяет неиспользованный. Введите его в соответствующее поле анкеты Forms. После успешного шага Portal покажет этап заказа. Документы публикуются администратором отдельно. При отключении интеграции сохраняется ручная привязка. [Полный сценарий](https://github.com/pvtarget-glitch/Bazaltix-Flow#заявка-на-обслуживание).

## Центр уведомлений Hub

Клиент видит входящие сообщения, файлы и общие объявления. Администратор видит сообщения клиентов. Отозванные материалы исключены. «Открыть» ведёт к записи в кабинете. Тексты и вложения остаются в Portal.

Для подключения настройте [единый вход Hub 0.20.0](https://github.com/pvtarget-glitch/Bazaltix-Hub/blob/main/SSO.md) и назначьте локальный аккаунт. Приложение работает самостоятельно без Hub и Notify.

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
3. В обычном окне выберите клиента, откройте «Документы», загрузите отчёт и проверьте адресата перед подтверждением. Файл появится в приватном окне автоматически.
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

Создайте отдельный ключ с правом `orders:status` и укажите его в CRM_KEY. В карточке клиента привяжите UUID заказа и задайте понятное название. Перед подтверждением сверьте заказ и получателя в CRM. При проверке статуса API сообщает только ID и текущий этап. Принадлежность проверяет администратор. Один заказ одновременно привязывается к одному кабинету. Кнопка «Обновить этап» запрашивает актуальный статус. При отключении остаются последние сохранённые статусы.

При открытии раздела «Заказы» и каждую минуту на видимой вкладке Portal проверяет до пяти заказов по очереди. Время в истории означает момент проверки. Между проверками возможны пропуски этапов. При обновлении начальная запись берётся из последнего сохранённого статуса. Показываются 50 последних записей на заказ.

Для выдачи PDF подключите [Docs к CRM](https://github.com/pvtarget-glitch/Bazaltix-Docs) и обновите CRM до 1.1.0-beta.6 или новее. Если нужны только этапы, оставьте прежний ключ. Для PDF выдайте отдельный ключ Portal с двумя правами `orders:status` и `orders:documents`, замените CRM_KEY в .env и выполните `./setup.sh`. Отзовите прежний ключ после проверки. Второе право позволяет серверу получать PDF по UUID любого заказа этой организации. Храните ключ только на сервере.

В CRM откройте «ID заказа». Сверьте UUID и получателя при привязке в Portal. Администратор нажимает «Передать PDF» в заказе и выбирает документ из последних 50 выпущенных через CRM. Проверьте содержимое в CRM до подтверждения. Клиенту доступна только выбранная копия до 10 МиБ. Пароль Docs и прямое подключение Portal к Docs для этого не нужны. При отключении CRM копия остаётся доступной. Отзовите её в файлах или отвяжите заказ для отзыва всех выданных через него PDF. Ранее скачанные копии и независимо опубликованные файлы сохраняются.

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

## Переписка в реальном времени

Откройте диалог в двух окнах под разными ролями. «На связи» означает, что подключён WebSocket. При наборе ответа собеседник видит «Печатает…». Для отправки нажмите Ctrl+Enter или ⌘+Enter. Обычный Enter вставляет новую строку.

«Отправлено» означает, что сервер сохранил сообщение. «Прочитано» появляется, когда последнее входящее сообщение видно в открытом диалоге на активной вкладке. Переписка с компанией работает самостоятельно. Черновики хранятся в памяти вкладки отдельно по клиентам. Для живых ответов в открытом клиентом обращении обновите Desk до 0.3.0. Соединение с Desk открывает сервер Portal. Ключ обращения остаётся на сервере.

Звук и системные уведомления включаются по отдельности. Браузер должен разрешить уведомления. Они приходят по WebSocket при открытой фоновой вкладке без текста сообщения. При разрыве соединения включается «Автообновление» раз в 5 секунд на видимой вкладке. После переподключения история загружается с сервера. Для отправки нужен доступ к HTTP API.

Используйте один процесс Uvicorn на установку. Для Nginx добавьте в соответствующий блок server правило для WebSocket, сохранив существующие настройки доступа и HTTPS.

```nginx
location ^~ /api/live {
    proxy_pass http://127.0.0.1:8120;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 75s;
}
```

## English

Portal 0.4.0 checks up to five orders per minute while Orders is visible. History shows observed changes only. With CRM 1.1.0-beta.6 connected to Docs, grant the server key both `orders:status` and `orders:documents` only if PDF publication is required. The latter allows reading PDFs for any known order UUID in the organization. Verify the recipient before linking and sharing. Only explicitly published copies are visible to clients. Detaching withdraws these PDFs, but cannot recall downloads.

Bazaltix Portal is a standalone, single-company client portal with a Russian interface. Run `./setup.sh` with Docker Compose v2 and OpenSSL. Sign in as `admin` at [localhost:8120](http://127.0.0.1:8120) using the generated password. Keep .env private. Deliver the single-use 24-hour invitation directly to its recipient. Open Portal through its public HTTPS origin before creating external invitations.

Clients can exchange files and messages with the company and receive announcements. CRM status lookups, individual Docs copies and Desk conversations are optional. The administrator explicitly verifies recipients. Local copies remain available offline from the source. Back up the entire /app/data volume while the service is stopped. Payment history and appointment booking are on the [roadmap](ROADMAP.md#english).

Version 0.2.0 adds WebSocket updates, typing indicators, read receipts and optional alerts. Use one worker and forward WebSocket upgrades for /api/live. Visible tabs poll every five seconds when disconnected.

## Bazaltix

[Каталог приложений · Application catalog](https://github.com/pvtarget-glitch/Bazaltix-Foundation/blob/main/CATALOG.md)

[Foundation](https://github.com/pvtarget-glitch/Bazaltix-Foundation) · [CMS](https://github.com/pvtarget-glitch/Bazaltix-CMS) · [CRM](https://github.com/pvtarget-glitch/Bazaltix-CRM) · [Forms](https://github.com/pvtarget-glitch/Bazaltix-Forms) · [Docs](https://github.com/pvtarget-glitch/Bazaltix-Docs) · [Desk](https://github.com/pvtarget-glitch/Bazaltix-Desk) · [Analytics](https://github.com/pvtarget-glitch/Bazaltix-Analytics) · [Monitor](https://github.com/pvtarget-glitch/Bazaltix-Monitor) · [Hub](https://github.com/pvtarget-glitch/Bazaltix-Hub) · [Flow](https://github.com/pvtarget-glitch/Bazaltix-Flow)


## Единый вход через Bazaltix Hub

По умолчанию выключен. Для подключения используйте [инструкцию Hub](https://github.com/pvtarget-glitch/Bazaltix-Hub/blob/main/SSO.md) и команду `python3 pair.py enable portal` в каталоге Hub. Укажите логин активного клиента или admin для полного доступа. Билет действует 30 секунд и используется один раз. Сеанс продукта действует до 15 минут. Локальный вход продолжает работать при остановке Hub. Не публикуйте .env и резервные копии.

Optional [Hub sign-in](https://github.com/pvtarget-glitch/Bazaltix-Hub/blob/main/SSO.md) is disabled by default. Local authentication remains independent. Hub grants an existing local identity for up to 15 minutes.
