# Mascot art

The mint inspector, made on 21 December 2026: a young detective with long mint-green twin-tails, a
beige beret and trench coat, a mint scarf and a gold-rimmed magnifying glass. She replaced the
half-elf seer, who had replaced the little hoodie detective and, before her, the lavender cat
detective.

| File | What it is |
| --- | --- |
| `source/mascot.png` | main picture: from her beret down to her waist, peeking through the magnifying glass with a grin, a hand on her hip |
| `source/icon.png` | the same picture cut to her face and the glass, for `docs/icon.ico` and the round avatar in the window |
| `source/mood_ok.png`, `mood_rerouted.png`, `mood_idle.png`, `mood_error.png` | the four moods: a happy smile with a hand on her heart, a sharp point with the glass blazing red, dozing with the glass hugged to her chest, a puzzled frown with the glass fogged up |
| `source/mascot_anim.webp` | the idle loop (240 px, 12 frames a second, 72 frames); the READMEs show this file |
| `prompts/mint_inspector.json` | the prompts, seeds and settings the pictures were made from |

## How they were made

The tools need Pillow and numpy; `tools/cut_white.py` also needs rembg and scipy.

1. **Pictures**: NovelAI Diffusion V5 (`nai-diffusion-5-full`, 1024x1024, 28 steps, scale 5.5,
   `k_euler_ancestral`, karras), one picture per prompt in `prompts/mint_inspector.json`, each on a
   plain white background. Five candidates in different looks were drawn first; the fifth, the mint
   inspector, was picked, and the main picture and the moods were then drawn from one written
   description of her. No picture from an existing work was attached.
2. **Eyes closed**: NovelAI's inpainting (`nai-diffusion-5-full-inpainting`) drew the main picture
   again with only her eyes closed. It took two runs, one for each eye; the closed eyes were taken
   from each through a feathered ellipse, well inside the redrawn area, so the rest of the picture is
   pixel for pixel the main picture. The JSON lists both runs.
3. **Cutting out**: `tools/cut_white.py` takes the white background out. Her hair is mint green, so the
   green key that earlier mascots were drawn for (`tools/key_green.py`) would eat it. The raw renders
   are not kept in the repository:

   ```
   python tools/cut_white.py main_raw.png art/source/mascot.png --clear 712,175,765,350 --max 384
   python tools/cut_white.py main_raw.png art/source/icon.png --clear 712,175,765,350 --crop 285,0,745,460 --max 384
   python tools/cut_white.py mood_ok_raw.png art/source/mood_ok.png --max 384
   ```

   and the same for the other moods. `--clear` names the one pocket of background, beside her right
   ear, that a stray strand of hair walls off.
4. **Animation**: `tools/make_idle_loop.py` builds the loop from the cut-out main picture and the
   cut-out eyes-closed picture (full size, before `--max`), with no video model: the eyes come from the
   second picture where the two differ, and slow breathing, one blink, a glint across the magnifying
   glass and motes of light rising beside it are drawn on top. Each effect repeats with the loop.

   ```
   python tools/make_idle_loop.py main_cut.png blink_cut.png art/source/mascot_anim.webp
   ```

   The positions of the glass and the eyes are fractions of the main picture, set at the top of the
   script; a new main picture needs them checked.
5. **Into the program**: `python tools/make_assets.py` embeds them in `codex_routing_assets.py`, writes
   `docs/icon.ico` and the copies in `docs/` and `design_handoff_routing_detector_ui/assets/`. Then
   `python tools/make_screenshots.py` and `python tools/make_social_preview.py` redraw the README
   screenshots and the social preview card.
