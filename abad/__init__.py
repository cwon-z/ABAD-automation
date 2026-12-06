"""ABAD 자막2 deck automation.

Reads the weekly 아바드 주일 자료 hub in Notion, builds the 자막2 PowerPoint deck
(경배와찬양 prompter, 광고 slides, 기도찬양 prompter) and writes a report.
An AI model reads the sheet music, and shortens a 광고 title only when the rules can't make it
fit on one line; everything else is deterministic.
"""

__version__ = "1.0.0"
