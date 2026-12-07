"""Instant commands: phrases Jarvis acts on straight away, without asking the AI.

They're faster and always reliable ("close yourself", "light system diagnostics", "run sfc diag",
"house party protocol"...). Anything that isn't one of these goes to the AI as usual,
which can call the same tools for any other wording.
"""

import re

FILLER = r"(?:please|now|for me|right now|thanks|thank you|if you would|if you could)"


def normalize(text, name="jarvis"):
    t = text.lower()
    # "S.F.C." / "s f c" -> "sfc", "D.I.S.M." -> "dism", "check disk" spelled any way
    t = re.sub(r"\b((?:[a-z]\.){2,}[a-z]?)\.?", lambda m: m.group(1).replace(".", ""), t)
    t = re.sub(r"\bs\s?f\s?c\b", "sfc", t)
    t = re.sub(r"\bd\s?i\s?s\s?m\b|\bdsm\b", "dism", t)
    t = re.sub(r"\bdiags?\b|\bdiagnostics?\b|\bdiagnosis\b", "diagnostics", t)
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    for _ in range(2):  # "hey jarvis, could you please ..." -> "..."
        t = re.sub(rf"^(?:hey |ok |okay )?(?:{re.escape(name.lower())}|jarvis)\b ?", "", t)
        t = re.sub(r"^(?:can you |could you |would you |will you |i want you to |go ahead and |please |just )+", "", t)
        t = re.sub(rf"(?: {FILLER})+$", "", t).strip()
    return t


class Commands:
    def __init__(self, cfg, toolbox, host):
        self.cfg, self.toolbox, self.host = cfg, toolbox, host

    def _patterns(self):
        me = rf"(?:yourself|{re.escape(self.cfg['name'].lower())}|jarvis)"
        t = self.toolbox
        diag = lambda kind: (lambda m: t.run("diagnostics_scan", {"kind": kind}))
        return [
            # what Jarvis can do (the same list as /help)
            (r"^(?:help|help me|what can you do|what are your (?:commands|abilities)|what commands do you (?:know|have)"
             r"|(?:list|show me) (?:your |all |the )?commands)$", lambda m: self.host.slash.handle("/help")),
            # Jarvis itself
            (rf"^(?:close|shut down|shutdown|exit|quit|turn off|power down|kill|terminate) {me}$|^(?:power down|self destruct)$",
             lambda m: self.host.control("quit")),
            (rf"^(?:restart|reboot|reload|reset) {me}$", lambda m: self.host.control("restart")),
            (r"^(?:mute|turn off) your (?:mic|microphone)$", lambda m: self.host.control("mute_microphone")),
            # diagnostics
            (r"\b(?:diagnostics (?:status|progress)|how(?:'s| is| are) (?:the )?(?:diagnostics|scan)s?(?: going)?)\b",
             lambda m: t.diagnostics.status() or "No diagnostics are running."),
            (r"\b(?:light|quick|basic) (?:system )?diagnostics\b", diag("light")),
            (r"\b(?:deep|full|thorough|complete) (?:system )?diagnostics\b", diag("deep")),
            (r"^(?:run |start |do )?(?:an? |the )?(?:sfc|system file check(?:er)?)(?: scan| check| diagnostics| scannow)?$"
             r"|\bsfc (?:scan|diagnostics|scannow)\b", diag("sfc")),
            (r"^(?:run |start |do )?(?:an? |the )?dism(?: scan| check| repair| diagnostics| restore health)?$"
             r"|\bdism (?:scan|diagnostics|repair)\b", diag("dism")),
            (r"\b(?:chkdsk|check ?disk|(?:disk|drive) (?:check|diagnostics|scan))\b", diag("disk")),
            (r"\b(?:network|internet|connection|wi ?fi) (?:diagnostics|check|test)\b"
             r"|^(?:test|check) (?:my |the )?(?:internet|connection|network|wi ?fi)$", diag("network")),
            (r"^(?:run )?(?:system )?diagnostics$", diag("light")),
            # "remember that my sister is called Mia": straight into memory (small AIs sometimes only *say* they will)
            (r"^(?:please )?(?:remember|don't forget|keep in mind)(?: that)? (?!to |when |what |where |how |who |why |if )(.+)$",
             lambda m: self._remember()),
            # status and the screen
            (r"^(?:system status|status report|(?:run |give me )?(?:a )?(?:system )?status report"
             r"|how(?:'s| is) (?:my |the )?(?:pc|computer|system|laptop)(?: doing)?)$",
             lambda m: t.run("system_status", {"what": "overview"})),
            (r"^(?:take (?:a )?)?screen ?shot$|^capture (?:the |my )?screen$", lambda m: t.run("screenshot", {})),
            (r"^(?:minimi[sz]e (?:everything|all(?: windows)?|all the windows)|show (?:me )?(?:the )?desktop)$",
             lambda m: t.run("windows", {"action": "minimize_all"})),
            (r"^(?:restore|bring back) (?:all )?(?:the )?windows$", lambda m: t.run("windows", {"action": "restore_all"})),
            (r"^(?:cancel|abort|stop) (?:the )?(?:shutdown|shut down|restart)$", lambda m: t.run("power", {"action": "cancel"})),
            (r"^lock (?:the |my )?(?:pc|computer|screen|laptop|workstation)$", lambda m: t.run("power", {"action": "lock"})),
            # protocols: "house party protocol", "engage lockdown protocol"
            (r"^(?:engage |activate |initiate |run |start |execute |begin )?(?:the )?(.+?) protocol$",
             lambda m: t.run("run_protocol", {"name": m.group(1)})),
        ]

    def _remember(self):
        """Keep the user's own words, with their capitals ("my sister is called Mia")."""
        m = re.search(r"(?:remember|don't forget|keep in mind)(?: that)?[ ,:]+(.+)", self._said, re.I | re.S)
        said = (m.group(1) if m else self._said).strip().rstrip(".!")
        kept = [self.toolbox.memory.add(f[:1].upper() + f[1:])  # "X, and that Y" is two things
                for f in re.split(r",? and that ", said, flags=re.I) if f.strip()]
        return "Got it, I'll remember that." if any(kept) else "Remember what?"

    def _hologram_patterns(self):
        h = lambda action: (lambda m: self.host.hologram("change", action))  # noqa: E731
        return [
            (r"^(?:close|hide|dismiss|clear) (?:the )?hologram$", h("close")),
            (r"^(?:explode|exploded view|blow it up|take it apart|pull it apart)(?: it| the hologram| the model)?$", h("explode")),
            (r"^(?:assemble|reassemble|put it (?:back )?together|collapse)(?: it| the hologram)?$", h("assemble")),
            (r"^(?:spin|rotate|turn) (?:it|the hologram|the model)(?: around)?$", h("spin it")),
            (r"^(?:stop (?:spinning|rotating|turning)|hold (?:it )?still|freeze)(?: it)?$", h("stop spinning")),
            (r"^(?:reset|centre|center) (?:the )?view$", h("reset view")),
            (r"^(?:focus|zoom(?: in)?|look|close in) (?:in )?on .+$"
             r"|^(?:unfocus|stop focusing|show (?:me )?everything|zoom (?:back )?out)$",
             lambda m: self.host.hologram("change", m.group(0))),
        ]

    def handle(self, text):
        """Returns (command name, reply) if the text is an instant command, else None."""
        t = normalize(text, self.cfg["name"])
        if not t:
            return None
        self._said = text
        patterns = self._patterns()
        if self.host.hologram_open():
            patterns = self._hologram_patterns() + patterns
        for pattern, action in patterns:
            m = re.search(pattern, t)
            if m:
                return t, action(m)
        return None
