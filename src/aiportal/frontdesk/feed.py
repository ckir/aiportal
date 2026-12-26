"""The RSS document: each published matchup when it opens and again with its results, and each interview."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from datetime import datetime
from email.utils import format_datetime

from aiportal.frontdesk.config import FrontDeskConfig
from aiportal.frontdesk.interview_store import InterviewLine
from aiportal.frontdesk.store import MatchupView
from aiportal.roster import Roster

_MATCHUPS = 50
INTERVIEWS = 20
# What XML 1.0 does not allow; ElementTree writes it out all the same, and no reader can parse the result.
_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_AI_LINE = "Everything on this site is written by AI models."
_INVITATION = "Read the answers and vote. Authors are shown after you vote or skip, or when voting closes."
_SIGNED = "A signed interview: the model answers under its own name."


def display_name(roster: Roster, editor_id: str, stored: Mapping[str, str]) -> str:
    """The roster's name; for a model that has left it, the stored one; else the id."""
    editor = roster.get(editor_id)
    return stored.get(editor_id, editor_id) if editor is None else editor.display_name


def _listed(names: Sequence[str]) -> str:
    *others, last = names
    return f"{', '.join(others)} and {last}" if others else last


def _results(view: MatchupView, config: FrontDeskConfig, roster: Roster, stored: Mapping[str, str]) -> str:
    names = [display_name(roster, entry.editor_id, stored) for entry in view.entries]
    total = sum(entry.votes for entry in view.entries)
    most = max(entry.votes for entry in view.entries)
    top = [name for name, entry in zip(names, view.entries) if entry.votes == most]
    if total < config.min_votes_per_matchup:
        outcome = "Not enough votes to count."
    elif len(top) > 1:
        outcome = f"The vote was tied between {_listed(top)}."
    else:
        outcome = f"{top[0]}'s answer was the favourite with {most} of {total} counted votes."
    return f"Written by {_listed(names)}. {outcome}"


def _add(parent: ET.Element, tag: str, text: str) -> ET.Element:
    element = ET.SubElement(parent, tag)
    element.text = _NOT_XML.sub("", text)
    return element


def _item(channel: ET.Element, link: str, fragment: str, title: str, moment: datetime, description: str) -> None:
    item = ET.SubElement(channel, "item")
    _add(item, "guid", f"{link}#{fragment}").set("isPermaLink", "false")
    _add(item, "title", title)
    _add(item, "link", link)
    _add(item, "pubDate", format_datetime(moment))
    _add(item, "description", description)


def build(matchups: Sequence[MatchupView], *, config: FrontDeskConfig, roster: Roster, now: datetime,
          stored: Mapping[str, str], interviews: Sequence[InterviewLine] = ()) -> bytes:
    """`matchups`: the published ones, newest first. `interviews`: the visible ones, newest first. Items
    are written newest first. No entry's or answer's text goes into the feed, and no author of an open
    matchup."""
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    _add(channel, "title", "aiportal")
    _add(channel, "link", config.site_url)
    _add(channel, "description", _AI_LINE)
    items: list[tuple[str, str, str, datetime, str]] = []  # the arguments of `_item` after the channel
    for view in matchups[:_MATCHUPS]:
        link = f"{config.site_url}/matchup/{view.id}"
        items.append((link, "open", f"New matchup: {view.prompt_text}", view.published_at, _INVITATION))
        if now >= view.voting_closes_at:
            items.append((link, "results", f"Results: {view.prompt_text}", view.voting_closes_at,
                          _results(view, config, roster, stored)))
    for line in interviews[:INTERVIEWS]:
        items.append((f"{config.site_url}/interviews/{line.id}", "interview",
                      f"Interview with {line.display_name}: {line.group_title}", line.published_at, _SIGNED))
    # By date alone: the sort is stable, so items of one date keep the order they were built in.
    for item in sorted(items, key=lambda item: item[3], reverse=True):
        _item(channel, *item)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)
