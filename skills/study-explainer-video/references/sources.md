# Adding what is not in the source, and verifying it

Slides often explain little, and a paper assumes background knowledge. You **may** add to it from your own knowledge, a textbook or the
internet. But the viewer has to be able to trust that **nothing is misleading**. What is not verified is not told as a fact.

## Order of sources

1. **The source itself**: slides, paper, speaker notes. This goes first. For an exam it is the truth, even when another source words it
   differently.
2. **Material of the course in the same folder**: the textbook, exercises with solutions, a list of what to know, old exam questions. Run
   `extract_text.py` and read the right chapter, not the whole book.
3. **Reliable sources online**: standards and specifications (RFCs, IEEE, datasheets, official documentation), university course pages,
   peer-reviewed papers, and Wikipedia only for established, uncontroversial basics. No forum or blog as the only source of a fact.
4. **Your own knowledge**: only for explanation and intuition. Check concrete facts (numbers, formulas, definitions, years, names of protocol
   fields) with 2 or 3 before you use them.

## Rules for verifying

- Every **fact that is not in the source** (number, formula, definition, claim about how something works) can be found in at least one source
  from 2 or 3. For numbers and formulas preferably two independent sources, or a primary one (standard, datasheet, textbook).
- **Formulas and calculations:** check them. Work out an example, in Python if you can, and check units and limits.
- **Does it contradict the source?** Follow the source, and mention the difference briefly ("the slides say X; RFC 9293 words it as Y").
- **Cannot be verified?** Leave it out. If it is useful, mark it as uncertain ("probably", "not checked"). Never guess.
- For a paper: do not "add" results or claims from other papers without naming them.

## Marking

The viewer always knows what comes from the source and what was added:

- **Video:** an addition is a `note` with `➕` and its source, for example `➕ Extra (not in the slides): … (RFC 9293 §3.4)`. Say it in the
  voice too: "This isn't on the slides, but it helps to know that…".
- **Summary:** `*(added: <source>)*` after the bullet, or a block `> ➕ Added (<source>): …`.
- **Transcript:** comes along by itself through `say`.
- If you used web sources, end the summary (or the last chapter of the video) with a short list **Sources outside the slides** with links.

## Scope

Additions help to **understand** the material, not to extend it. Respect the limits of the course ("not for the exam", "pseudocode only").
Keep extra context short, and say when it is not part of what has to be known.
