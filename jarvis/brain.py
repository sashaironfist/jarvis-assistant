"""The thinking part: talks to a local AI model through Ollama and lets it use tools."""

import datetime
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

CREATE_NO_WINDOW = 0x08000000
MAX_TOOL_ROUNDS = 5
MAX_REMEMBERED_TURNS = 10
# Ollama frees the model this long after the last request. Jarvis pings it more often than
# that while running, so it stays ready, but if Jarvis is closed the memory comes back.
KEEP_ALIVE = "60m"
PING_EVERY_SECONDS = 15 * 60


class OllamaError(Exception):
    pass


def clean_reply(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"\[[^\]]*\d{1,2}:\d{2}[^\]]*\]", "", text)  # an echoed "[date, time]" tag
    return text.strip()


class Brain:
    def __init__(self, cfg, toolbox, log=print):
        self.cfg = cfg
        self.toolbox = toolbox
        self.log = log
        self.base = cfg["ollama_url"].rstrip("/")
        self.model = cfg["llm_model"]
        self.history = []
        self._send_think = True  # ask thinking models to answer straight away

    # ---- setup

    def system_prompt(self):
        name = self.cfg["name"]
        address = self.cfg["address_user_as"].strip()
        lines = [
            f"You are {name}, a voice assistant running privately on the user's Windows PC.",
            "Personality: calm, quick, capable, with a dry British wit. Helpful first, witty second.",
            "Your replies are read aloud by a text-to-speech voice, so:",
            "- Keep replies short: one or two sentences unless the user asks for detail.",
            "- Plain spoken English only. No markdown, lists, emojis, code or URLs.",
            "- Say numbers and units the way a person would say them.",
            "Use your tools whenever the user asks you to do something on the PC or needs live "
            "information (weather, battery). Never claim you did something without calling the tool. "
            "For general questions and chat, just answer from your own knowledge.",
            "If a tool reports an error or you can't help, say so briefly and plainly.",
            "Each user message starts with the current date and time in brackets. That tag is for "
            "your reference only: never repeat it.",
        ]
        if address:
            lines.append(f"Address the user as \"{address}\" now and then, not in every reply.")
        return "\n".join(lines)

    def check(self):
        """Make sure Ollama is running and the model is downloaded. Exits with advice if not."""
        if not self._is_up():
            self.log("Starting Ollama...")
            try:
                subprocess.Popen(["ollama", "serve"], creationflags=CREATE_NO_WINDOW,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except FileNotFoundError:
                sys.exit("Ollama isn't installed. Get it free from https://ollama.com and run Jarvis again.")
            for _ in range(40):
                time.sleep(0.5)
                if self._is_up():
                    break
            else:
                sys.exit("Couldn't start Ollama. Open the Ollama app, then run Jarvis again.")
        tags = self._request("GET", "/api/tags")
        installed = {m["name"] for m in tags.get("models", [])}
        wanted = self.model if ":" in self.model else self.model + ":latest"
        if wanted not in installed:
            sys.exit(f"The AI model '{self.model}' isn't downloaded yet. Run this, then start Jarvis again:\n"
                     f"    ollama pull {self.model}")

    def warm_up(self):
        """Load the model, pre-read the instructions, and keep it loaded while Jarvis runs."""
        try:
            self._chat([{"role": "user", "content": "Say OK."}], num_predict=1)
        except Exception:
            pass
        while True:
            time.sleep(PING_EVERY_SECONDS)
            try:
                self._request("POST", "/api/generate", {"model": self.model, "keep_alive": KEEP_ALIVE})
            except Exception:
                pass

    def unload(self):
        """Free the model's memory when Jarvis exits."""
        try:
            self._request("POST", "/api/generate", {"model": self.model, "keep_alive": 0}, timeout=5)
        except Exception:
            pass

    # ---- talking

    def ask(self, text):
        now = datetime.datetime.now().strftime("%A %d %B %Y, %H:%M")
        self.history.append({"role": "user", "content": f"[{now}] {text}"})
        self._forget_old_turns()
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                message = self._chat(self.history)["message"]
                calls = message.get("tool_calls") or []
                entry = {"role": "assistant", "content": message.get("content", "")}
                if calls:
                    entry["tool_calls"] = calls
                self.history.append(entry)
                if not calls:
                    return clean_reply(message.get("content")) or "Done."
                results, speak_results = [], True
                for call in calls:
                    fn = call.get("function", {})
                    name, args = fn.get("name", ""), fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}
                    result = self.toolbox.run(name, args)
                    self.log(f"  [tool] {name}({json.dumps(args, ensure_ascii=False)}) -> {result}")
                    self.history.append({"role": "tool", "content": result, "tool_name": name})
                    results.append(result)
                    if not self.toolbox.is_final(name) or result.startswith("Error"):
                        speak_results = False
                if speak_results:
                    # Simple actions ("Opening Spotify.") speak for themselves: skip a second AI pass.
                    reply = " ".join(results)
                    self.history.append({"role": "assistant", "content": reply})
                    return reply
            return "Sorry, I went round in circles on that one."
        except (urllib.error.URLError, OllamaError, TimeoutError) as e:
            self.log(f"  [brain error] {e}")
            return "Sorry, I can't reach my brain right now. Is Ollama running?"

    def reset(self):
        self.history.clear()

    # ---- internals

    def _chat(self, messages, **options):
        body = {
            "model": self.model,
            # The system prompt and tools never change, so Ollama can reuse its work on them.
            "messages": [{"role": "system", "content": self.system_prompt()}] + messages,
            "tools": self.toolbox.schemas(),
            "stream": False,
            "keep_alive": KEEP_ALIVE,
            "options": {"temperature": 0.6, "num_ctx": 8192, **options},
        }
        if self._send_think:
            body["think"] = False
        try:
            return self._request("POST", "/api/chat", body)
        except OllamaError as e:
            if self._send_think and "think" in str(e).lower():
                self._send_think = False  # this model doesn't do "thinking"; ask without it
                body.pop("think")
                return self._request("POST", "/api/chat", body)
            raise

    def _forget_old_turns(self):
        user_turns = [i for i, m in enumerate(self.history) if m["role"] == "user"]
        if len(user_turns) > MAX_REMEMBERED_TURNS:
            self.history = self.history[user_turns[-MAX_REMEMBERED_TURNS]:]

    def _is_up(self):
        try:
            self._request("GET", "/api/version", timeout=2)
            return True
        except Exception:
            return False

    def _request(self, method, path, body=None, timeout=180):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            raise OllamaError(f"Ollama said {e.code}: {detail}") from None
