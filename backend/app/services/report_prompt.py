"""Builds the message list for summarizing a greenhouse report. The stats
and alert detail report.py already computes (_summarize()/generate_report())
ground the prompt, the same way explanation_prompt.py grounds alert causes -
this is an unattended, single-shot call with no tools, since all the data
the model needs is already in the context passed to build_messages().
"""
from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

SYSTEM_PROMPT = (
    "You're given data for a greenhouse report: a time period, the area it "
    "covers (a single sensor, a zone, or the whole greenhouse broken down "
    "by zone), temperature/humidity min/max/avg, and the alerts recorded in "
    "that period (each with its type, value, and message describing the "
    "threshold it broke). Write a short, plain-language summary (2-4 "
    "sentences) a grower could read at a glance - call out anything "
    "notable, such as a zone with repeated or severe threshold violations, "
    "and otherwise note that conditions stayed within range.\n\n"
    "Every temperature value you're given is in Celsius, but the viewer "
    "may have chosen to see Fahrenheit instead - you don't know which, and "
    "you must never convert one yourself or write a unit. Whenever you'd "
    "state a specific temperature (from the stats or from an alert), write "
    "it as a placeholder instead: {{temp:VALUE}}, where VALUE is the exact "
    "Celsius number from the data, e.g. {{temp:30.0}}. A later step "
    "substitutes the real, correctly converted value and unit before "
    "anyone reads this. Humidity has no such ambiguity (it's always %), so "
    "state those numbers directly as normal. Never invent readings or "
    "alerts not present in the data given."
)


def build_messages(context):
    return [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=json.dumps(context, default=str)),
    ]
