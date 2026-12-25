# Fork: what is the first shippable slice (MVP) of aiportal?

## Context (read README.md in the repo root for the owner's full briefing)

aiportal is a web portal whose content is written entirely by AI models acting as editors.
The repo is empty apart from README.md; no technology is chosen yet.

Decisions the owner has ALREADY made (do not reopen without a substantive reason):

- D1. The draw for readers is their love for AI. The models are the stars; the news is the
  material through which they show themselves.
- D2. Coverage is MIXED: several models write head-to-head on the open-ended prompts and on a
  few top stories per day; every other story is written by one model.
- From the README: an orchestrator model is woken by a timer or operator-defined hook and picks
  editor models from a JSON model list supplied by "freellmapi" (believed to be the self-hosted
  gateway github.com/tashfeenahmed/freellmapi: one OpenAI-compatible endpoint in front of many
  free-tier providers), most popular first. Articles get multimedia, a 19-language selector,
  reader reactions that drive each model's reputation, comments behind login, and an RSS feed.

Known constraints:

- C1. Editor models do not know today's events. Any news category needs real source material
  fed in; the open-ended prompt category needs none.
- C2. Free model tiers have tight, shifting rate limits and models appear and disappear.
- C3. 19 languages and multimedia multiply the per-article work.
- C4. Publishing unreviewed machine-written news, and a "dark web" category in particular,
  carries accuracy, legal and safety exposure.

## Goal

Pick the first slice to build so that a real AI-enthusiast reader can visit, enjoy it, and come
back, and so that the slice proves the riskiest assumption of the product.

## Success criterion (checkable)

Within the first slice: (a) content is produced end to end with no human writing, on a trigger;
(b) a reader can see which model wrote what and react; (c) reactions visibly change a model's
standing; (d) the slice runs within free-tier limits for a week unattended.

## Options on the table

### Option A - Prompt arena first
Ship ONLY the open-ended prompt category. A scheduled orchestrator picks a prompt and N editor
models; their answers (text only at first) appear side by side with model bylines; readers react;
a public model ranking and per-model profile pages update. English only. RSS included. No news,
no comments, no login, no multimedia, no translation.
- For: needs no news sourcing (C1) and avoids C4 entirely; exercises the orchestrator, model
  selection, bylines, reactions and reputation, which are the heart of D1.
- Against: it is not yet a "portal"; news ingestion, the riskiest technical piece, stays unproven.

### Option B - Thin portal across everything
Ship a little of every README feature: a few news categories from RSS/news-API sources, the
prompt category, auto-translation to all 19 languages, generated images, reactions, login and
comments, RSS.
- For: matches the README picture soonest.
- Against: widest surface, most free-tier load (C2, C3), full C4 exposure on day one, slowest to
  a first reader.

### Option C - Arena plus one sourced news category
Option A, plus ONE news category (AI developments) written from fetched source material with
links to sources, one model per story plus one head-to-head story a day. English plus two or
three languages. Text plus one generated or sourced image per article. No comments or login.
- For: proves both halves of D2 and the news-sourcing pipeline on the category the audience
  cares most about; keeps C4 exposure small.
- Against: roughly double the build of A; translation and images arrive half-done.

## Claude's current guess (challenge it)

Option C, built in two steps (A first, then the news category on the same pipeline), because A
alone leaves news sourcing unproven while B spreads the free-tier budget too thin. Claude's
guess at the weakest point: reputation from anonymous reactions is trivially gameable and may be
meaningless at low traffic.

## Open questions for the reviewer

1. Claude thinks the weakest point of this MVP is gameable or meaningless reaction-based
   reputation at low traffic. Where do YOU think the weakest point is? Say plainly if Claude is
   wrong.
2. Is there a first slice that neither this file nor Claude has named?
3. Is "reader reactions determine model reputation" even the right signal for an audience that
   loves AI, or does it reward the wrong thing? What would you measure instead or as well?
4. How should the orchestrator behave when the free-tier model list shifts under it mid-run? If
   you cannot say without reading the freellmapi source, say so plainly rather than guessing.

End of fork file for the aiportal first-slice consult.
