# brand-canvas

Builds a brand identity and website visual design as one claude.ai Design canvas that grows board by board, stopping for your decision after each stage.

## Use

Ask for a logo, brand identity, visual direction, wordmark or font options, or "a visual design for the site" for a company, product or app.

## Stages

| Stage | What you get | You decide |
|---|---|---|
| 1. Direction | Three marks with lockups and favicons, a colour and type system, home page mockups at 1440 and 390 wide | the feel, and whether to explore more marks |
| 2. More marks | Ten marks that differ in kind, not detail | which mark (you can hand-edit it on the canvas) |
| 3. Pick | The chosen mark swapped into the mockups | the mark and its small-size build |
| 4. Wordmark | Ten typefaces beside the chosen mark | the typeface |
| 5. Apply | Mockups and system updated to your choices | the canvas becomes the spec for the build |

It gathers the brief one question at a time, reads each product's own repo for real colours and features, and never invents copy: missing facts become `[PLACEHOLDER]`.
Your hand edits on the canvas are read and carried through to every instance of the mark.

## Requirements

- Claude Code with the claude.ai Artifact tool (Design canvas type).
- Python 3 for the board generators (standard library only).

## Files

- `SKILL.md`: the stages and rules.
- `REFERENCE.md`: canvas mechanics, board specs and the quality bar.
- `scripts/`: `marks_board.py` and `type_board.py` generate the two big boards from a JSON spec; `add_board.py` adds a board to the canvas index.
- `examples/zewify/`: a finished canvas, its six boards and the specs behind the generated ones.
