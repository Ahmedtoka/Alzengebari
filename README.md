# الزنجباري (Alzengebari)

مساعد شخصي على الموبايل: تبعتله رسالة أو تكلمه، ويرد عليك أو يرن عليك في مكالمة حقيقية.

- [الخطة والقرارات](docs/plan.md)
- `app-android/`: the Android app
- `relay/`: the server for messages, devices and calls
- `daemon/`: command line, MCP server and voice AI
- `deploy/`: Docker setup for the server
- `runner/`: the assistant itself; part of it runs on the server and part on the laptop
- `dashboard/`: the web page with everything it did

## What it does

- Several requests at once: say them, say «خلص وكلمني» and hang up. It rings when it needs a yes and when it has finished.
- News on a schedule: «كل 6 ساعات كلمني وقولي آخر أخبار مشروع كذا». What repeats within a day stays quiet from midnight to 9 unless you ask otherwise.
- Mail that rings: name a person, and it rings when mail from them arrives in Outlook. Quiet from midnight to 8.
- Brand studies: «بص البراند ده حلله» gives a PDF with real prices, running ads, competitors and what to do.
- Reads your projects, Claude chats, sheets and the systems you connect. Steps that change anything wait for your yes.

Based on [agentring](https://github.com/mutonby/agentring) (Apache-2.0) and modified; not
affiliated with it. See [NOTICE.md](NOTICE.md) and [LICENSE](LICENSE).

## Build the app

Needs JDK 17 or newer and the Android SDK.

```bash
cd app-android && ./gradlew :core:test :app:assembleDebug
```

## Run the server

Copy `deploy/.env.example` to `deploy/.env`, fill it in, then:

```bash
cd deploy && docker compose up -d --build
```

Never commit `.env`, Firebase files, API keys or signing keys.
