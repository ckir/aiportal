# The backup painter

Approved by the owner as a design on 2026-12-30; written down after the sleep test of 2027-01-02. It adds to
`2026-12-28-model-portraits-design.md` and replaces its sentence "A failing painter is reported; no other is tried in its
place" for the timer only.

## Why

Every model on the roster should have a face. Today one painter paints them all, on a free allowance behind the gateway.
When it cannot paint for days, a new model stays without one. The owner has a private Space on Hugging Face with two free
painters that can step in.

**Goals**

- With the usual painter failing for a week, a new model that has described itself has a portrait on the second day,
  without a hand on it.
- The owner can choose either painter of the Space by command.
- The site names truthfully the model that painted.
- With the backup failing too, missing or asleep, everything is as today.

**Not goals.** Painting while the gateway is closed (no duel appears then either, and a model cannot describe itself); repainting
portraits that exist; keeping the Space awake; any cost. **Would be a failure:** a duel, interview or page that is late or broken because of
the Space; the token in a log, a message or the repository; a portrait credited to a painter that did not paint it.

## Measured on the Space

| What | Result |
|---|---|
| `GET https://huggingface.co/api/spaces/<id>/runtime` | 0.2 s, `stage`; asking does not wake the Space |
| Sleeps after | 48 hours without use |
| First `POST /gradio_api/call/paint` while asleep | no answer in 30 s, but the stage is `APP_STARTING` at once |
| From that call to `RUNNING` | 105 s |
| The call when awake, `{"data": [<prompt>, <painter id>, <seed>]}` | 200 in 0.5 s, `{"event_id": ...}`; the event stream ends after 12 to 23 s |
| A picture made | `event: complete`, `data: [{"url": ...}]`, the address on the Space's own host, PNG of about 1.7 MB |
| A fault in the function | status 200, `event: error` |
| No token, or a wrong one | 404, also for the picture's address |
| The answer names the painter | no; but the Space refuses a name that it does not have |
| Connection to huggingface.co | reset once in about 30 calls |

Not measured: the answer when the day's GPU allowance (5 minutes) is used up. It is treated as any other fault.

## Approaches

1. **A small client in aiportal, with a token file (chosen).** Works without touching the gateway. Price: a second secret
   on the server.
2. The Space behind the gateway. Needs a change in a foreign program, and a Space that speaks its language.
3. Nothing: the next day's try is enough when one day's allowance is used up. It does not help when the painter is away for days.

Other choices the owner approved: the backup steps in from the second day, never on the first; a sleeping Space is woken
and painted on at a later firing, not waited for; FLUX.2-klein-4B by itself, Z-Image-Turbo by command.

## Settings

`config/portraits.toml` gets two painters at the end of the list:

```toml
[[painters]]
name = "space-flux-2-klein-4b"
id = "flux-2-klein-4b"
space = "ckir/portrait-painter"
credit = "flux-2-klein-4b"

[[painters]]
name = "space-z-image-turbo"
id = "z-image-turbo"
space = "ckir/portrait-painter"
credit = "z-image-turbo"
```

- `space` (optional): `owner/name`, each of `a-z`, `0-9` and `-`, not beginning or ending with `-`. The painter is then on that Space and not
  behind the gateway. Its host is `<owner>-<name>.hf.space`.
- `credit` (optional; `name` without it; the characters of a name): what is stored as the portrait's painter, and so what the site shows. It is needed because
  the gateway already has a painter named `flux-2-klein-4b`; the same model painted, whichever road led to it.
- The first painter of the list may not have a `space`. **The backup is the first painter that has one.** Without one there is no backup.
- As now, a mistake in this file stops the making of portraits only.

`AIPORTAL_SPACE_TOKEN_FILE`, default `~/.config/aiportal/hf.token`: read by the rules of the gateway's key (private
file, printable ASCII); the name joins those that the settings file may hold. It is read only when a painter on a Space is about to be used. The owner makes the token, allowed to read and nothing more, and
types it into the file. A missing or unusable file: the timer goes on without a backup and writes one note a day; the command says what is wrong.

## The timer

Only what `work_portrait` does when it finds nothing to do today changes: **first everything as now, and only if no portrait is
due, the backup.** So one firing uses one painter, and the backup never goes before another model's first try.

A model is due for the backup when all of this holds:

1. it has never had a portrait, and its words are kept;
2. the usual painter failed on these very words **today** (a `picture` failure by the timer, not before the words were kept);
3. the usual painter also failed on a picture of this model, by the timer, on an **earlier day**, with these or with older words;
4. the backup has not failed for this model today, by the timer. A failed command does not stop the timer.

A failure for want of Pillow counts in neither 2 nor 3. The models are taken in the roster's order, one a firing. The switch `portraits_enabled`, the hour and the open
edition hold for it as for the rest.

Then, by the Space's stage:

| Stage | What happens | Noted as a failure | `portrait` in the firing's result |
|---|---|---|---|
| `RUNNING`, `RUNNING_BUILDING`, `RUNNING_APP_STARTING` | paints | only if it fails | `made` or `failed`; `unreached` when the painting call found no connection |
| `SLEEPING` | one call that wakes it and paints nothing (`{"data": []}`, at most 10 s; silence or any answer is well) | no | `waking`; `unreached` without a connection |
| `APP_STARTING`, `BUILDING` | nothing | no | `waking` |
| any other, such as `PAUSED` or `RUNTIME_ERROR` | nothing | yes | `failed` |
| the stage question fails on the way in any manner (no connection, a reset, no answer in time), or brings a status of 429 or of 500 and more | nothing | no | `unreached` |
| it brings any other status, or an answer without a stage | nothing | yes | `failed` |

Without a usable token file the result is none, as when nothing is due. An unforeseen error in this part is caught, noted by its kind and logged, and the rest of the firing (translations, paintings) goes on, as for those two.

Waking has no limit but the day: at most one short call every 15 minutes, and only while a model waits for its first face.

**Failures of the backup** are rows of `portrait_failure` as others are, with a `reason` that begins with `backup: `: every failure of a painter on a Space, a refused or wrong picture and a missing Pillow too, by the timer or by command. They do not count toward the three tries after
which kept words are given up, and they are not failures of the usual painter in 2 and 3. Neither the table nor the schema version changes.

Each painting is a row of `attempt` with purpose `painting`, and a line in the call log, as now; `routed_via` is
`huggingface/<space>/<id>`. Asking the stage and waking write neither.

## The client

A module of its own, `src/aiportal/space.py`, the only code that talks to the Space. It offers the stage, the waking and the painting; the last
gives the same `Painting` as the gateway's client, so that the checks and the storing stay as they are. `painted_by` is the painter asked for:
the answer names none, the Space is the owner's, holds the models at fixed revisions and refuses a name that it does not know.

- The token goes only to `https://huggingface.co` and to the Space's host, on each request, never into a message, log or exception.
  No redirect is followed, no proxy setting of the environment is used, certificates are checked.
- The picture's address must be `https`, on exactly the Space's host, without a user or another port, with a path that begins with `/gradio_api/file=` and has no `.` or `..` as a part, plain or encoded. It is judged as the HTTP library itself reads it, and that reading is what is fetched. Else the answer is an `error` and nothing is fetched.
- The event id must be 1 to 100 of `A-Z`, `a-z`, `0-9`, `_` and `-`; it becomes part of an address that the token is sent to.
- One deadline, `painter_timeout_s` (120 s), for the three steps together: each step gets what is left of it, and none begins when nothing is. No silence of more than 60 s is waited out. Each body at most 8 MB, not compressed: the bounds of the gateway's client, whose code is shared and not copied.
- In the event stream the first `complete` or `error` decides; every other event and comment is passed over; a stream that ends without either is an `error`. The Space's own words are not kept.
- The seed is a random whole number from 0 to 2147483647, so that a second try is not the same picture.
- The stage question may take at most 20 s. Once the stage allows painting, only a first call whose connection could not be made is `unreached`; every other fault, of any step, a timeout too, is a failure of the day: the GPU may have worked, and a Space that hangs must not hold the newsroom's lock for two minutes at every firing.

## The commands

`portrait-remake` and `portrait-repaint` take the new names with `--painter`. Without `--painter` nothing changes, and no command uses the backup by itself.

With a painter on a Space the command checks first what costs nothing: the model, the painter's name, words to paint (repaint), Pillow, the token file. Then it asks the stage:

- it may paint: on at once;
- asleep or starting: it prints `waking the painter, this takes about two minutes`, asks the stage every 5 s, at most 5 minutes, and sends the waking call as often as it finds it asleep; a question lost on the way is asked again;
- any other stage: it stops at once, `no portrait made: the painter is not running (<stage>)`;
- an answer without a stage: `no portrait made: the painter's answer was not understood`;
- a status that refuses, such as 404 for a token that is not accepted: it stops at once, `no portrait made: the painter refused the question (status <code>); check the token file`;
- the first question lost on the way, or a status of 429 or of 500 and more: it stops at once, `no portrait made: the painter cannot be reached`.

Only then does it take the newsroom's lock and go on as now: the words (remake), the picture. So no firing is lost to the waiting. If the lock is taken it says so as
now, and the painter is awake for the next try. If the Space does not wake in the 5 minutes: `no portrait made: the painter did not wake (<last stage seen>)`. In all these cases
the status is 1, nothing is stored and no failure is noted.

What is "unreached" carries who was not reached, the gateway or the painter, and the command names that one: in a remake the model is asked through the
gateway and the picture comes from the Space.

`portraits` lists the new painters with the others, the backup marked `(backup)`, and says in a line of its own when the token file cannot be used, so that this is seen before the day it is needed. `status` needs no change: a failure shows its `backup: ` reason, and a portrait shows its painter, which is another than the usual one.

## The site

No template and no text changes: "Painted by flux-2-klein-4b, another AI." The privacy page needs none either: what goes to the Space is the model's
own description, nothing about a reader.

## Tests

Against a false Space, as the gateway's tests are, with the answers recorded above:

- the table of stages, each row; the waking call paints nothing and its silence is no fault;
- the day rule: day one no backup; day two the usual painter first and the backup at a later firing; the third day, when the words have had their three tries, the backup still has its own; new words on the fourth;
- the backup's failures count neither toward the three tries nor as the usual painter's;
- another model's first try goes before the backup; an open edition, the switch and the hour stop it;
- a foreign host, another port, `http`, a redirect, a compressed or too long body, half a stream, `event: error`: nothing stored, nothing fetched from elsewhere;
- the token in no log, message or exception, and sent to no other host;
- a missing, open or empty token file: the firing goes on, the duel and the interview with it;
- `credit` is what is stored and shown; the settings' new refusals;
- an event id or an address with `..`, `/`, `?` or `#` where none belongs; heartbeats and comments; a stream that stays silent;
- the address also with `%2e%2e`, a user, another case of the host; the three steps share one deadline; a lost connection in the second or third step is a failure and not `unreached`;
- the settings file may name the token file; a remake with the gateway closed names the gateway, with the Space away the painter;
- a failed command does not stop the timer's backup; a missing Pillow counts in none of the conditions on the usual painter;
- `portraits` marks the backup, and says when the token file cannot be used;
- an unforeseen error in the backup's part: translations and paintings of that firing still run;
- the commands: awake, waking, never waking, paused, refused, lost at the first question, lost in between; nothing asked of the model and no lock held before the Space is awake.

Once by hand before the release, with the owner's token: that a token allowed only to read can ask the stage and paint, and both painters by command on a copy of the data.

## Left to the plan

Names of functions and the split into tasks; where the shared reading with the deadline lives; the wording of the daily note's kind.

## Stand-downs

- A Space that falls asleep between the stage question and the painting call: a failure of that day; the next day repairs it.
- The answer when the GPU allowance is used up stays unmeasured (`UNVERIFIED-ACCEPTED`): reaching it would spend the day's allowance; any fault is one failure of the day.
- "An earlier day" may be long ago: a model that has had no face since then is not in its first day without one, so the backup may paint on the first day of a new fault.
- Words that were given up after three tries are not offered to the backup again: each day the model is asked for new ones, and those are. A model whose new words are refused for days stays without a face, as today.
- The former release does not know `AIPORTAL_SPACE_TOKEN_FILE`: as long as going back to it is possible, the settings files leave it out and the default place is used.
