# Bazaltix Portal · Roadmap

0.6.1 · Проверка доступа к статусам CRM для мастера Flow.

0.6.0 · Одноразовый код в кабинете для привязки заказа из Flow. Ручная привязка сохраняется.

0.5.0 · Личная лента Hub. Клиент видит входящие сообщения, файлы и общие объявления. Администратор видит сообщения клиентов. Отозванные материалы исключены. «Открыть» ведёт к записи в кабинете. Тексты и вложения остаются в Portal.

[README](README.md) · [English](#english) · [Bazaltix](https://github.com/pvtarget-glitch/Bazaltix-Foundation/blob/main/CATALOG.md)

В 0.2.0 добавлены живая переписка, отметки прочтения и переподключение.

В 0.1.0 доступны самостоятельный кабинет, история привязанных заказов и подключения Docs и Desk.

- [x] **1.** Добавить ручное создание клиентов, приглашения и отзыв доступа.
- [x] **2.** Реализовать выдачу документов конкретным получателям и историю публикаций.
- [x] **3.** Добавить сообщения и уведомления без передачи содержимого документов во внешние каналы.
- [ ] **4.** Добавить историю платежей и запись на услуги при наличии подходящего API CRM.
- [x] **5.** Проверить изоляцию двух клиентов, закрытие доступа и работу локального архива после отключения интеграции.

### Сценарий приёмки

Бухгалтер приглашает клиента в кабинет и публикует отчёт. Клиент скачивает свой файл и задаёт вопрос в переписке.

Сначала проверить этот сценарий без дополнительных интеграций. После отключения связанного сервиса локальные данные должны оставаться доступными.

## English

Version 0.2.0 adds live chat, read receipts and reconnection.

Version 0.1.0 includes standalone accounts, linked order history and optional Docs and Desk connections.

- [x] **1.** Add manual client creation, invitations and access revocation.
- [x] **2.** Share documents with individual recipients and keep a publication history.
- [x] **3.** Add messages and notifications without sending document contents to external channels.
- [ ] **4.** Add payment history and scheduling when supported by the CRM API.
- [x] **5.** Verify isolation between two clients, access revocation and local archive availability after disconnection.

### Acceptance scenario

An accountant invites a client and publishes a report. The client downloads their file and asks a question in the same workspace.

Verify the standalone scenario before enabling any optional integration. After disconnecting a partner, local data must remain accessible.
