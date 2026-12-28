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
| `source/lookout_idle.png`, `lookout_run.png`, `lookout_ok.png`, `lookout_bad.png`, `lookout_warn.png` | the live monitor's lookout: volunteering, watching through her binoculars, saluting, shouting with the lenses blazing red, puzzled |
| `source/guard_change.webm` | the see-through film in which the lookout takes over from the inspector (1340 px, 24 frames a second, 5.9 seconds) |
| `prompts/lookout.json` | the same for the lookout |
| `prompts/guard_change.json` | the prompt and settings of the film |
| `prompts/mint_inspector.json` | the prompts, seeds and settings the pictures were made from |

The lookout joined on 27 December 2026: a sailor with a sky-blue ponytail and brass binoculars who takes
the inspector's place on the live monitor's card after a short chat with her. She is the second of five candidates, drawn with the
inspector's own style prompt so that the two look right side by side.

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
   The lookout's pictures are cut the same way. Each is cropped above its ragged lower end, since she
   leans over the bottom edge of the card, and the top of her cap, whose outline is open, is kept with
   `--keep`:

   ```
   python tools/cut_white.py idle_raw.png art/source/lookout_idle.png --max 480 --crop 0,0,1024,884 --keep 359,184,358,163,366,147,380,132,400,121,425,117,445,117,458,121,466,130,480,150,470,175,420,195,380,195 --keep 474,14,492,3,502,0,528,0,528,9,506,12,488,22,478,34
   python tools/cut_white.py run_raw.png art/source/lookout_run.png --max 480 --crop 0,0,1024,900 --clear 395,490,462,548 --clear 588,500,700,560
   python tools/cut_white.py ok_raw.png art/source/lookout_ok.png --max 480 --crop 0,0,1024,930
   python tools/cut_white.py bad_raw.png art/source/lookout_bad.png --max 480 --crop 0,0,1024,975 --clear 600,440,716,512
   python tools/cut_white.py warn_raw.png art/source/lookout_warn.png --max 480 --crop 0,0,1024,1000
   ```
4. **Animation**: `tools/make_idle_loop.py` builds the loop from the cut-out main picture and the
   cut-out eyes-closed picture (full size, before `--max`), with no video model: the eyes come from the
   second picture where the two differ, and slow breathing, one blink, a glint across the magnifying
   glass and motes of light rising beside it are drawn on top. Each effect repeats with the loop.

   ```
   python tools/make_idle_loop.py main_cut.png blink_cut.png art/source/mascot_anim.webp
   ```

   The positions of the glass and the eyes are fractions of the main picture, set at the top of the
   script; a new main picture needs them checked.
5. **Change of guard**: MiniMax H3 drew the film between two given frames, in ComfyUI on our own computer: the
   inspector alone in her place on the live monitor's card, and the lookout alone in the same place. The film
   therefore starts and ends exactly on the pictures the window shows before and after it. The wall behind them is
   light gray, since the model kept changing a strong key colour. `tools/cut_clip.py` takes the wall out (it also
   needs ffmpeg). The film is joined from two takes (see the prompt file);
   they are not kept in the repository:

   ```
   python tools/cut_clip.py guard_change_raw.mp4 art/source/guard_change.webm
   ```
6. **Into the program**: `python tools/make_assets.py` embeds them in `codex_routing_assets.py`, writes
   `docs/icon.ico` and the copies in `docs/`. Then
   `python tools/make_screenshots.py` and `python tools/make_social_preview.py` redraw the README
   screenshots and the social preview card.
6. **One-minute tour**: `intro/script.json` holds the nine lines in four languages and the way each is spoken, and
   `intro/stage.html` the cards around the window. The English, Japanese and Chinese lines were read by Sera, a
   synthetic voice, with Fish Audio S3 Pro (`s3-pro-free`); each was transcribed again and compared with the script.
   Her voice sample and the separate recordings are not kept in the repository. Every line starts at the same moment
   in all three voices, so one picture and one set of subtitles fit them all:

   ```
   python tools/make_intro_video.py VOICES
   ```
