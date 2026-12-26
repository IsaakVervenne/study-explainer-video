# Style

## Tone

- Like a good explanation on video: speak to the viewer ("you"), ask a rhetorical question now and then ("So what is in that table?"), and be
  enthusiastic about what is surprising, without hype.
- Short sentences. One idea per sentence. Active: "The authors run every test twice", not "Every test was run twice by the authors".
- Announce what comes ("Let me redraw the middle part, step by step"), and point to what is on screen ("Look at Figure 1. On the left…").
- No filler ("In this video we will explore the fascinating world of…"). Start with the hook.
- Honest: say what the authors claim ("According to the authors, …"), what you conclude ("My interpretation: …"), and what is uncertain or
  limited. No number, quote or claim that is not in the source, unless it is a **verified and marked addition** ([sources.md](sources.md)).

## Matching the level to the viewer

The profile says what the viewer already knows.

- **Known terms** (in the profile): do not explain, at most repeat in five words. Viewers find an explanation of the basics patronising.
- **New terms that the rest needs:** explain at first use, with a concrete example from the source, and on screen as a `bullet` or `note`.
- **Statistics and mathematics:** first the intuition in one sentence, then the number, then what it means for the conclusion. Formulas only
  when they are the point.
- **Depth:** follows the goal. *Triage*: what it is and whether it is relevant. *Understanding*: the mechanism and the real tables. *Exam*:
  every definition, formula and standard example from the slides.
- In doubt between too easy and too hard: a little harder, with one sentence of explanation.

## Writing for the voice (`say`)

A text-to-speech voice reads the text, so write it the way it should sound:

- File names and code: `config.yaml` → "config dot yaml", `GPT-5.2` → "GPT five point two", `curl | bash` → "curl piped into bash".
- Numbers: English voices read "98,380", "84.2 percent" and "0.11" well. Dutch voices read "98.380" and "84,2 procent" well. In doubt,
  write them out.
- Formulas in words: "E equals m c squared".
- Abbreviations that are spelled out may need spaces or full words: "research question one" sounds better than "RQ1".
- No markdown, emoji or parentheses in `say`: parentheses cannot be heard.
- English terms in a video in another language: keep them few, because the voice pronounces them in its own language.

## Visual rules

- **The real source on screen** (cut-out plus highlight) for every result. Redraw (`flow`) only a pipeline, a funnel or a few key numbers side
  by side, with the real numbers and the source in `sub`.
- One new element per beat (a `flow` counts as one). Show it when the voice starts talking about it.
- Colours mean something: **red** = danger, limitation, what fails · **blue** = context, definition, your own interpretation · **green** = what
  works, good news · **yellow** = main message, research question, tip.
- Text on screen is shorter than what the voice says: at most two lines per element.
- Every `figure` has a `caption` with its name in the source and the page: "Table 1, p. 1: …".
- Quotes on screen: short, one sentence, and preferably a cut-out instead of retyped.

## Pause questions

- Three per standard video: after the method (*why* do they do it this way?), after the main result (a term in your own words), and at the end
  (apply it to the viewer's own context, with numbers from the source).
- The question is on screen and is read out, with "press space when you're ready". The answer (`reveal`) is short, with numbers and a page, and
  is spoken too.
- No yes/no questions, and none that can be answered from what was just on screen. The viewer has to connect something.
