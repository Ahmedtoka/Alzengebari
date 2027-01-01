"""Decides every tool call: allow, ask the user on the phone, or deny. Unknown means deny."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from . import chats, sheets, systems
from .mind import LAPTOP, MIND, brand_request, with_files

TOOLS = ["Read", "Glob", "Grep", "Write", "Edit", "Bash", "WebSearch", "WebFetch"]

# Control characters, and marks that make text look different from what it is.
_HIDDEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
_SECRET = re.compile(
    r"^(\.env(\..*)?|.*\.(pem|key|p8|p12|pfx|jks|keystore)|id_(rsa|dsa|ecdsa|ed25519).*|\.netrc|\.npmrc|\.pypirc"
    r"|\.git-credentials|\.?credentials(\..*)?|auth\.json|google-services\.json|.*service-account.*\.json"
    r"|.*firebase-adminsdk.*\.json|wp-config\.php|api_key|env[._-]?(live|prod|production|local|staging)(\..*)?"
    r"|.*(passw(or)?d|token|secret|private|credential|accounts).*\.(txt|md|csv|xlsx?|docx?|pdf|html?|json|log|ya?ml|ini|conf))$", re.I)
SECRET_GLOBS = [".env", ".env.*", "*.pem", "*.key", "*.p8", "*.p12", "*.pfx", "*.jks", "*.keystore", "id_rsa*",
                "id_ed25519*", ".netrc", ".npmrc", ".pypirc", ".git-credentials", "credentials*", ".credentials*",
                "auth.json", "google-services.json", "*service-account*.json", "*firebase-adminsdk*.json",
                "wp-config.php", "api_key", *(f"[eE][nN][vV]{s}{n}*" for s in ("", ".", "_", "-") for n in ("[lL]ive", "LIVE", "[pP]rod")),
                *(f"*{w}*.{e}" for w in ("[pP]assword", "PASSWORD", "[pP]asswd", "[tT]oken", "TOKEN", "[sS]ecret", "SECRET", "[pP]rivate", "PRIVATE",
                                         "[cC]redential", "[aA]ccounts", "ACCOUNTS")
                  for e in ("txt", "md", "csv", "xls", "xlsx", "html", "json", "log", "yml", "yaml", "ini", "conf"))]
CALL_ME = "mcp__phone__call_me"
LAST_CHAT = "mcp__phone__last_chat"
CHATS = ("mcp__phone__recent_projects", "mcp__phone__find_chats", "mcp__phone__read_chat")
# On the user's own computer (desk.py). None of these can send, delete or change anything of theirs.
READS = {f"mcp__phone__{n}" for n in ("find_mail", "read_mail", "mail_attachment", "find_sheets", "open_chat")}
MAKE_PDF = "mcp__phone__make_pdf"
QUERY, READ_SHEET, MAKE_SHEET, WRITE_CHAT, WORK_IN_COPY = (f"mcp__phone__{n}" for n in ("query_system", "read_sheet", "make_sheet", "write_chat", "work_in_copy"))
START_WORK = "يبدأ شغل على اللاب توب"  # the one step the user can also approve aloud in a call
REPORT = "mcp__phone__live_report"
_URL = re.compile(r"https?://[^\s\"'<>\\)\]}،؛]+")
SEND_FILE = "mcp__phone__send_file"
MAX_DETAIL = 3300  # an approval must show the whole action in one message


@dataclass(frozen=True)
class Decision:
    kind: Literal["allow", "ask", "deny"]
    title: str = ""
    detail: str = ""


def deny_rules() -> list[str]:
    """Keeps Grep and Glob, which walk folders on their own, away from secret files."""
    return [f"Read(//**/{g})" for g in SECRET_GLOBS]


class Policy:
    def __init__(self, roots: list[Path], tools: list[str] = TOOLS, read_only: list[Path] | None = None):
        self.tools = tools
        self.known_urls: set[str] = set()
        self.reports: set[str] = set()
        self.systems: set[str] = set()
        self.desk = False
        self.set_work = False  # work the user set earlier is running: whatever it read, the laptop is given the user's own text
        self.reads = 0  # times something other people wrote was read
        self.study: set[str] = set()  # a market study: these tools, the search and pages it finds, and nothing else
        # This conversation has read words that are not the user's: work it starts elsewhere or later needs a tap.
        self.outside = False
        # Milder: it has read figures or notes from the user's own systems, where names were typed by others.
        # Asking the laptop stays free, as it asks for itself; only what lasts needs a tap.
        self.data = False
        if not roots:
            raise ValueError("at least one folder is needed")
        self.writable = [r.resolve(strict=True) for r in roots]
        self.roots = [*self.writable, *(r for x in read_only or [] if (r := x.resolve(strict=True)) not in self.writable)]

    def know(self, text: str) -> None:
        """Addresses the user sent or a web search returned: opening one tells nobody anything new."""
        if len(self.known_urls) > 5000:
            self.known_urls.clear()
        self.known_urls.update(u.rstrip(".,/").split("#")[0] for u in _URL.findall(text))

    def _inside(self, raw: Any) -> Path | None:
        """The real path if it is inside an allowed folder, following links; None otherwise."""
        if not isinstance(raw, str) or not raw or raw.startswith(("\\\\", "//", "~")) or ":" in raw[2:]:
            return None
        if _HIDDEN.search(raw):
            return None
        try:
            p = Path(raw)
            real = (p if p.is_absolute() else self.roots[0] / p).resolve()
        except (OSError, ValueError):
            return None
        return real if any(real == r or r in real.parents for r in self.roots) else None

    def readable(self, raw: Any) -> Path | None:
        """The real file behind a path Claude may read, or None."""
        p = self._inside(raw)
        return p if p and p.is_file() and self._file("Read", {"file_path": raw}).kind == "allow" else None

    def sheet(self, raw: Any) -> Path | None:
        """A spreadsheet in the projects or in the user's own document folders."""
        if not isinstance(raw, str) or raw.startswith(("\\\\", "//")) or _HIDDEN.search(raw):
            return None
        try:
            p = Path(raw).resolve(strict=True)
        except (OSError, ValueError):
            return None
        ok = p.is_file() and p.suffix.lower() in sheets.KINDS and not _SECRET.match(p.name)
        return p if ok and any(r in p.parents for r in [*self.roots, *(x.resolve() for x in sheets.places())]) else None

    def _hidden_dir(self, p: Path) -> bool:
        root = next(r for r in self.roots if p == r or r in p.parents)
        return any(part.startswith(".") for part in p.relative_to(root).parts)

    def decide(self, tool: str, args: dict[str, Any]) -> Decision:
        if self.study:  # nobody is asked while it runs
            ok = tool == "WebSearch" or tool in self.study or tool == "WebFetch" and str(args.get("url", "")).rstrip("/").split("#")[0] in self.known_urls
            return Decision("allow") if ok else Decision("deny", detail="only pages the search found or the request named can be opened" if tool == "WebFetch" else f"{tool} is not available here")
        if tool in MIND:
            return self._mind(tool.removeprefix("mcp__phone__"), args) if self.outside or (self.data and tool not in (f"mcp__phone__{LAPTOP}", "mcp__phone__research_brand")) else Decision("allow")
        if tool in TOOLS and tool not in self.tools:
            return Decision("deny", detail=f"{tool} is not available here")
        if tool in ("Glob", "Grep"):
            return self._search(tool, args)
        if tool in ("Read", "Write", "Edit"):
            return self._file(tool, args)
        if tool in ("WebSearch", CALL_ME):  # ringing the user themself is what the app is for
            return Decision("allow")
        if tool == "WebFetch":
            if str(args.get("url", "")).rstrip("/").split("#")[0] in self.known_urls:
                return Decision("allow")
            return self._ask("يفتح صفحة على الإنترنت", str(args.get("url", "")))
        if tool == "Bash":
            command, why = str(args.get("command", "")), " ".join(str(args.get("description") or "").split())[:300]
            # The purpose is Claude's own words, so the exact command is always shown under it.
            return self._ask("يشغّل أمر على اللاب توب", f"{why}\n\nالأمر بالظبط:\n{command}" if why and command.strip() else command)
        if tool == REPORT:  # a fixed command the owner wrote down on this computer
            return Decision("allow") if args.get("name") in self.reports else Decision("deny", detail="no such report")
        if tool in (MAKE_SHEET, MAKE_PDF):  # a new file in the assistant's own folder
            return Decision("allow")
        if tool == QUERY:
            if args.get("system") not in self.systems:
                return Decision("deny", detail="no such system")
            try:
                systems.check(str(args.get("sql", "")))
            except ValueError as e:
                return Decision("deny", detail=str(e))
            return Decision("allow")
        if tool in READS or tool in (READ_SHEET, WRITE_CHAT, WORK_IN_COPY):
            if not self.desk:
                return Decision("deny", detail="not available here")
            if tool == READ_SHEET:
                return Decision("allow") if self.sheet(args.get("path")) else Decision("deny", detail="not a sheet that can be read")
            if tool == WRITE_CHAT:
                if chats.busy(str(args.get("id", ""))):
                    return Decision("deny", detail="that chat does not exist or was active in the last ten minutes; tell the user and try later")
                return self._ask("يكتب في شات عندك في كلود", f"{chats.name_of(str(args.get('id', '')))}\n\nالرسالة:\n{args.get('text', '')}")
            if tool == WORK_IN_COPY:
                return self._ask("يشتغل على نسخة منفصلة من مشروع", f"{args.get('repo', '')}\n{'هيبدأ الساعة 1 بالليل' if args.get('tonight') is True else 'هيبدأ دلوقتي'}\n\nالمطلوب:\n{args.get('task', '')}")
            return Decision("allow")
        if tool in CHATS:  # the user's own chats on this computer, read only
            return Decision("allow")
        if tool == LAST_CHAT:
            return Decision("allow") if self._inside(args.get("folder")) else Decision("deny", detail="outside the allowed folders")
        if tool == SEND_FILE:  # to the user's own phone; same limits as reading it
            return self._file("Read", args)
        return Decision("deny", detail=f"{tool} is not allowed")

    def _mind(self, name: str, args: dict[str, Any]) -> Decision:
        """What would outlive a conversation that a web page or a shared file could have steered."""
        if name == LAPTOP and self.set_work:
            return Decision("allow")
        if name == LAPTOP:
            return self._ask(START_WORK, with_files(args))
        if name == "research_brand":
            return self._ask(START_WORK, brand_request(args))
        if name == "remind" and args.get("how") in ("task", "news"):
            return self._ask("يحدد شغل يتعمل لوحده في ميعاد", f"{args.get('at', '')} {args.get('repeat', '')} {args.get('hours') or ''}\n{args.get('text', '')}")
        if name == "watch_mail" and args.get("do") == "add":
            return self._ask("يرن عليك لما ييجي إيميل من حد", f"{args.get('name', '')}\n{args.get('match', '')}")
        if name == "remember":
            return self._ask("يحفظ معلومة في الذاكرة", str(args.get("fact", "")))
        return Decision("allow")

    def _search(self, tool: str, args: dict[str, Any]) -> Decision:
        if args.get("path") and self._inside(args["path"]) is None:
            return Decision("deny", detail="outside the allowed folders")
        for key in ("pattern", "glob") if tool == "Glob" else ("glob",):
            v = str(args.get(key) or "")
            if ".." in v or v.startswith(("/", "\\", "~")) or ":" in v:
                return Decision("deny", detail="search patterns must stay inside the allowed folders")
        return Decision("allow")

    def _file(self, tool: str, args: dict[str, Any]) -> Decision:
        p = self._inside(args.get("file_path"))
        if p is None:
            return Decision("deny", detail="outside the allowed folders")
        if any(_SECRET.match(n.rstrip(". ")) for n in (p.name, Path(str(args["file_path"])).name)):
            return Decision("deny", detail="secret files are off limits")
        if tool == "Read":
            return Decision("allow")
        if not any(p == r or r in p.parents for r in self.writable):
            return Decision("deny", detail="this project is open for reading only; nothing in it may be changed")
        if self._hidden_dir(p):
            body = json.dumps({k: v for k, v in args.items() if k != "file_path"}, ensure_ascii=False, indent=1)
            return self._ask("يعدّل ملف إعدادات", f"{p}\n{body}")
        if tool == "Write" and p.exists():
            return self._ask("يستبدل ملف موجود بالكامل", f"{p}\n\nالمحتوى الجديد:\n{args.get('content', '')}")
        return Decision("allow")

    @staticmethod
    def _ask(title: str, detail: str) -> Decision:
        """Only what can be shown whole and honestly can be approved."""
        if not detail.strip():
            return Decision("deny", detail="nothing to approve")
        if _HIDDEN.search(detail):
            return Decision("deny", detail="contains hidden characters")
        if len(detail) > MAX_DETAIL:
            return Decision("deny", detail=f"too long to show for approval ({len(detail)} characters); use smaller steps")
        return Decision("ask", title, detail)
