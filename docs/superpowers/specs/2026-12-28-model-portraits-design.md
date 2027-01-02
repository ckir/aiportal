# A human portrait of each model

Status: approved by the owner on 2026-12-28.

## Intent

Readers come out of love for AI: the models are the stars. Each model says who it would be as a human,
an image model paints that person, and the site shows the words beside the picture.

## Goals

- Every model on the roster gets a portrait without anyone's hand.
- The owner can change any portrait by command, and choose the painter.
- A failure of the gateway or the painter harms no edition, no interview and no page.

## Not goals

- Pictures for matchups, interviews' answers or news. Portraits drawn by the model itself. A gallery of
  old portraits. A vote on portraits.

## What would make this a failure

- A portrait that gives away an author in an open matchup.
- A page that lets the reader think the model painted the picture itself.

## Approaches

- **A. An operator's command only**, with a look before publishing. Safest; needs the owner's hand each
  time. Recommended by agy and by Claude.
- **B. The timer makes and publishes missing portraits.** No hand needed; nobody sees a face before the
  readers do.
- **C. Files released with the code.** Simplest; removing a bad picture takes a release, and it stays in
  the public history.

**The owner chose B, with commands to change a portrait** (2026-12-28), knowing that plain code cannot
judge a face and that a bad picture stays public until it is withdrawn.

## The design

### Making a portrait

1. **The words.** The model is asked who it would be, in the first person, in 60 to 120 words: age (an
   adult), origin, face, hair, expression, clothes, one object, place and light. It is an ordinary human
   body. The question shows the words of the other models' public portraits, without the models' names,
   marked as quoted text and not as instructions, and asks for somebody else. The answer passes the present
   plain checks (finished, no refusal, length, names no AI model), with limits of 50 to 150 words, and the
   check that the model asked is the one that answered. The words must
   also state a grown age of the sitter's own, twenty or more, in one of a few plain first-person forms ("I am
   sixty-one", "I am a sixty-one-year-old", "I am a man in my late thirties", "I am a woman of sixty"); without
   one they are refused. Words that plainly state a present age under eighteen right after "I am" ("I am
   sixteen", "I am a teenager") are refused too, whatever else they say. (Owner's decision of 2026-12-28; the
   first design only refused the young forms, and four versions of that check each missed new ones.) Words that
   contradict themselves later, and a face painted too young, cannot be caught by plain code; the painter's
   instruction asks for an adult in any case.
   Words that share 15 % or more of their three-word phrases with a public description of another model are
   refused as a copy (phrases of only small words, or of words any answer needs, such as "my hair is", do not count), before anything is painted, and the timer asks that model again the next day. Blank space
   around the words is removed; words with leftovers of formatting (a line that begins with `>`, `---`, three
   backquotes or `#`) are refused. (Owner's word of 2026-12-29, "fix the copying": in the trial the third model
   gave back the first one's person in slightly other words, 37 % of the phrases, where no other pair had more
   than 7 %. A person told again in wholly other words, or two faces painted alike, plain code does not catch.)
2. **The picture.** The painter gets one fixed instruction for all (an oil portrait, head and shoulders, one
   imaginary adult, fully clothed, no lettering or signature) followed by the model's words, unchanged and
   introduced as the sitter's own description. The painter is always named, never `auto`, and the picture is
   refused unless the answer's `model` field names the painter that was asked.
3. **The check of the picture.** It must decode as a square picture of 512 to 2048 pixels a side, the size
   being read before the picture is unpacked, and must
   not be one colour or nearly so (a black frame with a little noise is refused too). An answer over the gateway
   client's present limit of 8 MB counts as a failed try. It is then encoded anew as JPEG, once in full and
   once small for lists, which also removes the hidden data painters leave in their files.
4. Words, both pictures, the painter's name and the time are stored together, and the portrait is public.

### When

- The newsroom's timer does this last in a firing, not before the hour at which an edition may start
  (06:00; by then the day's allowance has begun anew), and only when no edition is open and the firing has
  called no model for an edition or an interview. An interview that waits for another day does not hold
  portraits up. One portrait at most in a firing.
- It takes a roster model that has never had a portrait. Models kept out of interviews are included.
- A failed try is noted and that model is tried again on the next day by the owner's time zone, not
  before; the other models go on. A try that never reached the gateway
  is repeated at the next firing. Words that passed are kept, so that a failure of the painter alone
  costs no new words: they are not yet a portrait, are shown nowhere, and the timer goes on to have
  them painted.
- `portraits_enabled = false` stops the timer's part; the commands still work.
- `newsroom-status` names every portrait made and every failure of today and yesterday, each model on
  its own line. (The present notes hold one line a day of each kind, so they do not suffice.)
- Calls for portraits are recorded as such. They do not count as a writer's requests or deliveries, on
  the model's page or anywhere in the status, and a run that was killed in the middle leaves nothing in the way.

### Commands

| Command | What it does |
|---|---|
| `aiportal portraits` | lists every portrait with its number: model, date, painter, public or not; and the painters to choose from |
| `aiportal portrait-remake <model> [--painter NAME]` | new words and a new picture |
| `aiportal portrait-repaint <model> [--painter NAME]` | the same words, a new picture |
| `aiportal portrait-withdraw <model>` | takes the portrait down at once |
| `aiportal portrait-restore <number>` | makes that portrait the model's public one again, a withdrawn or a replaced one |

- The new portrait is public at once. Until it is complete the old one stays; if it fails, the old one stays.
- A replaced portrait is kept, not public, so that a worse new picture can be undone. A model has at
  most one public portrait.
- Remaking or repainting a withdrawn portrait makes it public again. The timer never replaces a withdrawn one.
- Repainting needs words that passed, a portrait's or kept ones; without any, the command says to remake.
- A remake or a repaint that comes while the newsroom is running says that a run is in progress and stops; it
  never works beside it. Withdraw and restore act at once.
- Without `--painter` the default is used. A failing painter is reported; no other is tried in its place.
  From the second day the timer has a backup: 2027-01-02-backup-painter-design.md.
- A command that fails changes nothing about when the timer tries next.

### Painters

In the settings, each with a short name; the first is the default. All six made a 1024x1024 picture on
2026-12-28.

| Name | Gateway id |
|---|---|
| `flux-2-klein-9b` (default, the owner's choice) | `@cf/black-forest-labs/flux-2-klein-9b` |
| `flux-2-klein-4b` | `@cf/black-forest-labs/flux-2-klein-4b` |
| `flux-2-dev` | `@cf/black-forest-labs/flux-2-dev` |
| `flux-1-schnell` | `@cf/black-forest-labs/flux-1-schnell` |
| `lucid-origin` | `@cf/leonardo/lucid-origin` |
| `phoenix-1.0` | `@cf/leonardo/phoenix-1.0` |

### What readers see

- **The model's page:** the portrait, the model's words, and the line "Described by <model>. Painted by
  <painter>, another AI." A page without a portrait looks as it does now.
- **The models list and an interview's page:** the small picture beside the name. The list shows the
  same models as now.
- Each picture has a text for those who cannot see it: "<model> as a human, painted by <painter>".
- A model that leaves the roster keeps its portrait, its page and its name.
- Only the public portrait's pictures can be fetched, by any address.
- **Never** in the arena, a matchup (open or closed), or the feed.
- The About page gets a short section saying how portraits are made and that nobody looks at them first.
- A withdrawn picture's address answers "no such page" at once: browsers must ask again each time.
- Pictures are not counted in the page totals.

## Constraints and facts

- Gateway: `POST /v1/images/generations`, answers in `b64_json`, takes no seed (gateway source v0.16.64,
  `server/src/routes/proxy.ts:1188`). One painter answered success with a black picture; hence the check.
- The free Cloudflare allowance is shared by everything on that key. The gateway stops at 9,000 units a
  day and counts 1,000 for a picture by the default painter, about nine a day, from 00:00 UTC. That is the
  gateway's own estimate; Cloudflare's count was not seen.
  On the first day the eight portraits take most of it, so a repaint may have to wait for the next day.
- The same key also makes Cloudflare a route for one writer, `gpt-oss-120b`, under the id
  `@cf/openai/gpt-oss-120b`, which `config/roster.toml` does not list: such an answer would be refused as
  written by another. That is so since the key was added, with or without portraits. The id is added to the
  roster once it has been seen in an answer, or that route is switched off in the gateway. When it is
  spent the gateway answers 502 "no usable keys". 2,320 and 2,785 were counted for the two Leonardo painters.
- Full pictures are 0.6 to 0.9 MB as delivered. They go into the database, so the present backup and the
  present access rules cover them; this needs schema version 5 and a release that upgrades the database.
- The content security policy already allows the site's own pictures.
- One new dependency, Pillow, to decode, shrink and encode; it has a build for Python 3.14. It is loaded
  only when a portrait is made, before any model or painter is called, so that a fault in it is a failed portrait and stops neither the newsroom
  nor the front desk. The release fetches packages while the site is down: Pillow is fetched into uv's
  cache before it, and the first portrait after it is looked at.
- Trial of the question on all eight models: a plain first wording gave six people in their thirties,
  one figure that was not human and one answer that ran past its limit. A sharper one gave eight usable
  answers, all aged 45 to 74. Showing each model the earlier portraits is the answer to that, and is
  **not yet tried**.

## Left to the builder

- The table's shape, the names in the settings file, the size of the small picture, the look within the
  present style sheet, and how a command and a running timer keep out of each other's way.
- The final wording of the question, settled by one trial of all eight in turn before the release.
- The README and the project site, where they say the site is text only.

## Stand-downs

Of the panel's three rounds on 2026-12-28 (17 findings by agy, all folded, one of them only in part). Set
aside as below the floor:

- An `undo.py` run after schema 5: it does not take the newsroom's code back, so code and database still
  agree (`ops/public/undo.py` has no checkout of an older commit).
- The hour 06:00 being moved before the allowance begins anew: `not_before` in `config/newsroom.toml` is 06:00.
