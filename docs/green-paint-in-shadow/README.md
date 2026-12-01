# Paint turns green in shadow (NPR shader)

Status: **investigated, fix proposed but not applied.** The fix is in
[`shader_fix.diff`](shader_fix.diff) for review on another machine.

## Symptom

On `VHC_AgriculturalTrailer.Box`, the baked TEX paint looks red in the UV editor. On the
mesh, though, the paint patches on the side panel in shade come out bright green. Lit
faces stay red, and the unpainted base colour shades normally.

## Cause

`bands.py` `_graph()` recolours paint per colour channel against the part's Mid colour:

```python
safe_mid = g.vmath('MAXIMUM', mid, (0.001, 0.001, 0.001), ...)
ratio    = g.vmath('DIVIDE', color, safe_mid, ...)      # paint / Mid, per channel
shade    = g.vmath('MULTIPLY', shade, ratio, ...)       # ramp colour * ratio
```

The Box's "No part" Mid is a pure red, so its green and blue are almost zero. Dividing by
them inflates any green or blue in the paint enormously:

| | R | G | B |
|---|---|---|---|
| Mid | 0.488 | **0.003** | 0.009 |
| Baked paint (median) | 0.49 | 0.094 | 0.075 |
| ratio = paint / Mid | 1.0 | **31.6** | 8.4 |

The ramp's shadow stop is a brown that has about 12x more green than Mid:

| Ramp stop | Ramp colour | ramp x ratio | Looks |
|---|---|---|---|
| Lit | (0.755, 0.004, 0.020) | (0.76, 0.14, 0.17) | red |
| Mid | (0.488, 0.003, 0.009) | same as paint | red |
| Shadow | (0.149, 0.035, 0.026) | (0.15, **1.11**, 0.22) | **green** |

The unpainted base isn't affected because base = Mid, so its ratio is exactly 1.

## Proposed fix (`shader_fix.diff`)

Before comparing the paint to Mid, add Mid's brightness (RGB to BW) to both:

```
ratio = (paint + lum(Mid)) / (Mid + lum(Mid))
```

What this does:

- Paint equal to Mid still gives a ratio of 1, so untextured areas don't change.
- A near-zero channel in Mid can no longer blow up. On the Box in shadow, the paint becomes
  about (0.15, 0.06, 0.04), a dark red, instead of (0.15, 1.11, 0.22).
- Paint brighter than Mid still comes out brighter.

The patch also:

- Sets `NEWEST = "PAINT_FLOOR"`, so existing objects report "the shader needs an update"
  until **Update Shader** (`ppd.shader_update`) rebuilds them.
- Drops the stale "(lights)" from that problem message.
- In `tests/test_shader.py`, updates the expected value in "ALB is shaded like its part"
  and adds a regression check using the Box's colours. The paint must stay red in shadow;
  it renders (107, 71, 56).

Both `test_shader.py` and `test_parts.py` passed with the patch in Blender 5.3.

## Trade-offs to check before applying

- **Every textured object shades slightly differently.** Paint that differs from Mid takes
  on less of the ramp's colour shift than before.
- **Very bright paint still picks up some tint.** For example, white paint on a pure-red
  part goes greyish in shadow. That comes from the ramp's shadow stop being a different hue
  from Mid, not from this bug.
- **There's a scene-only alternative that leaves the code alone.** Make the part's shadow
  stop a darker version of Mid's own hue, e.g. about (0.15, 0.001, 0.003). This only helps
  that one part.

## Apply / test

```powershell
git apply docs/green-paint-in-shadow/shader_fix.diff
```

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b --factory-startup -P tests/test_shader.py
```

After installing, click **Update Shader** in Blender to rebuild the outdated objects.
