# Recipe: a summary and a video of a lecture

Goal: **revise** or **study** a lecture (slides as pptx or pdf, perhaps with notes, a textbook or exercises). First a summary, if the user asks
for one. Then the video, based on the summary and the slides.

## 1. Collect the source and the course material

Look at what is in the course folder first, and not only at the slides of this lecture:

| What | What for |
|---|---|
| Slides (pptx or pdf) | The source. Run a pptx through `to_pdf.py` first (one pdf page is one slide, so refer to "slide n") |
| Study guide, list of what to know | The **limits**: which sections count, and what does not ("pseudocode yes, Python code no"). Always respect them |
| Textbook (pdf) | To add to slides that explain little. Read only the right chapter (see [sources.md](sources.md)) |
| Exercises with solutions, old exam questions | What kind of questions to expect, and the standard examples |
| Earlier summaries by the user | The style (see the base profile) |

Then:
- Run `extract_text.py` to a temporary folder. Slides often hold little text: render the ones with diagrams, formulas or charts with
  `pdf_pages.py` and look at them, because that is where the content is.
- Speaker notes in a pptx are often valuable. A pptx is a zip file: the notes are in `ppt/notesSlides/notesSlide*.xml`.
- If the slides explain too little to understand the subject, add to them as in [sources.md](sources.md): the textbook first, then reliable
  sources online. **Always verified and marked.**

## 2. Summary

**If a profile names a summary style or an example, follow that** (structure, language, notation, screenshots). Look at the example itself, a few
pages of it, and take over its form.

Files, by default in `<folder of the slides>/explainer-video/` (or the place in the profile):
- `summary_<lecture>.md`
- `summary_<lecture>_images/` with cut-outs of slides (`crop.py <pdf> <slide> <png> [clip]`), included as
  `![slide 12](summary_<lecture>_images/slide12.png)`
- `exam-questions_<lecture>.md`, if the user wants them or the profile says so

### Default style (when the profile says nothing)

```markdown
# DATA STRUCTURES

- Material: slides of lecture 4, textbook ch. 11 · Exam: written, sections 11.1–11.4 (study guide)

## CH4: HASH TABLES

### LINEAR PROBING
- Slot taken → try the next one, until a free slot
- Lookup follows the same path
  - stops at the key: found
  - stops at a free slot: the key is not in the table
- Load α = share of slots in use; lookups get slow when α is high

![slide 14: inserting with linear probing](summary_ch4_images/slide14.png)

> ➕ Added (textbook §11.4): … *(only if the slides do not explain it)*
```

- Language: that of the profile, or else that of the slides.
- A heading `CHx: TITLE` per chapter, and a heading in CAPITALS per topic, in the order of the slides.
- Nested bullets in telegram style, close to the wording of the slides, with their examples and analogies.
- **Many cut-outs of slides**: every diagram, figure, table or formula that is easier to see than to read. A cut-out (`clip`) is better than the
  whole slide. Put the slide number in the alt text.
- Formulas in LaTeX (`$…$`), with the meaning of the symbols and the units.
- Leave out nothing that falls within the limits. What falls outside: leave it out, or mention it with "(not for the exam)".

### Exam questions (default style)

```text
ch4 hash tables - possible exam questions

1. linear probing
o	explain what happens when you insert a key and its slot is taken
o	why is looking up an absent key slower than looking up a present one
answer:
o	try the next slot until one is free, …
o	an absent key is only ruled out at the end of the run, …
```

Numbered topics with 1–3 questions, and below them `answer:` with short bullets. Base them on old exam questions and exercises if there are any.
Ask for insight ("why", "what happens if") and for calculations, and not only for lists.

**Stop after the summary** if that is all the user asked for, and ask whether to make a video.

## 3. Video

Set `"math": true` if there are formulas. Length: about 1 minute per 2–3 slides with content, 25 minutes at most. For a longer lecture make two
videos (part 1 and part 2) and say so.

| # | Scene | Content |
|---|---|---|
| 1 | Title and why | `title` (course, lecture), then one beat: which problem does this lecture solve, or why is it useful (a concrete device or situation) |
| 2 | Overview | A `flow` with the 3–5 topics of the lecture, in order |
| 3… | 1–2 scenes per topic | Term → intuition → the **real slide** (`figure`, with `clip` on the relevant part) with `mark`s on the formula or diagram → a worked example step by step (`note`s or `bullet`s with `$…$`). Additions from outside the slides: a `note` with `➕` and the source |
| after every second topic | Pause question | A question like on the exam: a calculation with simple numbers, or "what happens if …?" |
| last but one | Connections | A `flow` or `bullet`s: how the topics hang together, and the link with earlier lectures |
| last | Summary and exam tips | The core in 3–5 bullets, 2–3 pitfalls, what falls outside the exam, and the sources outside the slides if there were additions |

Formulas:
- On screen with KaTeX: `$V = L \\frac{di}{dt}$` in the json, with a double backslash. Say them in words in `say`.
- Always explain what every symbol is and its unit, and give the intuition ("the faster the current changes, the higher the voltage").
- A derivation: step by step, one line per beat, with what happens in that step.

Diagrams (circuits, pipelines, protocols, mechanical systems): show the slide, and follow the path that the voice describes with `mark`s.
