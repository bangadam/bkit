# bkit driver for `annotated-e2e-acceptance`

`bkit_proof.py` is the default browser driver for the `annotated-e2e-acceptance` skill on
macOS. It drives the `bkit` CLI, records one MP4 per case with `bkit video-start` /
`video-stop`, draws the red pointer (`pointer on`) and red boxes (`mark`), and writes the
same proof timeline JSON that the skill's `compose_proof.py` consumes (title cards,
address strip, caption band, reading time).

## Requirements

- `bkit` on `PATH` (or `BKIT_BIN=/absolute/path/to/bkit`).
- A Dormer engine on `PATH` that advertises `preview_video_start`,
  `preview_video_mark` and `preview_video_pointer` in `dormer list` (the local fork does;
  upstream `24a24bd` does not). Or pass `engine='/dir/containing/dormer'`.

## Example

```python
import sys
sys.path.insert(0, '/path/to/annotated-e2e-acceptance/scripts')
from bkit_proof import Proof

with Proof('/tmp/proof/case1.mp4', label='KASUS 1 DARI 2 · STAF') as p:
    p.open('https://example.test/cart')
    p.start()
    p.cap('Kita buka keranjang.')
    p.box('role=button[name="Cart"]')
    p.click('role=button[name="Cart"]')
    total = p.eval_json("document.querySelector('#total').textContent")
    p.pass_cap('Totalnya sama: 2 barang.', lambda: total == '2')
    p.wait(1200)
    p.box()
```

Then compose with the skill's composer (same command as the Playwright driver, `.mp4`
clips instead of `.webm`):

```sh
python /path/to/annotated-e2e-acceptance/scripts/compose_proof.py \
  --out proof.mp4 --sheet sheet.png \
  --part "Kasus 1: keranjang|Isi keranjang tetap ada" /tmp/proof/case1.mp4 /tmp/proof/case1.json \
  --closing "Selesai|1 kasus terbukti"
```

The skill falls back to `playwright-cli` + `proof-driver.js` when bkit or a video-capable
engine is unavailable, or when a case needs Chromium/cross-browser or `run-code`.
