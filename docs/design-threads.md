# Threads: things on Pip's mind (stage A2) — design for approval

Status: **proposal**, nothing built yet. Written against `dev` at 1f93d0e plus the A1 fixes.

## What the owner decided
1. Threads are **visible**, in a small console under the game screen.
2. The owner can **give Pip a thread**.
3. Three kinds first: **write back to a friend**, **a garden goal**, **make something better**.
   Hobbies already work like a thread, so they're **linked in**, not rebuilt.

## What a thread is
Something Pip is working towards across days. At most **5 active** at once. He works on them
because they pull on his choices, never because he's forced to; needs (eating, sleeping) still
come first, and the owner's requests still go through "a mind of his own" as today.

Stored in `inner.json` under `threads` (`setdefault` so old saves load; `inner.json` is already in
the save-slot list, so "load an older Pip" keeps them):

```json
{
  "id": "a1b2c3", "kind": "letter | garden | make | hobby | owner",
  "what": "write back to Fenwick", "why": "his letter about the dragonfly made me smile",
  "source": "own | owner | event", "started": 1797342669.0, "last": 1797342669.0,
  "status": "active | paused | done | dropped",
  "steps": [{"action": "tend", "need": 3, "done": 1}],
  "links": {"friend": "fenwick", "hobby": null, "wish": null},
  "done_at": null
}
```
Plain records, ids, timestamps and a `kind` field, as the roadmap asks, so stage B can store them
later without a rewrite. Finished threads are kept (last 30) for Pip's life history.

## Where threads come from (all without AI)
| Kind | Starts when | Steps | Done when |
|---|---|---|---|
| **letter** | he reads a letter from a friend (not from you) | `write` ×1 | he writes that friend a letter |
| **garden** | a new season begins (spring, summer, autumn) | spring: `plant` ×2, `tend` ×2 · summer: `tend` ×4 · autumn: `rake` ×2, `tend` ×1 | the steps are done, or the season ends (paused → dropped) |
| **make** | he makes something, about 1 time in 3 | `make` ×1, with the wish "a better *thing*" | he makes it |
| **hobby** | a hobby becomes his big project (`project_started`) | mirrors the hobby's own learning list | the hobby is "mastered" |
| **owner** | you give him one | worked out from your words (below) | its steps are done |

Honesty note for garden threads: the vegetables grow with the calendar, not with tending. So the
thread is about *looking after* the garden ("tend the beds 4 times this summer"), and Pip never
claims his tending made them grow.

With a brain connected, the AI may only re-word `what` and `why` in Pip's voice. It never creates,
completes or changes a thread's steps (ground rule 5).

## The new "write" action (needed for letter threads)
Pip only writes back to *you* today, so friends need a new action:
- `write`: at his desk, about 6 minutes, "writing a letter", uses the existing drawing sprite.
- Only available when a letter thread is active (so he doesn't write letters at random).
- On finish: the brain writes the letter (40-90 words, to that friend, Pip's own news only); without
  a brain, a template letter. It goes into the Mail tab as a letter from Pip to that friend,
  using the existing `mailbox.add("pip", friend_id, ...)`.

## How threads change what he does
- One small hook: `world.weight_hook` becomes `inner.pull(a) * threads.pull(a)`.
- An action that advances an active thread gets ×1.5 (×1.8 for a thread you gave him). The
  variety penalty still applies, so he doesn't do the same thing five times in a row.
- When an action finishes (`on_finish`), every matching step goes up by one. A finished thread
  emits a new `thread_done` event: pride and contentment, a memory, a timeline line, and it can
  become a milestone.

## Giving him a thread
- In the console: a box, "give Pip something to think about", e.g. "learn to bake".
- Your words are matched to his actions with the same word lists `intent.py` already uses
  ("bake" → `cook`, "stars" → `stargaze`, "learn about X" → a hobby). With a brain, the AI can
  suggest the match, but only from his real list of actions.
- If nothing matches, he says so honestly ("I'm not sure how I'd do that in my cottage") and no
  thread is made.
- If his head is full (5 active), he says so and it waits as paused until a slot frees up.
- You can remove threads you gave him. His own he finishes or drops himself.

## Limits and pausing
- Max 5 active. A thread with no progress for 7 days pauses; paused threads resume (oldest first)
  when a slot frees. Paused for 30 days → dropped, quietly, with no guilt-tripping.
- Never more than one thread per friend, per season, or per made thing.

## In his head (the prompt)
A short "ON YOUR MIND" block in the chat and decide prompts, e.g.
"- writing back to Fenwick (his letter about the dragonfly)  - looking after the beds this
summer (2 of 4 done)". He talks about them naturally and can be asked about them.

## The console under the screen
A thin, collapsible panel below the needs bar, monospace like a console:
```
ON PIP'S MIND                                           [–]
▸ write back to Fenwick ......................... 0/1
▸ look after the beds this summer ............... 2/4  ████░░
▸ learn about koi (hobby) ....................... 5/9  █████░
14:02  tended the beds → summer garden 2/4
13:15  new: write back to Fenwick (letter arrived)
[ give Pip something to think about…            ] [give]
```
It shows active threads with progress, the last few thread events, and the input box.
Remembered as open or closed between visits.

## API
- `GET /api/threads`: active, paused and recent done, plus the console log
- `POST /api/threads` `{text}`: give him one (returns his reply)
- `DELETE /api/threads/{id}`: remove one you gave him (404 for his own)
- `/api/state` gains a small `threads` summary for the console

## Tests (tests/test_threads.py)
- old `inner.json` without `threads` loads; save → load round-trip
- each kind starts from its event (letter_read, season_change, made_thing, project_started)
- one per friend / season / thing; max 5 active; the 6th pauses
- finishing matching actions advances steps; completion emits `thread_done` and a memory
- `pull()` raises matching actions and nothing else
- `write` only available with a letter thread; finishing it adds a letter to that friend
  (template, no brain)
- giving: "learn to bake" → a `cook` thread; nonsense → honest no, no thread; full head → paused
- owner can delete their own thread, not Pip's
- stale: 7 days → paused, 30 days paused → dropped
- a fast-forward run with `TIME_SCALE`: over a simulated summer day the garden thread advances

## Build order (each step works on its own and gets committed locally)
1. Thread engine in a new `app/threads.py` + the garden, make and hobby kinds + the pull hook +
   the prompt block + tests. (No UI yet: visible through `/api/threads`.)
2. The console under the screen.
3. Giving him a thread (input box + matching).
4. The `write` action and letter threads.
