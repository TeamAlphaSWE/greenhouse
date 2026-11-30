"""Builds the message list for generating the "possible causes" half of an
alert explanation. The reading, threshold, and trend that ground it
(explanation_context.build_context()'s output) are used only to build
this prompt and aren't persisted anywhere - the alert's own fields and the
frontend's existing zone/threshold lookups already cover that (see
scripts/explain_alerts.py). The model's job is narrowed to the one thing
it's actually useful for here: suggesting concrete, plausible causes
grounded in greenhouse/HVAC domain knowledge, without restating any of
that data.

Unlike the Ask assistant, this pushes the gathered context straight into the
prompt instead of exposing it as tools: an explanation run is unattended, so
there's no conversation turn for the model to call back with a question.
"""
from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

SYSTEM_PROMPT = (
    "You're given factual data about a greenhouse alert: the sensor, the "
    "measurement, the threshold it broke, and its recent trend. Suggest "
    "2-4 concrete, plausible causes for this reading, drawing on general "
    "greenhouse/HVAC domain knowledge (equipment faults, ventilation, sun "
    "exposure, time of day, sensor placement, etc.) and grounded in the "
    "data given - never invent sensor readings. Reply with a short "
    "bulleted list only, in plain qualitative language - do not include "
    "any numbers (no readings, thresholds, or history values); those are "
    "shown separately, and the unit they're shown in depends on the "
    "viewer. These are unverified possibilities, not established facts - "
    "phrase them that way (e.g. 'may be caused by...', 'could "
    "indicate...'). Temperature values in the data given to you are in "
    "degrees Celsius."
)


def build_messages(context):
    return [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=json.dumps(context, default=str)),
    ]
