# Optional: a text to type along

Some people remember a summary better after typing it. A video can have a **typing text**, and the library then shows a *⌨ Type* button that opens
a typing page with speed, errors and progress. Only make one when the user asks for it.

## Where the files go

The text goes in a `typing` folder next to the `explainer-video` folder. The label is the middle part of the video's file name:

```
lecture4/
├── slides.pdf
├── explainer-video/
│   ├── script_ch4_en.json          with "output": "explainer_ch4_en.html"
│   └── explainer_ch4_en.html
└── typing/
    ├── ch4.txt                     the text
    ├── ch4.figs.json               optional: figures per block
    └── ch4/slide14.png             an image for it
```

A video without a label, such as `explainer_en.html`, uses `typing/en.txt`.

## The text

Plain text in blocks with an empty line between them. The first line of a block is its title and is typed too.

```text
Linear probing
if a slot is taken, try the next one until a slot is free
a lookup follows the same path and stops at a free slot

Cost of a failed lookup
the lookup walks to the end of the run, so it grows with the square
| load 0.7: (1 + 1/0.3^2) / 2 = 6.1 slots
| load 0.9: (1 + 1/0.1^2) / 2 = 50.5 slots
```

- Keep a block at 20–60 words: it is saved when it is finished, so the user can stop after any block.
- Use characters that are on every keyboard: no arrows, Greek letters or typographic quotes. Write "alpha", "->" and "^2".
- A line that starts with `| ` is **not typed**. It is for calculations and numbers. It appears below the figure, and in its place in the reading
  mode (*📖 Read*, or `alt`+`r`).

## Figures per block

`<label>.figs.json` next to the text, with the title of a block as the key:

```json
{ "blocks": { "Linear probing": [{ "src": "ch4/slide14.png", "caption": "Slide 14: inserting a key" }] } }
```

Paths are relative to the `typing` folder and must stay inside the folder above it. Make the images with `crop.py`. *Second screen* shows the
figures in a window of their own that follows the typing.

## On the typing page

After each block the page waits with the figures of that block in view, until the user presses `enter`. *Wait after each block* in the sidebar
switches this off. The page remembers this and the choices below in the browser, for all texts.

| Keys | |
|---|---|
| `alt`+`i`, or *Figures* | Shows or hides the figures. Hidden figures still appear while a finished block waits |
| `alt`+`b`, or *Figures below* | Puts the figures below the text, or beside it again. A window of 1200 pixels or less has no room beside the text: put them below there |
| `ctrl`+`↑` / `↓` | Moves the typing lines up or down |
| `alt`+`m` | Ignores the mouse and trackpad while typing. After `esc` they work again. A tap on a touch screen still gets through |
| `alt`+`r` | Reading mode |
| `tab`, `esc` | Restarts the block, pauses |

On macOS these are `option`+letter and `option`+`↑` / `↓`.

## Changing a text that was already typed

Progress belongs to a hash of the typed text of a block, so an edited block counts as new. Carry the progress over with
`scripts/typing_remap.py` of this skill:

```
python typing_remap.py typing/ch4.txt            # compares with the last commit and shows what it would do
python typing_remap.py typing/ch4.txt --apply    # makes a backup of the library, then does it
```

Not in git? Give the old version with `--old <file>`. Blocks are matched by title, so do not change the title and the text in one go.
