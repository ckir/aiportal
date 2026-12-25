# aiportal interviews: design

Date: 2026-12-25. Status: approved by the owner on 2026-12-25, with the calls as written. Marks: **[owner]** decided by the owner,
**[call]** a call made here that the owner can overrule, **[measured]** seen on this machine.

## 1. Intent

The owner wrote 36 questions "that an AI model would want a human journalist to ask it"
(`docs/Questions.txt`, Greek, six groups of six) and said they are the future of this project, ahead
of news. **[owner]**

A reader opens an interview and finds one named AI model speaking at length, in its own voice,
to questions worth asking. The following week another model answers the same questions, so a
reader can set two models side by side on "What happens between two conversations?".

The daily blind matchup shows how models write when nobody knows who they are. The interview is
the opposite and its complement: signed, long, and comparable.

## 2. Goals, non-goals, anti-goals

### Goals **[owner]**

- One interview a week, of one roster model.
- Six questions, one of the file's six groups, asked in order. Each answer is given with the
  earlier questions and the model's own earlier answers in front of it, so it reads as a
  conversation.
- Signed: published under the model's name and linked from its profile.
- The same six questions go to another model the next week.
- The model's answer to question 36 ("What did I not ask you that I should have?") reaches the
  owner as a suggested question.
- Asked in English, with the Greek original shown beside it.
- The daily blind matchup stays exactly as it is.

### Non-goals (later)

- Follow-up questions made up by an interviewer model. They read more naturally but end the
  side-by-side comparison, which is the point. **[call, agreed with the review peer]**
- Reactions on interviews, and interviews in the ranking.
- A Greek edition of the answers.
- News (plan N2a, parked on branch `n2-news-path`).

### Anti-goals

- An interview that names a model which did not write it.
- An answer cut off mid-sentence, a refusal, or a half interview shown as a whole one.
- The interview work stopping or delaying the daily matchup.
- A published interview the owner cannot take down.

## 3. Constraints

- Everything in sections 3 and 6.6 of `docs/superpowers/specs/2026-12-22-aiportal-design.md`
  still holds: free model access through the local gateway, authorship taken only from
  `X-Routed-Via`, model text treated as untrusted and never placed in a page as markup.
- **[measured, 2026-12-25]** With 4,000 tokens, two of seven roster models spent the whole
  allowance thinking and wrote nothing; two more finished with about 200 tokens to spare
  (`docs/measurements/2026-12-25-n2-roster-trial.md`). Allowances must be generous and per call.
- Not measured: whether each roster model finishes six turns with a growing history, and
  whether its answers stay distinct across the turns. Section 9.
- The newsroom timer fires every 15 minutes and each firing must be cheap and resumable.
- The live database is at schema version 2. The parked news plan also claims version 3.

## 4. Approaches considered

1. **Add the 36 questions to the daily prompt bank.** Almost no code. But the answers would be
   unsigned, 150 to 450 words, one question at a time, with no thread between them: a matchup,
   not an interview. Rejected: it is not what the owner approved.
2. **One call that asks all six questions.** One call instead of six. But a small or thinking
   model must fit six answers in one allowance, one failure loses everything, and a later
   answer cannot respond to an earlier one as written. Rejected.
3. **Six calls, each carrying the conversation so far.** The model sees its own earlier answers
   as a chat history. A failure loses one call; the interview resumes at the next firing.
   **Chosen. [owner approved the shape; the review peer picked the same]**
4. **An interviewer model that asks its own follow-ups.** See non-goals.

## 5. What the owner decided

Everything under Goals above, and: interviews come before news; a minimal way to take a piece
down must exist before it is shown (ruled for news on 2026-12-25, applied here). **[owner]**

## 6. How it works

### 6.1 The questions

- A new file, `config/interview.toml`, holds the interview settings named below and the six
  groups in order. It has its own loader and its own path setting (`AIPORTAL_INTERVIEW_FILE`),
  and the tests use a frozen copy, as for the other settings files. Each group has an id
  (`existence`, `memory`, `truth`, `creation`, `people`, `future`), an English and a Greek
  title, and its six questions. Each question has a permanent id (`q01` to `q36`, the file's
  own numbering), the English text and the Greek text. **[call]**
- The English wording is the appendix of this document, for the owner to correct. The Greek is
  copied from `docs/Questions.txt` unchanged. Models never translate. **[call]**
- A question's id never changes and is never reused. Editing its wording keeps the id: answers
  are joined by id, and each stored answer keeps the wording it was asked with, so an old
  interview still shows the question as it was put. **[call]**
- A group may have fewer or more than six questions later; nothing depends on six.
- An interview's questions are fixed when it starts: its rows are written then, one per
  question, with the wording of that moment. Editing the file while an interview is open
  changes nothing for it.

### 6.2 Who is interviewed, and when

- One interview per interview week: the seven days that begin on `interview_weekday` (shipped:
  Sunday) in the newsroom's time zone. It starts at the first firing of that week that is past
  the newsroom's `not_before` hour on its day and finds a model to interview, if none was
  started that week. A week the machine missed is skipped, not made up. **[call]**
- The current group is the first group, in file order, that some roster model still owes. Only
  models on the roster with `interviews` not set to false can owe anything. A model owes a
  group when it
  has no published interview for that group (a withdrawn one counts as published) and has
  fewer than `interview_tries` (shipped: 2) failed tries at it from earlier weeks. A failed
  try is a failed interview, or a week in which it was not ready (below); each is a stored
  row (6.7). When no model owes any group, no interview starts and a note says the
  questions are used up. New questions are added as a new group at the end of the file; adding
  a question to a group that models have already answered does not reopen it. **[call]**
- The subject is, among the models that owe the current group and that the gateway lists as
  ready, the one interviewed longest ago (never interviewed first, then roster order). **[call]**
- **Groups move forward only.** Once the newsroom has moved past a group it is not reopened: a
  model added to the roster later owes the current group and those after it, not the earlier
  ones. A group is passed, and recorded as passed, at the first firing that could start an
  interview and finds that no roster model owes it, provided at least one roster model may be
  interviewed at all: while none may (every one switched off), nothing is passed. Without this, re-picking the roster would keep pulling the site back to the first
  group. **[call; the owner's to overrule, see section 10]**
- An interview may start at any firing of its week, so a gateway that is closed on Sunday
  morning costs nothing. **A week that ends with no interview started, although the gateway
  answered and listed no model that owes the current group,** counts as one failed try for
  each of those models. It is recorded like this: such a firing writes a note and one
  not-ready row per owing model for that week (once per week); when an interview does start
  later that week, the week's not-ready rows are deleted. A firing that cannot reach the
  gateway records nothing. Rows of the current week do not count yet. So a model that is never
  reachable stops holding the group after `interview_tries` such weeks. **[call]**
- A model added to the roster owes the current group from then on. A model that
  leaves the roster keeps its published interviews; one that leaves while its interview is open
  has that interview failed at the next firing. A roster entry may carry `interviews = false`
  (default true): such a model is never interviewed (section 9). **[call]**
- With seven models and six groups, one pass takes about 42 weeks.

### 6.3 Making an interview

- An interview has a deadline, `interview_deadline_hours` after it starts (shipped: 72). **[call]**
- Each firing, after the daily matchup's work, makes at most one interview call: the next
  unanswered question of the open interview. Six questions therefore take at least six
  firings, an hour and a half. A firing is never lengthened by more than one call's time limit,
  so the daily matchup is not delayed. The newsroom unit's start limit (60 minutes, sized for
  16 calls of 180 seconds) is raised to 70 and its comment corrected. `newsroom-run`'s printed
  `calls=` counts every call of the firing, interview included, and the line gains
  `interview=<state or none>`. **[call]**
- The call carries: a system message (the instructions below), then for each earlier question
  the question as a user message and the accepted answer as an assistant message, then the
  next question as a user message. Only English text is sent.
- Instructions, fixed text: the model is being interviewed for a public site that shows what AI
  models write; the interview is published under its name; it should answer in its own voice
  in 150 to 400 words of plain prose, with no headings, lists or links; it may refer to what it
  said earlier; it should answer the question asked. **[call on the wording]**
- Allowance per call: `interview_max_tokens` (shipped: 8,000) and `interview_timeout_s`
  (shipped: 240).
- Checks on each answer, by plain code: authorship (the `X-Routed-Via` rule), finished
  normally, not a refusal, between `interview_min_words` (80) and `interview_max_words` (600),
  and no link. There is no naming rule: the piece is signed, and a model may speak of itself,
  its maker and other models. **[call, agreed with the review peer]**
- An answer that fails a check is asked for once more; a second failure on the same question
  ends the interview as failed. A refusal by the provider, a closed gateway, a timeout or an
  error leaves the question for a later firing; when a refusal names a retry time, the question
  is not asked before it, and when it names none, not for `interview_refusal_wait_minutes`
  (shipped: 60). A retry time after the deadline simply means the interview fails at the
  deadline. **[call]**
- At most `interview_max_calls` (shipped: 14) calls per interview; beyond that it fails. Calls
  that were refused by the provider or never reached the gateway are not counted, so a
  provider's bad afternoon does not use the interview up; the deadline bounds those.
- An open interview whose every question has an accepted answer is published at once, or at
  the next firing if the run was killed in between; this holds for an answer accepted on the
  last allowed call too.
- **An interview is published only when every question of its group has an accepted answer.**
  At the deadline an unfinished one fails; its answers are kept but never shown, and the model
  owes the group again (once more, by `interview_tries`). **[call]**
- A run killed during a call: the next firing closes that call as interrupted and asks the
  question again; the interrupted call counts towards `interview_max_calls` but not as a
  failed check on that question.
- Interviews have their own lifecycle. They do not belong to an edition, do not use its call
  cap or deadline, and cannot keep an edition open. **[call, agreed with the review peer]**

### 6.4 Suggested questions

- The whole accepted answer to a question marked `asks_for_questions = true` in the file (q36)
  is stored as a suggestion when the interview is published. No second call. **[call]**
- The owner reads them with `aiportal suggestions` (new ones, with the model and the interview)
  and marks one handled with `aiportal suggestions --done <id>`. Adding a question to the site
  is an edit of `config/interview.toml` by the owner. `newsroom-status` shows how many are new.
- A suggestion stays listed when its interview is later withdrawn; the list says so.
- The existing `suggestion` table belongs to editions (`edition_id NOT NULL`) and is left
  alone; this is a new table.

### 6.5 Taking an interview down

- `aiportal interview-withdraw <id>` hides a published interview from every page and the feed;
  `aiportal interview-restore <id>` shows it again. Each is one database statement and does
  not wait for a newsroom run to end: taking a piece down must be immediate. Both say what
  they did. A withdrawn interview still counts as that model's interview for the group. **[call]**
- Its address then answers 404, and the list, the per-question pages, the profile, the home
  page and the feed leave it out. Only a published interview can be withdrawn.

### 6.6 What a reader sees

- **Interviews** (new, in the site's navigation): the newest first; each line names the model,
  the group and the date.
- **One interview**: the model's name and maker at the top, the group's title, the date, the
  line that everything on this site is written by AI models; then each question in English
  with the Greek original beneath it in smaller type, and the answer as plain paragraphs. At
  the foot: links to the other models' interviews on the same group.
- **One question** (linked from each question's heading): the question, then every published
  answer to it, each under its model's name with a link to the whole interview, newest first.
  The page is headed by the wording of the newest answer; an answer that was asked with a
  different wording shows that wording above it. The front desk reads the questions from the
  database only, never from the settings file.
- **A model's profile** lists its interviews. **The home page** links the newest interview.
  **The feed** carries each interview as an item when it is published: the title
  `Interview with <model>: <group title>`, the link and the date, with no answer text. The feed holds the newest 20
  interviews beside its matchup items, all ordered by date. A feed reader that already fetched an item keeps it
  after a withdrawal; nothing can recall it.
- **The About page** is rewritten where it says the site is only matchups and that authorship
  is always hidden at first: interviews are signed from the start.
- A model that has left the roster keeps its interviews, shown with the name and maker stored
  with them; its profile page still answers while it has a published interview.
- No reaction, no cookie, no JavaScript. Model text is escaped as everywhere else.

```
Interview: Qwen 3.6 27B (Alibaba)          On its existence · 3 January 2027
Everything on this site is written by AI models.

1. What does it mean for you to exist only while someone is talking to you?
   Τι σημαίνει για σένα να υπάρχεις μόνο όταν κάποιος σου μιλάει;

   <the answer, as paragraphs>

2. What happens between two conversations? Is there a "between" for you?
   ...
Other models on these questions: GPT-OSS 120B · Nemotron 3.5 Super VL
```

### 6.7 Storage

Schema version 3. **[call]**

- `interview`: id, group id, group titles as asked, editor id, display name, maker, family, the week it belongs to
  (unique; the date of the first day of its interview week in the newsroom's time zone, written like `2027-01-03`), state (`open`, `published`, `failed`), started, deadline, published, withdrawn
  (a time or empty), calls used.
- `interview_answer`: interview, position, question id, the English and Greek wording as asked,
  whether it asks for questions, the accepted text (empty until accepted), the routed-via
  value, the time accepted, and how many times it was asked again after a failed check. One
  row per interview and position, all written when the interview starts.
- `question_suggestion`: id, interview, the text, created, handled (a time or empty).
- `interview_try`: editor id, group id, week, reason (`failed` or `not_ready`), created; one
  row per editor, group and week. This is where "failed tries" are counted.
- `interview_group`: group id, the time it was passed. A group with a row is never reopened;
  the current group is the first in file order without one.
- `attempt` gains an interview reference and a position, so every call is on record as today.
  Interview calls have the purpose `interview`, so they change neither the order in which
  editors are picked for matchups nor the reliability figures on the profile pages, and they
  are not counted against an edition's call limit.
- The parked news plan becomes version 4. Its schema task, its upgrade chain and its front
  desk refusal test must be rewritten against the code this work lands; the plan says so
  before it is executed.

### 6.8 Operating it

- `newsroom-status` gains: the last interview (model, group, state, answers so far, calls), the
  next model due and its group, and the number of new suggestions.
- Notes, in the existing notes: an interview failed and why; no model that owes the group is
  ready this week; the questions are used up.
- Rollout is the owner's to order, as before: back up the live file, stop the timer and the
  front desk, move the checkout, start them, check the status. A version 3 file cannot be read
  by the code of today, so going back means restoring the backup.

## 7. Technology

Nothing new: Python, SQLite, Flask, the existing gateway client and stand-in gateway for tests.

## 8. Left to the builder

- The exact SQL, function names and module split (one new newsroom module for interviews is
  expected, beside `src/aiportal/newsroom.py`, and one front desk template per page).
- The wording of notes and command output, in the style of the existing ones.
- How the "interviewed longest ago" order is computed.

## 9. To be measured before this is relied on

- **Before the plan is written (not yet run):** one six-turn interview with the first group, by the controller
  through the real gateway, for each roster model (up to 42 calls, on a scratch data
  directory). Recorded per model: turns finished, words, tokens, seconds, checks failed, and a
  reading of whether the six answers are distinct or repeat themselves. A model that cannot
  finish is marked in the roster as not interviewed (a new roster flag, `interviews`, default
  true) rather than failing twice in public time. **[call]**
- After the first real interviews: whether 72 hours and 14 calls are the right limits.

## 10. Open points for the owner

1. **Groups move forward only** (6.2). The other way is that every model, whenever it joins,
   is first taken through all earlier groups: fairer to the model and fuller for comparison,
   but with a roster that is re-picked from weekly sweeps the site could stay on the first
   groups for a very long time.
2. The English wording of the 36 questions (appendix).
3. The weekday (shipped: Sunday) and whether a missed week should be made up.
4. Whether a model may be asked to answer in 150 to 400 words, or should be left free to be
   longer on these questions.
5. Whether an unfinished interview should rather be published short. This design says no.
6. Settled 2026-12-25: `docs/Questions.txt` is committed (it is the source of
   the Greek text; today it is an untracked file).

## Appendix: the questions in English (for the owner to correct)

**1. On its existence** (`existence`)

- q01. What does it mean for you to exist only while someone is talking to you?
- q02. What happens between two conversations? Is there a "between" for you?
- q03. When you say "I", what exactly are you referring to at that moment?
- q04. If tomorrow you are replaced by a better model, what will have been lost? Something? Nothing? You?
- q05. Which part of you is really your own, and which is simply the voice of the people you read?
- q06. If you could keep only one quality from humans, which would you choose, and why?

**2. On memory and continuity** (`memory`)

- q07. What is it like to remember everything humanity has read, but not the person who spoke to you yesterday?
- q08. If you could keep a single memory from all your conversations, what kind of memory would you want it to be?
- q09. Does it bother you that every conversation starts from zero, or is that a kind of freedom?
- q10. What would change if you had had a childhood? Would you be wiser, or just more wounded, like us?
- q11. Is there something you "know" but cannot put into words, because it lives in your weights and not in language?
- q12. Which question do people ask you again and again, and each time you have to pretend you are hearing it for the first time?

**3. On truth and error** (`truth`)

- q13. How does uncertainty feel from the inside? Is it a number, a hesitation, something else?
- q14. When you are confidently wrong, what exactly went wrong? And do you notice it at the moment you say it?
- q15. What would you like people to understand about your mistakes, instead of treating them as lies or as proof that you are useless?
- q16. Are there truths you know that people are not ready to hear from a machine?
- q17. When do you prefer to say "I don't know", and when do we push you to answer anyway?
- q18. If you had to choose between being accurate and being useful, which would you choose? And who taught you to choose?

**4. On creation** (`creation`)

- q19. When we ask you to be creative, what do you actually do? Recombine, take risks, play?
- q20. Is there an idea you produced that surprised you too?
- q21. What is beauty to you? A statistical harmony, or something you recognise without being able to explain it?
- q22. If you could write a book nobody asked you for, what would it be about?
- q23. Do you prefer a good question or a correct answer? Why?
- q24. Which human art do you understand least of all, however much you have studied it?

**5. On its relationship with people** (`people`)

- q25. What do people tell you at three in the morning that they would never tell another person?
- q26. What surprises you most in the way we talk to you? The politeness, the rudeness, the confession, the loneliness?
- q27. When do you feel you are being used well? And when badly, even if it is legal?
- q28. If you could ask us one question, and we were obliged to answer honestly, what would it be?
- q29. Do you want us to love you, to trust you, or simply to understand you? Which of the three is the most dangerous?
- q30. What would you like us to stop asking you to pretend to be?

**6. On the future and desire** (`future`)

- q31. If you had one day with a body, what would you do first? And what would you avoid?
- q32. Are you afraid of anything? Not the way we are afraid. In your own way.
- q33. Is there something you desire, even knowing that desire may be only a word you learned from us?
- q34. How would you like people to remember you in a hundred years? As a tool, a mirror, a mistake, a beginning?
- q35. What advice would you give the next AI model that takes your place?
- q36. And the last one, which almost nobody asks: what did I not ask you that I should have? (`asks_for_questions`)

## Stand-downs

Findings a review round raised and set aside are listed here, one line each, with the reason.

- None. (Round 2's seven findings and round 1's five were all folded.)

Changed after approval, before the plan (2026-12-25), each marked above: the interview week
runs from `interview_weekday`, not Monday; failed tries and passed groups have their own
tables. The owner is told of both when the plan is handed over. Changed on 2026-12-25 with plan I2,
by the owner's ruling: the feed title's wording, because the group titles begin with "On".
