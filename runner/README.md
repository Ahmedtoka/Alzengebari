# Runner

Runs on the user's PC. It takes the messages sent from the phone, gives them to Claude one
at a time, and sends the answer back.

| Step Claude wants | What happens |
|---|---|
| Read, search, create or edit a file in an allowed folder | Runs |
| Web search | Runs |
| Any shell command, opening a web page, replacing a whole file, writing in a hidden folder | Waits for the approve button |
| Files outside the allowed folders, secret files, any other tool | Refused |

- An approval card shows the whole action. If it is too long to show, or has hidden
  characters, it is refused. No answer in 10 minutes means no.
- An answer counts only if it comes from a paired phone and is tied to that card.
- An approved command is **not** sandboxed: it can reach anything on the PC.
- A message is marked as taken before it runs, so a crash never repeats an action.
- Uses the Claude sign-in of this PC. For one person's own requests only.

## Setup

`uv sync`, then in `~/.alzengebari` (or `AGENTRING_HOME`): the relay address and key, written
by `agentring init`, and `runner.toml`:

```toml
folders = ["C:/path/to/work"]   # the first one is where it starts
```

`start.ps1`, `status.ps1` and `stop.ps1` control it. `autostart.ps1` starts it when
you sign in to Windows, and `autostart.ps1 -Remove` undoes that. Restart it after changing the folders. The log lists tool names, not contents.

### Calls

Put an ElevenLabs API key in `~/.alzengebari/elevenlabs.txt`, or name another file in
`runner.toml`. It is read at the start of each call, so no restart is needed.

```toml
elevenlabs_key_file = "C:/path/to/elevenlabs.txt"
elevenlabs_voice_id = "..."   # optional, from the ElevenLabs voice library
```

The key needs access to ElevenLabs Agents. The first call creates a private agent named
"Alzengebari phone" and its tool in that account. Work asked for by voice follows the same
rules as a message, and approval is still a tap in the app, never a spoken yes.

From the phone, `وقف` stops the current request and `ابدأ من جديد` starts a new conversation.

Tests: `uv run pytest`
