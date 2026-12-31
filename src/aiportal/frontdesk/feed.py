"""The RSS document, in English or Greek: each published matchup when it opens and again with its results, and each
interview."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from datetime import datetime
from email.utils import format_datetime

from aiportal.frontdesk import texts
from aiportal.frontdesk.config import FrontDeskConfig
from aiportal.frontdesk.interview_store import InterviewLine
from aiportal.frontdesk.store import MatchupView
from aiportal.roster import Roster

_MATCHUPS = 50
INTERVIEWS = 20
# What XML 1.0 does not allow; ElementTree writes it out all the same, and no reader can parse the result.
# Also U+007F to U+009F: XML allows them, but they are controls and no text of a feed.
_NOT_XML = re.compile("[^\t\n\r\x20-\x7e\xa0-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def display_name(roster: Roster, editor_id: str, stored: Mapping[str, str]) -> str:
    """The roster's name; for a model that has left it, the stored one; else the id."""
    editor = roster.get(editor_id)
    return stored.get(editor_id, editor_id) if editor is None else editor.display_name


def _listed(names: Sequence[str], language: str) -> str:
    *others, last = names
    return texts.text("feed_listed", language, names=", ".join(others), last=last) if others else last


def _wording(en: str, el: str | None, language: str) -> str:
    """The stored wording in `language`: English where no Greek is stored."""
    return el if language == "el" and el else en


def _results(view: MatchupView, config: FrontDeskConfig, roster: Roster, stored: Mapping[str, str],
             language: str) -> str:
    names = [display_name(roster, entry.editor_id, stored) for entry in view.entries]
    total = sum(entry.votes for entry in view.entries)
    most = max(entry.votes for entry in view.entries)
    top = [name for name, entry in zip(names, view.entries) if entry.votes == most]
    if total < config.min_votes_per_matchup:
        outcome = texts.text("too_few", language)
    elif len(top) > 1:
        outcome = texts.text("feed_tied", language, names=_listed(top, language))
    else:
        outcome = texts.text("feed_favourite", language, name=top[0], votes=most, total=total)
    return texts.text("feed_written_by", language, names=_listed(names, language), outcome=outcome)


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
          stored: Mapping[str, str], interviews: Sequence[InterviewLine] = (), language: str = "en") -> bytes:
    """`matchups`: the published ones, newest first. `interviews`: the visible ones, newest first. Items
    are written newest first. No entry's or answer's text goes into the feed, and no author of an open
    matchup. The Greek document links to the Greek pages, so its identifiers are its own."""
    site = f"{config.site_url}/el" if language == "el" else config.site_url
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    _add(channel, "title", "aiportal")
    _add(channel, "link", f"{site}/" if language == "el" else site)
    _add(channel, "description", texts.text("banner", language))
    if language == "el":  # the English document stays as it was before there was a Greek one
        _add(channel, "language", language)
    items: list[tuple[str, str, str, datetime, str]] = []  # the arguments of `_item` after the channel
    for view in matchups[:_MATCHUPS]:
        link = f"{site}/matchup/{view.id}"
        prompt = _wording(view.prompt_text, view.prompt_text_el, language)
        items.append((link, "open", texts.text("feed_new", language, prompt=prompt), view.published_at,
                      texts.text("feed_invitation", language)))
        if view.closed(now):
            items.append((link, "results", texts.text("feed_results", language, prompt=prompt), view.voting_closes_at,
                          _results(view, config, roster, stored, language)))
    for line in interviews[:INTERVIEWS]:
        title = texts.text("interview_with", language, name=line.display_name)
        items.append((f"{site}/interviews/{line.id}", "interview",
                      f"{title}: {_wording(line.group_title, line.group_title_el, language)}", line.published_at,
                      texts.text("feed_signed", language)))
    # By date alone: the sort is stable, so items of one date keep the order they were built in.
    for item in sorted(items, key=lambda item: item[3], reverse=True):
        _item(channel, *item)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)
