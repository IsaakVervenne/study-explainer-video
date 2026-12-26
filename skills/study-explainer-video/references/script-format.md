# Format of the script json

```jsonc
{
  "title": "“Paper title”, explained",
  "subtitle": "Authors, venue year",                  // also on the start screen and in the transcript
  "lang": "en",                                       // language code. Buttons and quiz labels: en and nl, anything else gets English
  "pdf": "../paper.pdf",                              // default source of the figures, relative to this json
  "output": "explainer_en.html",                      // optional, relative to this json; default explainer_<lang>.html. Keep the prefix
                                                      // explainer_, or the library does not see it. A label may go in between: explainer_ch3_en.html
  "engine": "edge",                                   // optional: edge (online, default), kokoro (local, English), silent
  "voice": "en-US-AndrewMultilingualNeural",          // optional for en and nl, required for another language with edge
  "rate": "+0%",                                      // speaking rate; the viewer can also change the speed in the player
  "math": false,                                      // true = $…$ and $$…$$ become formulas (KaTeX). Then write amounts as "USD" or "dollar", never with $
  "topic": "Networks",                                // optional: topic in the library, instead of the folder of the project profile
  "scenes": [{
    "chapter": "Result 1",                            // small, above the heading (optional)
    "heading": "Failed lookups get expensive first",
    "layout": "stack",                                // "stack" (centred, below each other) or "split" (text left, figure or code right)
    "beats": [{
      "say": "What the voice says.",
      "clear": false,                                 // true = empty the canvas before this beat
      "wait": false,                                  // true = pause after this beat until the viewer presses space (pause question)
      "dur": 2.0,                                     // only for a beat without "say": how long it stays, in seconds
      "add": [ /* elements */ ]
    }]
  }]
}
```

## Elements

| `type` | Fields | Notes |
|---|---|---|
| `title` | `text`, `sub` | Large title (first scene) |
| `text` | `text`, `size`: `big` / `small` | Inline: `**bold**`, `` `code` ``, `==highlighter==`, `\n` = new line |
| `bullet` | `text` | With an arrow in front |
| `note` | `text`, `color`: `yellow` / `red` / `blue` / `green` | Box with a sketched border |
| `flow` | `boxes: [{icon, value, label, sub, color}]`, `arrows` (default true) | Boxes: with arrows a pipeline or funnel, without arrows key numbers side by side. `color`: `blue` / `red` / `green` / `gray` |
| `figure` | `id`, `page`, `clip: [x0,y0,x1,y1]` (fractions of the page, default the whole page), `pdf` (optional, another source), `h` (max height in px, default 560), `w` (max width in px), `caption` | Cut-out of the pdf at 220 dpi |
| `mark` | `target` (id of a figure), `rect` (fractions **of the cut-out**), `color` (`yellow` = highlighter; `red` / `blue` / `green` = frame), `label`, `shape: "ellipse"` | Highlights a row, cell or formula. The player puts the `label` where it covers least. Keep labels under 20 characters; `$…$` is allowed. On a **dark** figure `yellow` is invisible: use a frame |
| `code` | `title`, `text`, `bad: [line numbers]` | Dark code window; `bad` lines in red |
| `quiz` | `id`, `q`, `a` | Pause question; the answer stays hidden until a `reveal` |
| `reveal` | `target` | Shows the answer of a quiz |
| `dim` / `undim` | `target` or `targets` | Fade an element or bring it back (it needs an `id`) |

Any element can have an `id`. In `split`, `figure` and `code` go right and the rest goes left; `"side": "left"` or `"right"` overrides that.
`build.py` refuses a script with an unknown element, a mark outside the cut-out or a target that is not on screen, and names the beat.

## The canvas

1600×900 px. The heading is at the top and the content area runs from y = 200 to 790. In `split` the left column is 42% wide. Figures scale to
`h` and to the column width. A table with many rows: `h` 520–560 in `stack`. A small table in `split`: `h` 300–350 with `w` 700–760.
