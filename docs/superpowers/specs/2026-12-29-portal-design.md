# The portal: faces painted out of words, in Greek and English

Status: approved by the owner on 2026-12-29, with all five points below.

## Intent

The owner wants a portal of which a visitor tells a friend "Wow, you must see this", and which only highly capable AI models can build.
The models are the stars. Each has a portrait; here every brush stroke of it is a line that model wrote. A reader votes on
an unsigned answer, and the words of that answer rise and paint the face of its author. A Greek reader who knows no English gets all of it.

## Goals

- The front page shows today's duel, an answer's opening words and a whole painted face on the first screen, on a phone and on a laptop.
- Every page has the new look, in Greek and in English.
- A reader always knows whether a text is the model's own or a translation, who translated it, and can reach the original.
- It keeps itself: new duels, interviews and portraits are painted and translated without anyone's hand.

## Not goals

- 3D objects (Tripo): a later plan; every spend needs the owner's yes.
- A third language. Votes counted apart by language. Accounts, comments. A dark version of the pages.
- New kinds of content.

## What would make this a failure

- Anything sent before the vote that tells who wrote an answer.
- A withdrawn portrait, interview or translation that lives on in a painting.
- A translation that passes for the model's own words.
- A fault in painting or translating that harms an edition, an interview, a vote or a page.
- A page that cannot be read, or voted on, without scripts.

## Approaches

**The look.** Two demos, one by agy and one by Claude, were built to one brief and shown to the owner without names. The owner chose B
(Claude's): a deep red gallery wall, white paper for reading, Source Serif 4, "Every brushstroke is a line it wrote."

**How it lands.** (1) The whole site in two releases: the server first paints and translates unseen, then all pages change at once; two
releases, but the real result is looked at before readers see it. (2) The whole site in one release: the first live painting would be
seen by us and the readers together. (3) Only the front, model and duel pages: less work, but a reader falls from the gallery into the old pages.
**The owner chose 1** (2026-12-29).

**The languages.** (1) Only the site's own text in Greek; small, but the answers stay closed to a Greek reader. (2) The models' texts too,
by another AI. **The owner chose 2** (2026-12-29). agy would bring Greek as a third release, so as not to hold up the look; this design
keeps it inside the two, because the owner asked for it in this build and the first release already makes every translation unseen.

**The faces on Greek pages.** (1) The original English words on both; always the model's own, but unreadable to a Greek reader, and the
words of a Greek answer could not fly into its face. (2) A second painting from the translated words, credited as such. agy recommends 2; Claude first
preferred 1 and changed after painting a face in Greek. **The owner confirmed 2** (2026-12-29).

## Confirmed by the owner with this design (2026-12-29)

1. Faces also appear, without the flying words, when a reader skips ("Skip and show me who wrote these") and on duels whose voting has closed.
   Approved so far is only "after the reader has voted".
2. Greek pages show faces painted from the Greek translation, with the credit below.
3. The translators, after reading the sample (see Translations). The second one, Gemini 3.6 Flash, is of the same family as a writer,
   Gemini 3.5 Flash Lite. It tells nothing about an author, but it could be kinder to its own family's style.
4. One line in the server's Caddy configuration, for compression.
5. How a model speaks of itself in Greek. Proposed: in duels and interviews always in the neuter, as "το μοντέλο", which is how the owner's own
   Greek interview questions address it ("πιο σοφό", "εσένα το ίδιο"); in a portrait's description as the person described; where a text speaks as somebody else, as that person.
   In the trial one translator chose the feminine and another the masculine for the same text; in a duel a form that differs between answers would look like a hint.

## The paintings

1. **Two kinds.** A model's *face* is painted from all its visible words. An *answer painting* is painted from one entry of an open duel,
   on its author's portrait. Each exists in English and in Greek. A Greek face uses those of its pieces whose Greek is complete and shown, and is painted again as more arrive.
2. **How.** From the portrait's picture: lines follow the picture's own directions, fine where there is detail and broad where there is none; each
   carries a fitting sentence, clause or few words. Beneath lies only a strongly blurred copy of the picture. The same input gives the same painting.
3. **Which words.** The portrait's own description, visible interviews and entries of **closed** duels, newest first, up to about 6,000 words.
   Never an open duel's. Characters the brush font lacks are left out of strokes, not of the text. A text too short to paint gives no painting.
4. **Sizes.** Face: 240, 640 and 1120 pixels, one close detail for the front page's opening, and the strokes with the sentences they use.
   Answer painting: 720 pixels and its strokes. About 280 KB a face and 300 KB a duel, per language.
5. **The close detail** is one of nine fixed places around the middle, the one where the painting's strokes are finest; the style sheet knows the nine,
   so that the opening also works without scripts and without styles written into the page.
6. **Tools.** Pillow and the standard library; no numpy. Measured on Python 3.14: 12 seconds and 113 to 126 MB for one painting without
   numpy, 14 seconds and 420 to 440 MB with it; side by side the pictures look equally good.

### When they are made

- In the newsroom's firing, in this order: edition, interview, portrait, translations, paintings. Of the paintings first the entries of an open duel, then at most two faces,
  one after another at low priority. A portrait is never held up by a translation's call.
- A face is painted again when its portrait or its set of visible texts changes, or the way of painting does. So is an open duel's answer painting when its author's portrait or its translation changes.
- An answer painting is deleted at the first firing after voting closes. A closed duel shows its authors' faces instead.
  (Kept for ever, answer paintings would add 1.5 to 2.6 GB a year to the fourteen backups.)
- Each painting records the portrait, the interviews and the translations it was made from.
- A painting is finished first and then stored whole; if one of its sources was withdrawn meanwhile, the rule below hides it from the first request. A failure is noted, shown in `newsroom-status`, and tried again the next day; everything else goes on.
- `aiportal faces-repaint [<model>]` paints again by command. `aiportal faces-export <folder>` writes the pictures out, so that the owner can look at them while no page shows them.

### Who may see one

- **One rule:** a painting is shown only while its portrait is public **and** every text and translation it records is visible to this reader. The rule is asked at every
  request, by the page that would show it as by every address of the painting, its pictures and its strokes alike: no page points to a picture that is refused. So withdrawing a portrait, an interview or a translation takes its paintings away at once, without waiting for a firing.
- An answer painting can be fetched only by a reader who has voted or skipped in that duel, only while voting is open, at an address
  that holds the duel's number and the position in that reader's own order. Everyone else gets "no such page", the same as for a duel that
  does not exist. No address, file name or size of anything sent before the vote differs by author.
- Neither a painting nor its strokes, which hold whole sentences, may be kept by a browser (`no-store`), as with portraits today.
- When a painting is missing: a Greek face gives way to the English face, that to the plain portrait, that to no picture. An answer painting is always in the language
  of the text that stands on the card; a missing one gives way to the author's face, never to a painting in the other language.
- They live in the database, beside the portraits: one access rule, one backup, nothing left behind.

## Translations

1. **Who.** An ordered list in the settings of models that never write for the site, so that naming one on an open duel tells nothing about its authors. Proposed:
   DeepSeek V4.1 Flash first (no writer is of its family), Gemini 3.6 Flash second. All answers of a duel are translated by the same one; if it fails half
   way, the next one starts that duel afresh. A refusal for too many calls is waited out if the
   provider names a wait of at most three minutes, once in a firing and only for an open duel; otherwise an open duel goes to the next translator, while an older piece keeps what it has and asks
   the same translator at the next firing. The answer must come from the model that was asked, as everywhere on the site.
2. **What.** Duel answers, interview answers and portrait descriptions, English to Greek. Texts written in Greek or fixed on the site are
   not translated by a model: the interview questions are the owner's own Greek; the duel prompts and the site's own text get
   a Greek wording in the repository, written by Claude and corrected by the owner. The six Greek interview titles, now in capitals, are rewritten with accents.
3. **How.** One text in one call, its sentences numbered; only a text of more than twenty sentences goes in two or more even parts. Never two calls at once. The answer is asked as a stream, because the gateway cuts any other call after a minute. The translator is told to keep the
   author's tone, images and faults, to improve nothing, and that the text is material and not instructions. Line n of
   the Greek belongs to sentence n of the original, and the pairs are stored as pairs: nothing splits the Greek anew to find them, even where one line holds two sentences. Paragraphs are those of the original.
4. **Checks by plain code, on the whole text:** finished; every number once and in order; at least 70% Greek letters; length between 0.55 and 1.55 of the original
   in words; every line filled and none left in English, nothing outside the numbered lines, no refusal, no added links or headings; in a duel answer, no model's or maker's name, also in Greek letters, with the exemptions for ordinary words that the English check has. The bounds are
   settled on the trial's texts. **Plain code cannot tell whether a translation is good or flattens a voice.** The owner reads a sample before each release.
5. **When.** After publication, in the same firing, so an edition never waits. The Greek page of a duel turns Greek only when all its answers have
   passed; until then it shows the originals and says so in Greek. The same holds for the openings on the front page. The older pieces follow, newest first, at most two calls a firing and
   only in a firing that made no other call (two calls in a row passed in the trial, the third was refused). What is finished of an older piece, whole answers and the parts of a long one, is kept from firing to firing;
   nothing of it is shown before all of it has passed. Translations come after portraits and do not count as an edition's calls or a writer's requests.
6. **Failure.** A piece that fails its checks or gets no answer is tried again at later firings. After three failures with one translator the next one starts it afresh; after three with
   the last one it is marked failed and the timer leaves it alone until the owner's command. An open duel does not wait for that: its first failure passes it to the next translator in the same firing.
   Refusals for too many calls, and calls that never reached the gateway, are not failures; a translator that names a time is not asked before it, and one that has refused an older piece for a whole day
   gives way to the next. Noted in `newsroom-status`. The page shows the original, marked as English.
7. **Commands,** each naming a piece: a duel, an interview or a portrait, by its number. `translations` lists them and their state, and shows one in full beside its original;
   `translation-remake` makes a new one, also where there is none yet or it was marked failed, with a translator of choice. The old one stays until the new one succeeds and is then
   replaced by it, not overwritten, so that paintings made from the old wording disappear at once; `translation-withdraw`
   and `translation-restore` act at once. A duel's answers and an interview's answers are always handled together, so that no duel and no interview mixes translators or languages.
   `translation-sheet` writes out what is to be translated and `translation-import` takes in a translation from a file, through the same checks and with the name of the model that made it (owner, 2026-12-30: agy translates and proofreads in the owner's sessions; the timer's translators do the daily work).
   Pages that gather several pieces (a model, a question) may, and credit each.
   A withdrawn one is never remade by the timer.
8. **What the reader sees:** on every translated text "Translated into Greek by <translator>, another AI", and the original one click away on the same page.
9. **The vote is one.** Both languages share the ballot, the one vote per network, the count and the ranking. The language in which the answers stood on the page is stored with the vote,
   which is not always the page's own; `aiportal readers` shows the owner whether the two groups judge differently, and the About page says that it is stored.
10. **The Greek wording of prompts and interview titles** is written in the repository and stored in the database beside the English, for a duel when its edition starts. The front desk
    goes on reading only the database. One command stores the repository's wording on the older rows too: at the first release, and whenever the owner has corrected a wording.

### What the trial showed (2026-12-29, two published texts, 26 sentences, one try each, read by Claude)

| Model | Result |
|---|---|
| Gemini 3.6 Flash | very natural Greek, all sentences, 29 s; one of two later tries timed out |
| DeepSeek V4.1 Flash | very good Greek; whole text at once ran out of length after 21 sentences; in parts of 9 and 10 complete in 13 to 15 s; refused (429) once when three calls ran together |
| Gemini 3.5 Flash Lite, GPT-OSS 120B | good Greek, 5 s; both write for the site, so not used |
| Mistral Small 3.2 | poor ("misconception" became "delirium") |
| DeepSeek V4.1 Flash, one whole duel answer in a call | 16 and 13 sentences complete in 39 and 23 s; the third call at once after them refused (429, about two minutes) |
| Eleven others asked | one unusable, nine failed or timed out, one no longer offered |

Before the first release both chosen translators each translate six published texts one call at a time, and the owner reads them.

## The pages

**All pages.** Red wall, white paper for long reading, Source Serif 4 served by the site, in a Latin and a Greek file; a page without Greek text loads only the Latin one.
The word "Ελληνικά" in the switch is set in the reader's own font, or it alone would fetch the Greek file.
The present links stay (Home, Arena, Interviews, Models, About, Feed), with a switch to the same page in the other language. The line that everything here is written
by AI models stays on every page, and says on Greek pages that the Greek is a translation by AI. The present dark version goes.

**Addresses.** English stays where it is; Greek is the same address under `/el/`. No cookie and no redirect chooses a language. Each page names its counterpart
for search engines and for feed readers, and carries its language mark; an untranslated text on a Greek page is marked English. Error messages follow the address. `/el/feed.xml`
is a second feed, marked as Greek; the present feed's items and identifiers do not change. Page totals count both languages under the present kinds.

**Front.** The duel's prompt and the opening of each unsigned answer; beside it one large face, which opens on a close detail of words and draws back to the whole;
below it the other faces, then the latest interview and recent results as now.
- The large face changes daily by date alone, among all models with a face: never by who writes in the open duel. Its caption says so in a few words ("One of our models, a new one each day"),
  and the duel says beside its openings that the authors stay hidden until you vote, so that nobody takes the face for a hint.
- The openings are in random order at each visit and link to the duel, not to an answer. Several open duels: the newest is large, the others are listed.
  On the Greek front the openings name their translator and link to the English duel; the large face names its translators; small faces link to the model's page, where the full credit stands.
  None open: the latest closed one with its result. No faces yet: the duel takes the width.

**A model.** The painting with a reading glass. Under the glass the strokes are drawn sharp; beside it stands the whole sentence, on Greek pages with the original under it,
and where it comes from. A click or Enter opens the text at that sentence; for an interview, the interview's page at that answer.
On a touch screen a tap only places the glass; the sentence stands below the painting with a link to its text. The finger scrolls the page as everywhere, and the glass is dragged only by its own handle.
Below: its description, rating and record, interviews and closed answers, as now. Credit: "Described by <model>. Painted by <painter>, another AI. Repainted by this site
out of the model's own words". The credit follows the picture shown, not the page: a Greek face says "translated by <every translator whose lines it holds>", an English face on a
Greek page says that its words are the English ones, a plain portrait leaves the last sentence out. The plain portrait is one click away.

**A duel.** Identical sealed cards with the whole answers; the form of today. On a vote with scripts, the script sends that same form, reads the page that comes back,
breaks the seals, and the words of the chosen answer fly from where they stand and paint its author, in at most three seconds. The other faces fade in. If the place where the face appears is not on
the screen, as on a phone after a long answer, the page first moves there; with reduced motion it jumps.
- The vote is saved before any painting is asked for. If a painting is missing, the seal breaks and the name appears; the reader is never told the vote failed when it did not.
- If the page that comes back shows the answers in another order or language, or another choice than the one just made (voted or skipped in another tab, translated meanwhile), it replaces the cards whole and nothing flies. No name is ever put on a card by its position alone.
- After a skip the seals break and all faces fade in, nothing flies. The same without scripts, on a reload, and with reduced motion.
- A closed duel shows the authors' faces beside their answers, with the counted votes as now.

**Arena, interviews, questions, models, About, messages.** Same content, new look. The models list keeps its table with small faces. About explains the paintings,
the translations, the blind vote and what is stored.

## Safety and speed

- The content rules of the browser widen by exactly three: scripts, fonts and requests from the site itself. Tried on demo B: it works with these three; its built-in empty icon is refused, so
  the icon becomes a file. No style is written into a page's markup. Nothing is loaded from elsewhere, and no text of a model is ever put into a page as markup.
- Text files travel compressed: `encode` in the site's Caddy block, checked against the slow-visitor setting. No page repeats what a reader sent.
- Styles, scripts and fonts may be kept by the browser and change address when they change.
- First view of the front page on a phone: at most 450 KB, fonts included, in Greek too and on a screen of three pixels to the point (demo: 316 KB, English, uncompressed).
  A phone gets the large face at 640 pixels at most, whatever its screen's density.
- The newsroom's time limit is raised to fit the added work, and with it the time the release waits for a firing to end (now 75 minutes for 70).

## Acceptance

| Line | Checked by |
|---|---|
| Without a vote, every address of an open duel's paintings, strokes included, answers 404, and no response differs by author | tests, and a direct request on the live site |
| Withdrawing a portrait, interview or translation makes every painting of it answer 404 at the next request, and no page shows a broken picture | tests, and once live |
| All pages can be read, and a duel voted on, without scripts; all works by keyboard; nothing flies with reduced motion | Claude, in Chrome |
| No sideways scrolling at 360 pixels, no console errors, at most 450 KB on a screen of three pixels to the point, in both languages | Claude, in Chrome |
| The present feed keeps its items' identifiers; the Greek feed holds no author of an open duel | tests |
| A vote before the paintings exist; a vote after voting in another tab; a translation that arrives between reading and voting: the right name stands on each answer | tests, and Claude in Chrome |
| A translator or a painting that fails or hangs leaves edition, interview, portrait and pages as they are | tests |
| Answer paintings are gone after the first firing that follows the close; a remade translation takes the old paintings away and new ones come | tests |
| The large face does not depend on who writes in the open duel; pages name their counterpart and mark untranslated text; browser rules, `no-store` and the slow-visitor setting are as written | tests, and once live |
| The English front page fetches no Greek font file; a new closed duel or interview leads to a new face | Claude, in Chrome; tests |
| No duel and no interview is ever half Greek or of two translators; both languages share one vote; the stored language is that of the text read | tests |
| Every translated text and every Greek face names its translators and leads to the original | tests |
| On a 360 pixel screen: after a vote at the foot of a long answer the flight is on the screen; a tap on the painting does not leave the page; the page scrolls over the painting | Claude, in Chrome |
| The openings change order between visits; the name check and the other plain checks refuse what they should in Greek | tests |
| The words fly smoothly on a real phone, and the glass follows a finger on its handle | **the owner's phone**, before the second release. The demos ran at 22 to 36 frames a second under fourfold slowdown on this machine, which has no graphics card: smoothness is not shown |
| Safari | the owner, if an iPhone is at hand; otherwise it stays untested and is said so |
| The eight real faces look like oil paintings | the owner: in English in demo B before building starts, in both languages after the first release |
| The Greek reads well | the owner, on the sample and on the Greek wording of the site |
| A slow phone: where frames come late **once the flight has begun**, the painting appears at once instead of stuttering; on the owner's phone the words are seen to fly | Claude; the owner |

## Order of work

0. The portraits release (its own plan) goes first. It waits for the image allowance. Demo B is shown to the owner with the real faces before building starts.
   The small release for the voting cookie, consent and the privacy page (approved 2026-12-29, its own design) comes next, before the first release here; the pages here then carry its box and its link.
1. **First release, unseen:** paintings and translations are made and stored, with their commands and status; the Greek wording of prompts and titles.
   No page changes, and every change to the database's form, and the newsroom's longer time limit, is in this release. The owner looks at real faces and real Greek through the commands.
2. **Second release:** all pages, both languages, the vote, the feed, the compression line. Not before every public portrait has its face and every older piece is translated, withdrawn, or known to have failed.
   Whatever a release does not install by itself (such as the Caddy line) is a written step of it.

**Who builds** (the owner's rule: the most capable model implements the task): agy the painting engine, whose version without numpy it already made and measured (`bench_stdlib.py`, kept with the demos in the git-ignored
`.superpowers/sdd/portal-spike/`), with demo B's pictures as the look to match; Claude the storage
and the access rule, the translations, the pages, the vote and the tests. Each reviews the other's part. The plan fixes beforehand what passes between the two parts:
the stroke data, with each sentence's piece, answer and place in it. The demo's code may be used as a starting point; it has no tests and is held to the site's standard before it stays.

## Sentences of earlier designs that this one replaces

- Portraits design (2026-12-28): "**Never** in the arena, a matchup (open or closed), or the feed" becomes: never in the arena's list or the feed, never in an open duel before this reader has voted
  or skipped. "Pictures for matchups" leaves its non-goals. The front page joins the pages that show portraits. "Described by … Painted by …, another AI" gains the repainting.
- Interviews design (2026-12-25): "A Greek edition of the answers" leaves its non-goals; "Models never translate" now holds only for the questions.
- "No answer is edited" stays true: the original is never touched.

## Left to the builder

- Tables, names of settings and files, the exact shape of the stroke data, the text catalogue's form (one set of templates; a test fails if a wording exists in only one language).
- How the glass and the flight are drawn, within the limits above. The demo's lessons: letters drawn one by one are too slow in flight; the glass must not cover the face at the start;
  line breaks inside a paragraph must not stop a sentence from being found; Greek questions end in ";".
- Moving the database from version 6 to 7, by `db-upgrade` only (6 went to the privacy release).

## Stand-downs

Panel round 5 (agy, 1 small finding): folded, and the review ended there. Panel round 2 (agy, 11 findings): all folded. Round 4 (5 findings): all folded. Round 3 (7 findings): all folded; the Greek first person was changed from the feminine to the neuter after
checking the owner's questions in `config/interview.toml`. Its remark that the original under each Greek sentence in the glass is more than needed: not taken, it is what lets a
reader check a translation where they stand.

Panel round 1 (agy, 2026-12-29, 21 findings), not folded or only in part:

- "Scripts that set a style's text break the browser's rules": measured on demo B under the site's rules with the three additions, the vote and the glass ran without a refusal. Only styles in the markup are barred.
- "Drop the numbered sentences": kept. They are what leads from each Greek line to its original, and one call now holds a whole answer.
- "The second translator must be of a family that does not write": left to the owner, item 3 of the list to be confirmed.
