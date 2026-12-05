# Where the look styles come from

DumbConvert has three look styles (`engine.STYLES`, the Style menu on the finish page):

- **DumbConvert** (`dc`): DumbConvert's own look, as before the styles.
- **Middle ground** (`middle`, the default): DumbConvert with Negative Lab Pro's tone, cast removal and colour.
- **NLP Desktop** (`nlp`): also NLP's neutral greys and its per-frame behaviour.

A style is a base under the sliders. With every slider at its middle, the photo shows the style. The sliders move from there.

## The measurements

The NLP numbers come from Negative Lab Pro Standalone 1.0.0 (engine 2) with all defaults:

1. **Real scans.** NLP's exports of 32 rolls (about 640 frames) against DumbConvert's renders of the same scans. Each pair is aligned, and colour is compared in CIELAB and Oklab.
   - The tone values in `_NLP_TONE` come from a search for the global slider values that bring DumbConvert closest to NLP. The median dE00 drops from about 10 to 7.5. Some rolls were held out of the search.
   - `colour_bands.py` measures, per colour-mixer band, NLP's hue turn and chroma against DumbConvert's, and the tint of NLP's near-greys by lightness. These give `_NLP_MIXER` and the `nlp` grey balance.
2. **Synthetic negatives of known density** (`make_negatives.py`). Rolls with exposure brackets, colour casts, scene content, negative contrast and film bases, each frame with a grey wedge and a colour chart. They show how NLP responds to each input:
   - Casts: NLP removes about 82 % of a cast, DumbConvert 76 % (cast removal 0.2). Cast removal 0.35 removes 82 %.
   - Exposure: NLP keeps 7.7 L* per stop of a frame's exposure difference, DumbConvert 4.9. `exposure_keep` 1.6 gives 7.7.
   - Scene: NLP's balance follows what is in the picture. A fixed chart moves by a median dE00 of 1 to 7 when only the scene changes. DumbConvert's moves 0.2 or less. `picture_balance` balances on the whole picture (grey world). At 1 it moves the chart by 0.7 to 2.7. On the real scans it takes DumbConvert further from NLP (median dE00 8.6 to 9.3, colour weaker), so the `nlp` style leaves it at 0.

## Findings not used

- On the synthetic negatives NLP's shadows print cyan. On real scans NLP's greys are neutral at all levels, so the styles follow the real scans.
- On the synthetic negatives NLP's chroma is 1.17 times DumbConvert's. On real scans it is about the same overall; only the per-band differences are used.
- NLP's "Convert n photos" converts each frame on its own. The only roll mode is Sync Settings from one frame. DumbConvert's roll analysis is kept in every style.

## How close each style comes to NLP

58 frames of rolls held out of the search, median and mean dE00 against NLP's exports (lower is closer):

| style | median | mean | grey b* (NLP about +0.5) |
|---|---|---|---|
| DumbConvert | 10.1 | 12.3 | +1.9 |
| Middle ground | 8.6 | 11.2 | +2.1 |
| NLP Desktop | 8.6 | 11.1 | +0.3 |

## Stocks with their own look

NLP renders Harman Phoenix 200 (2023) about 14 L* brighter and much softer than DumbConvert, and the average look moves it little. Its tone was fitted on its own (all 11 tone and colour sliders on the plain DumbConvert look, from 27 frames of two rolls) and is in `engine.STOCK_LOOKS`. The NLP-based styles use it in place of their usual tone; the colour mixer and cast removal stay the style's. On the 14 frames held out (every third frame):

| look | median | mean | dL* |
|---|---|---|---|
| DumbConvert | 11.8 | 12.2 | -13.6 |
| Middle ground, usual tone | 10.9 | 11.0 | -11.3 |
| Middle ground, Phoenix tone | 4.6 | 5.1 | -0.2 |
| NLP Desktop, Phoenix tone | 5.1 | 5.1 | -0.4 |

The fit sits near the ends of the sliders (density 0.15 of 0..3, contrast 1.87, saturation 0.66), so a frame's own Density can go only a little lower before it stops at zero.
