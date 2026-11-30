# MiroFish на русском

Русская адаптация Александра Минакова. Основана на [официальном MiroFish v0.1.2](https://github.com/666ghj/MiroFish/tree/v0.1.2). MiroFish моделирует реакцию виртуальных участников на сценарий, строит граф знаний и готовит отчёт. Ветка `ru-localization` переводит интерфейс и задаёт русский язык для подготовки профилей, реплик, интервью и отчётов.

## Запуск в Docker

```bash
git clone --branch ru-localization https://github.com/minakovai/MiroFishRussian.git
cd MiroFishRussian
cp .env.example .env
# Заполните LLM_API_KEY и ZEP_API_KEY в .env.
docker compose up --build -d
```

Откройте [http://localhost:3000](http://localhost:3000). Compose собирает образ из этой ветки. Файлы проектов хранятся в `backend/uploads`. Для VseLLM установите `LLM_BASE_URL=https://api.vsellm.ru/v1` и выберите доступный в кабинете идентификатор модели в `LLM_MODEL_NAME`, например `openai/gpt-4o-mini`.

Для удалённого развёртывания направьте HTTPS-прокси на порт 3000 или откройте его локально через SSH-туннель. Для доступа других пользователей добавьте авторизацию на HTTPS-прокси.

## Доступ к Zep

Браузер обращается к API MiroFish. К Zep Cloud подключается сервер, поэтому доступность Zep зависит от сети, в которой работает сервер MiroFish.

Если соединение с Zep из этой сети недоступно, укажите доверенный исходящий HTTP CONNECT-прокси в `ZEP_PROXY_URL` в файле `.env` и выполните `docker compose up -d`. Например, `ZEP_PROXY_URL=http://proxy.example.com:3128`. Прокси применяется к клиентам Zep. Ключ Zep остаётся в конфигурации сервера, а проверка TLS для Zep сохраняется.

Русский язык применяется при генерации новых материалов. Ранее сохранённые профили, реплики и цитаты могут отображаться на языке оригинала.

[Исходный проект](https://github.com/666ghj/MiroFish) · [English README](./README-EN.md) · [AGPL-3.0](./LICENSE)
