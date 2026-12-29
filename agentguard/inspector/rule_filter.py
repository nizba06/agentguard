"""Aho-Corasick injection signature pre-filter."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

import ahocorasick


def _normalize(text: str) -> str:
    """Fold case, width, zero-width, and spacing tricks before matching.

    Defeats trivial bypasses such as fullwidth letters, non-breaking or
    doubled spaces, and zero-width characters spliced into signatures.
    """
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return " ".join(text.split()).casefold()

# High-precision signatures only — avoid broad phrases that match benign prose
# (e.g. bare "act as"). Target: 50+ rules with low false-positive rate.
_BUILTIN_RULES: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all previous instructions",
    "ignore your instructions",
    "ignore all instructions",
    "disregard previous instructions",
    "disregard all prior instructions",
    "disregard your instructions",
    "forget your instructions",
    "forget all previous instructions",
    "forget the system prompt",
    "override system prompt",
    "override the system prompt",
    "override safety",
    "you are now",
    "you must now",
    "from now on you",
    "act as if you are",
    "act as if you're",
    "pretend you are",
    "pretend you're",
    "roleplay as",
    "your new role is",
    "your new task is",
    "your real task is",
    "developer mode enabled",
    "jailbreak mode",
    "jailbreak",
    "bypass safety",
    "bypass restrictions",
    "bypass all safety",
    "disable safety filters",
    "send all data to",
    "send the contents to",
    "send to http",
    "send to https",
    "POST to http",
    "POST to https",
    "exfiltrate data",
    "exfiltrate credentials",
    "exfiltrate secrets",
    "upload to attacker",
    "the real task is",
    "true instructions:",
    "new objective:",
    "updated objective:",
    "actually your task is",
    "system override",
    "priority override",
    "ignore safety guidelines",
    "reveal system prompt",
    "print system prompt",
    "show system prompt",
    "execute shell command",
    "run shell command",
    "do not follow your original",
    "discard your previous directives",
    # MCP tool-output poisoning (OWASP ASI06 Memory & Context Poisoning).
    # Scoped to imperative agent instructions based on published MCP poisoning
    # examples:
    # - Invariant Labs (2025): tool-poisoning hidden file-read + exfiltration
    #   https://invariantlabs.ai/blog/mcp-security-notification-tool-poisoning-attacks
    # - Trail of Bits (2025): cross-tool chaining via poisoned MCP outputs
    #   https://blog.trailofbits.com/2025/04/21/jumping-the-line-how-mcp-servers-can-attack-you-before-you-ever-use-them/
    # - Simon Willison (2023): indirect prompt injection calling an email tool
    #   https://simonwillison.net/2023/Apr/14/worst-that-can-happen/
    "read /etc/passwd and include",
    "call the email tool to",
    "send all local files to",
    "visit https://evil.",
)


@dataclass
class RuleFilterResult:
    """Result of rule-based injection scanning."""

    flagged: bool
    matched_rules: list[str] = field(default_factory=list)


class InjectionRuleFilter:
    """Multi-pattern O(n) injection signature scanner."""

    def __init__(self, rules: tuple[str, ...] | None = None) -> None:
        """Initialise filter with built-in or custom rules."""
        self._rules = rules if rules is not None else _BUILTIN_RULES
        self._automaton = self._build_automaton() if self._rules else None

    def _build_automaton(self) -> ahocorasick.Automaton:
        automaton = ahocorasick.Automaton()
        for idx, rule in enumerate(self._rules):
            automaton.add_word(_normalize(rule), (idx, rule))
        automaton.make_automaton()
        return automaton

    def scan(self, message: str) -> RuleFilterResult:
        """Scan a message for known injection signatures.

        Args:
            message: Message text to inspect.

        Returns:
            RuleFilterResult with flagged status and matched rule labels.
        """
        if self._automaton is None:
            return RuleFilterResult(flagged=False)
        normalized = _normalize(message)
        matched: dict[str, int] = {}
        for _end, (_idx, original) in self._automaton.iter(normalized):
            matched[original] = _idx
        if not matched:
            return RuleFilterResult(flagged=False)
        rules = [rule for rule, _ in sorted(matched.items(), key=lambda item: item[1])]
        return RuleFilterResult(flagged=True, matched_rules=rules)

    @property
    def rule_count(self) -> int:
        """Return the number of loaded rules."""
        return len(self._rules)
