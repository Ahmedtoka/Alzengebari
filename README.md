# الزنجباري (Alzengebari)

مساعد شخصي على الموبايل: تبعتله رسالة أو تكلمه، ويرد عليك أو يرن عليك في مكالمة حقيقية.

- [الخطة والقرارات](docs/plan.md)
- `app-android/`: the Android app
- `relay/`: the server for messages, devices and calls
- `daemon/`: command line, MCP server and voice AI
- `deploy/`: Docker setup for the server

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
