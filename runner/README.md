# Runner

Takes the messages sent from the phone, gives them to Claude one at a time, and sends the
answer back. It runs on the user's PC, or on a server that is always on with the PC as its laptop.

| Step Claude wants | What happens |
|---|---|
| Read, search, create or edit a file in an allowed folder | Runs |
| Web search | Runs |
| Any shell command, opening a web page the user did not send and no search returned, replacing a whole file, writing in a hidden folder | Waits for the approve button |
| Remembering, reminders, handing work to the laptop | Runs; in a conversation that read web pages or shared content, saving a fact, timed work and laptop work wait for the approve button |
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

Put a Gemini API key in `gemini.txt` beside it (or name the file in `gemini_key_file`) and Gemini takes over when
ElevenLabs cannot be used: at the start of a call, in the middle of one, and to write out voice notes and meetings.
ElevenLabs is tried first each time; `voice_first = "gemini"` turns that round. `gemini_voice` is a voice's id, and `voice_style` one
more line of instructions about how it talks. On Gemini's free tier Google may use what is said to improve its products.

The key needs access to ElevenLabs Agents. The first call creates a private agent named
"Alzengebari phone" and its tool in that account. Work asked for by voice follows the same
rules as a message, and see "approved aloud" below for how a spoken yes works.

From the phone, `وقف` stops the current request and `ابدأ من جديد` starts a new conversation.

### Memory and dashboard

`journal.db` holds the log, facts, reminders and settings; keys are cut out before writing. With
`panel_url` set it is copied to the [dashboard](../dashboard/README.md), signed with `panel.key`.

### Always on

`move_to_server.py` moves the assistant to the server's `assistant` service (see
`deploy/docker-compose.yml`) and turns this PC into its laptop. It needs a token from
`claude setup-token`. The laptop dials out to `wss://DOMAIN/laptop` with its own token and keeps
its own folders and rules. Work sent while it is off starts when it is back, and never twice.
Only one assistant may run at a time.

Tests: `uv run pytest`

## Going on from the last chat

On the laptop, `last_chat` reads the end of the newest Claude Code chat for an allowed folder: its summary and last messages, never tool output. It starts nothing in that chat and changes nothing in it. A chat active in the last ten minutes comes with a warning not to edit the project.

## Live reports

A laptop's `runner.toml` can name fixed commands that Claude may run without a tap:

```toml
[reports.team-today]
about = "Who worked today, by team"
run = ["C:/Program Files/Git/bin/bash.exe", "C:/path/report.sh", "team-today"]
```

Claude picks a name and nothing else, so write the command to be read only by itself. It has 60 seconds. If it fails, Claude is told to give no figures.

## Saying yes in a call

Starting work on the laptop can be approved aloud: the voice asks «موافق أبدأ؟» and the work starts only if what the user says after that is a clear yes, judged by word lists. No card is sent while they are on the call. If work asked for in a call later reaches a step that needs approval (a command, replacing a file), the voice says what the step does and asks the same way, ringing the user if they have hung up; each step needs its own yes. Without an answer a card is sent, and if that runs out after 10 minutes the user gets a message, not a call. Work asked for in writing is approved with a tap.

## Meetings, sheets and projects

- **Meetings.** Say in a call that a meeting is starting. The voice says it is recording and is then disconnected; the call only records until someone says «خلصنا الميتينج» or hangs up. The recording is written out by ElevenLabs, summarised, sent as a message and kept in the `Meetings` folder, and the laptop opens a chat with it in the Claude app. The sound is deleted once its text is saved. Tell the people in the room that they are being recorded.
- **Sheets.** A shared `.xlsx` file is also saved as one `.csv` per sheet, and can go along with work for the laptop.
- **Projects and chats.** The laptop can say which projects had Claude chats lately, find any chat by project, title or what was said in it, and tell what it holds. With `all_projects = true` in `runner.toml` it may also read the files of every such project; it can change files only in `folders`. Secret files stay closed.

## On the user's computer

With `desk = true` in `~/.alzengebari/runner.toml` the laptop's assistant can also:

- ask the live systems listed in `systems.toml`, one read-only question at a time (`systems.py`);
- read Outlook, never sending, moving or marking anything (`mail.py`), and read and write Excel files (`sheets.py`);
- start a chat in the Claude app, write in an existing one after approval, and do coding work on a separate copy of a repository after approval (`chats.py`).

`keep.py` reads the `[figures.*]` every hour from 8 to 24, checks the `[alerts.*]` (queries that should find nothing) and keeps the notes under `Know/` on the server too, so it can answer when the laptop is off. With `mail = true` the unread mail of the last 3 days is one of those notes. `watch.py` watches the assistant itself. Results between 1 and 8 at night wait for the morning unless the user is writing.
