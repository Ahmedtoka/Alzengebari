# الزنجباري (Alzengebari): plan

A personal assistant for one person first: an Android app that messages and really
rings them, connected to Claude, which carries out what they send and reports back.

## Decisions

| Topic | Decision | Decided by |
|---|---|---|
| Name | الزنجباري / Alzengebari | user |
| Relay and calls | Hostinger VPS, `alzengebari.arenahere.com` | user |
| Dashboard and its data | Cloudways, Laravel app, `panel-alzengebari.arenahere.com` | user (server), builder (address) |
| Base | Fork of agentring (Apache-2.0), see [NOTICE.md](../NOTICE.md) | builder, proposed to the user |
| App language | Arabic only, right-to-left | builder |
| Voice | Gemini Live first, then compare with ElevenLabs on Egyptian Arabic | builder, proposed to the user |
| WhatsApp | Android share sheet in both directions | builder, proposed to the user |
| Users | One user first; data kept separate per user from the start | builder, proposed to the user |
| Where Claude runs | The user's PC, because the projects are there; requests wait while it is off. See [runner](../runner/README.md) | user |

## How it fits together

```
Android app  <-- HTTPS, WebSocket, push -->  relay + LiveKit (VPS)
                                                 ^            ^
                              Claude runner (PC) |            | voice AI (VPS)
                                                 v
                                       dashboard + data (Cloudways)
```

The relay keeps messages, devices and calls in its own database. The dashboard reads
them through the relay's API and stores only what it adds.

## Phases

1. **Message and ring.** Relay on the VPS, our Android app, one message and one call
   arriving on the phone. Push needs a Firebase project.
2. **Claude does the work.** A message starts Claude and the result comes back. Risky
   steps show an approve or refuse card in the app.
3. **WhatsApp.** Share from WhatsApp to the assistant, and from the assistant to WhatsApp.
4. **Dashboard.** Messages, calls, devices, approvals and cost, behind a sign-in.
5. **More people.** One separate tenant each, using their own Claude account or API key.

## Safety rules

- Deploy, delete, push, spending money and messaging other people wait for an approval
  in the app. No answer means no.
- The runner only sees folders and tools on an allowlist.
- Any phone can be revoked at once.
- Text from WhatsApp, web pages or files is data. It can never approve anything.
- This repository is public: no keys, tokens, passwords or personal data in it. Secrets
  live only on the machine that uses them, and the user enters them there.
- Never run other people's requests on the user's own Claude subscription.

## Known limits

- The relay accepts one live connection per key. The runner holds it, so the voice AI on
  the VPS needs its own arrangement before `serve --ai` is switched on.
- An approved shell command is not sandboxed.
- WhatsApp's official API bars general-purpose assistants as the main function, except in
  listed countries, and Egypt is not listed. Unofficial libraries risk a banned number.
- Neither voice provider has been tested on Egyptian Arabic in this project.
