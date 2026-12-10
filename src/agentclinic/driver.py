"""Drive Pi headless (RPC mode): one Pi process per prompt, all continuing the same session id.

Ported from the shootout's drive.py. Dialogs an extension opens are cancelled, since no one is there to answer.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

from .pihome import PI_BIN, pi_env


class WrongModel(RuntimeError):
    """Pi selected a different model than the setup's; nothing was sent."""


@dataclass
class StageResult:
    prompt: str
    start: float
    end: float
    turns: int = 0
    output_tokens: int = 0
    handled_by_extension: bool = False
    timed_out: bool = False
    last_reply: str = ""
    model_errors: list[str] = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return self.end - self.start

    def needs_continue(self) -> bool:
        """The README's rule: send `Continue.` after an empty reply or a tool call printed as text."""
        if self.handled_by_extension:
            return False
        reply = self.last_reply.strip()
        return not reply or reply.startswith('{"name"')


class Pi:
    def __init__(
        self,
        work: Path,
        session_id: str,
        provider: str,
        model_id: str,
        events: Path,
        skills: list[Path] | None = None,
    ) -> None:
        self.work, self.session_id, self.provider, self.model_id = work, session_id, provider, model_id
        self.events = events
        # Only these skill folders load. Without --no-skills Pi also reads ~/.agents/skills, so results would
        # depend on what each person has installed.
        self.skills = skills

    def _open(self) -> subprocess.Popen:
        cmd = [str(PI_BIN), "--approve", "--mode", "rpc", "--session-id", self.session_id]
        if self.skills is not None:
            cmd += ["--no-skills"] + [arg for path in self.skills for arg in ("--skill", str(path))]
        return subprocess.Popen(
            cmd,
            cwd=self.work,
            env=pi_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=open(self.events.with_suffix(".stderr"), "a"),
            text=True,
        )

    @staticmethod
    def _send(proc: subprocess.Popen, obj: dict) -> None:
        assert proc.stdin
        proc.stdin.write(json.dumps(obj) + "\n")
        proc.stdin.flush()

    def _records(self, proc: subprocess.Popen, out: IO[str]) -> Iterator[dict]:
        assert proc.stdout
        with self.events.open("a") as log:
            for line in proc.stdout:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("type") != "message_update":
                    log.write(line)
                if r.get("type") == "extension_ui_request":
                    if r.get("method") == "notify":
                        print("NOTIFY:", r.get("message"), file=out, flush=True)
                    elif r.get("method") in ("confirm", "select", "input", "editor"):
                        print("DIALOG (cancelled):", r.get("title"), file=out, flush=True)
                        self._send(proc, {"type": "extension_ui_response", "id": r["id"], "cancelled": True})
                yield r

    def _check_model(self, stream: Iterator[dict], proc: subprocess.Popen, out: IO[str]) -> dict:
        self._send(proc, {"id": "state", "type": "get_state"})
        for r in stream:
            if r.get("id") == "state":
                d = r["data"]
                print("MODEL:", d["model"]["provider"], d["model"]["id"], d.get("thinkingLevel"), file=out, flush=True)
                if (d["model"]["provider"], d["model"]["id"]) != (self.provider, self.model_id):
                    proc.kill()
                    raise WrongModel(
                        f"Pi chose {d['model']['provider']}/{d['model']['id']}, not {self.provider}/{self.model_id}"
                    )
                return d
        raise RuntimeError("Pi exited before reporting its state")

    @staticmethod
    def _close(proc: subprocess.Popen) -> None:
        if proc.stdin:
            proc.stdin.close()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()

    def loaded_skills(self, out: IO[str]) -> list[str]:
        """The skills Pi offers the model in this work folder, by name."""
        proc = self._open()
        try:
            stream = self._records(proc, out)
            self._send(proc, {"id": "commands", "type": "get_commands"})
            for r in stream:
                if r.get("id") == "commands":
                    names = [c["name"] for c in r["data"]["commands"]]
                    skills = sorted(n.removeprefix("skill:") for n in names if n.startswith("skill:"))
                    print("SKILLS:", ", ".join(skills), file=out, flush=True)
                    return skills
            raise RuntimeError("Pi exited before listing its commands")
        finally:
            self._close(proc)

    def state(self, out: IO[str]) -> dict:
        proc = self._open()
        try:
            return self._check_model(self._records(proc, out), proc, out)
        finally:
            self._close(proc)

    def prompt(self, text: str, out: IO[str], timeout: float | None = None) -> StageResult:
        """Send one prompt and wait until the agent settles (or an extension answers it).

        After `timeout` seconds Pi is stopped and the stage is marked timed out: without the workshop extensions
        a model can start a live server in the foreground, and Pi's shell tool has no limit of its own.
        """
        proc = self._open()
        timer = threading.Timer(timeout, proc.kill) if timeout else None
        if timer:
            timer.start()
        try:
            stream = self._records(proc, out)
            self._check_model(stream, proc, out)
            res = StageResult(prompt=text, start=time.time(), end=0)
            print("PROMPT:", text, file=out, flush=True)
            self._send(proc, {"id": "p", "type": "prompt", "message": text})
            for r in stream:
                t = r.get("type")
                if r.get("id") == "p":
                    disposition = (r.get("data") or {}).get("disposition")
                    print("ACCEPTED:", r.get("success"), disposition, r.get("error", ""), file=out, flush=True)
                    if disposition == "handled":
                        res.handled_by_extension = True
                        time.sleep(3)
                        break
                elif t == "tool_execution_start":
                    args = r.get("args", {})
                    detail = args.get("path") or args.get("command") or ""
                    print(
                        f"[{time.time() - res.start:6.0f}s] {r['toolName']} {str(detail)[:130]!r}", file=out, flush=True
                    )
                elif t == "tool_execution_end" and r.get("isError"):
                    msg = " ".join(c.get("text", "") for c in (r.get("result") or {}).get("content", []))
                    print("   tool error:", msg[:300].replace("\n", " "), file=out, flush=True)
                elif t == "message_end":
                    m = r["message"]
                    if m.get("role") == "assistant":
                        res.turns += 1
                        res.output_tokens += m.get("usage", {}).get("output", 0)
                        reply = "".join(c.get("text", "") for c in m["content"] if c.get("type") == "text")
                        if reply.strip():
                            res.last_reply = reply
                        if m.get("errorMessage"):
                            res.model_errors.append(m["errorMessage"])
                            print("   model error:", m["errorMessage"][:300], file=out, flush=True)
                    elif m.get("role") == "custom" and m.get("display"):
                        print("EXTENSION:", str(m.get("content"))[:1500], file=out, flush=True)
                elif t in ("compaction_start", "auto_retry_start"):
                    print(f"[{time.time() - res.start:6.0f}s] {t}", file=out, flush=True)
                elif t == "agent_settled":
                    break
            res.end = time.time()
            res.timed_out = bool(timeout) and res.seconds >= timeout - 1 and proc.poll() is not None
            status = "TIMED OUT" if res.timed_out else "DONE"
            print(
                f"{status} in {res.seconds:.0f}s, {res.turns} model replies, {res.output_tokens} output tokens",
                file=out,
            )
            print("----- last reply -----", file=out)
            print(res.last_reply[-3000:], file=out, flush=True)
            return res
        finally:
            if timer:
                timer.cancel()
            self._close(proc)
