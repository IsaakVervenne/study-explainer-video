# Recipe: a video of a paper

A complete, short example is [example-script.json](example-script.json): 7 chapters and about 3 minutes on a two-page document. A real paper
gets more chapters, as in the table below. Take over the **structure and the rhythm**, not the content.

## What makes such a video work

1. **A concrete hook first.** Not "in this paper the authors investigate…", but a situation: *"The same lookup took two steps last week. Now it
   takes fifty."* If the paper has a telling snippet or picture, show it right away.
2. **The real tables and figures, with highlights.** The voice says "Table 1" while the row lights up. That way the viewer learns to read the
   table itself, and can explain it later. **Never draw your own chart that repeats the paper**: show the source and mark it.
3. **One main message per chapter**, in the heading: *"Failed lookups get expensive first"*. The heading is a claim, not a topic.
4. **Every number with a meaning and a page.** Not only "49 slots", but also what that means ("eight times as many, for a table that is only a
   little fuller") and where it is ("Table 1, p. 1").
5. **Statistics in plain words.** An odds ratio of 0.11 becomes *"far below chance: these two rarely go together"*, and a pause question then
   lets the viewer say it themselves.
6. **Being critical.** The limitations are on screen ("⚠️ Random keys only"), with the question the viewer still has to look into.
7. **The link with the viewer's own context** (from the profile), clearly marked as *"My interpretation, not from the paper"*, plus a pause
   question that applies the paper to that context. No context in the profile? Leave these chapters out.
8. **An ending that guides the reading:** which 4–5 parts to read yourself (about 20 minutes), which figures are good for a slide, and which
   critical questions remain.

## Structure of a standard video (12–18 min)

A guide for a paper of 10 to 20 pages: about 15–17 scenes, 60–70 beats and 2,000–2,500 words.

| # | Scene | Layout | Beats | Content and elements |
|---|---|---|---|---|
| 1 | Title and hook | stack | 3 | `title`, then `clear` + a `figure` of the most telling piece of the paper with a red `mark` on the core, and one `text` ("Today: …") that says what the video promises |
| 2 | Background: the key term | split | 4–5 | 2 `bullet`s with the definition, a `figure` with an example from the paper + a `mark` with a `label`, a `note` (red) with the main insight, a `note` (blue) with the link to the context |
| 3 | Why this study? | split | 4–5 | A `figure` that shows the problem, `bullet`s with what earlier work lacked, and a `note` (yellow) with the research questions |
| 4 | The method in one picture | stack | 3 | The overview figure of the paper, then `clear` + a `flow` that redraws the pipeline step by step (with the real numbers), and a `note` on the step that matters most to the viewer |
| 5 | Method: the detail that makes it credible | split | 3–4 | `bullet`s with the setup, `note`s on why it has to be done this way and how good it is (precision, agreement), and a ⚠️ `note` with the main limitation |
| 6 | Pause question 1 | stack | 2 | A `quiz` (`wait: true`) about the **why** of the method, then `reveal` with the answer, a number and a page |
| 7 | Result 1: the main table | stack | 4–5 | A `figure` of the most important table, then 2–3 beats with one yellow `mark` on a row each, then `clear` + a `flow` without arrows with 3 key numbers (`value`, `label`, `sub` with the source) |
| 8 | Result 2: the most surprising insight | stack | 3–4 | A `flow` with the distribution, a `text` with examples, a `note` (blue) with the consequence |
| 9 | Result 3: a trend | split | 4–5 | `bullet`s with the levels, a `figure` of the table, 2 yellow `mark`s on the rows that show the trend, a `note` with the authors' conclusion |
| 10 | Result 4: a figure that shows a contrast | split | 4–5 | A `figure`, red `mark`s with a `label` on the 2 most important cells, two `note`s (red and blue) that put the groups side by side, a yellow `note` with the consequence |
| 11 | Pause question 2 | stack | 2 | Let the viewer explain a statistical term in their own words, and why it matters |
| 12–14 | Going deeper (a case, the mechanism, a counterexample) | either | 4–5 | Concrete examples from the paper (`figure` of a snippet, `bullet`s), a `note` with a striking sentence of the authors (paraphrased, with the page), a ⚠️ reservation |
| 15 | What does this mean for the viewer? | stack | 5–6 | A `text` ("My interpretation, not from the paper"), then 4–5 `bullet`s: **finding → consequence for the context**, one per beat |
| 16 | Pause question 3 | stack | 2 | A situation from the context ("A colleague says … What do you answer, with two numbers from the paper?") |
| 17 | Read it yourself | split | 3 | 5 `bullet`s with sections and figures and their pages, a `note` on which figures are good for a slide, a red `note` with critical questions |

Not every paper has this shape. Replace scenes 7–14 by what the paper really brings. An attack: threat model → attack → results → defences that
fail. A benchmark: setup → metrics → results per system → lesson. Keep the rhythm: hook, terms, method, pause question, 3–5 results with the real
figures, pause question, context, pause question, read it yourself.

## Triage video (4–7 min)

For when the viewer wants to know whether a paper is worth reading.

1. Title and hook (1–2 beats): the claim in one sentence.
2. What do they do? One `flow` with the approach (2–3 beats).
3. The main result, with **one** figure or table and a highlight (2–3 beats).
4. How relevant it is for the context in the profile (2–3 beats): what can you do with it?
5. **Verdict** in a `note`: *read* / *only §x and Table y* / *skip*, with the reason. Also: is it peer-reviewed, and is there code or data?

No pause questions, or one at most. Put the verdict in the spoken text too, so the transcripts of a series of triage videos work as a reading
list.

## Length and beats

- One beat is 1–4 sentences (20–70 words) plus what appears at that moment. Split long beats: every sentence that points to something new on
  screen gets its own beat.
- A scene has 2–6 beats. More than 6: split it, or use `clear`.
- In `split` the left column holds about 4 short bullets, or 2 notes and 2 bullets. More makes the text shrink.
- Count on 150 words per minute at 1×. The player starts at 1.25×.

## Highlights: do not trust the first guess

Estimate a `rect` from the grid of `pdf_pages.py`, but note that the grid shows fractions **of the page** and a mark needs fractions **of the
cut-out**: `x = (page_x - clip_x0) / (clip_x1 - clip_x0)`, and the same for y. Then look at the pngs of `build.py --check`. A mark that sits one
row too low is the most common mistake, and the voice then says something that the picture contradicts.
