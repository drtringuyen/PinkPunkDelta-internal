# PinkPunkDelta-internal

Blender 5.3 add-on for the Pink Punk Delta production: setup, texture baking and a Procreate live link. N-panel tab **PPD**.

## Names

Everything follows from the object's name (F2) and its **key**, a random id it gets at Setup. The .blend's file name plays no part:

| | Example |
|---|---|
| File | `VHC_Tractor.blend` (any name) |
| Object | `Wheel` |
| Material | `MAT_Wheel` |
| Textures | `textures/ALB_`, `NOR_`, `SHD_`, `TEX_Wheel_k3f9a2c.png`, always 8192 x 8192 |
| Shader | `NPR_Wheel` (built from the object's parts and colors) |
| Procreate | `PPD_Procreate/To iPad/Wheel_k3f9a2c.psd` (`k3f9a2c`: the object's key) |

- A rename takes the material, images and files along. Only files carrying the object's own key are ever moved.
- **Save As / Save Copy** (Ctrl+Shift+S and File menu) asks about the textures. **Use This File's Textures** copies nothing: both .blends paint into the same files, so paint in one at a time. **Duplicate New Texture Set** gives every set-up object a new key and copies its textures and PSDs beside the new .blend, so the new file never paints into the old one's (its iPad canvases are new: Send to iPad again from it). **Cancel** saves nothing. Save Copy leaves this session as the original.
- **Shared textures** are listed in `textures/_shared.json`. While they are, a rename copies its files instead of moving them, and Clean Up leaves them alone, in every .blend that uses the folder. Delete that file once only one .blend is left.
- **Save Incremental** (`Tractor2.blend`) continues the same file: no fork.
- A .blend that got a new name some other way (a script, a copy in Explorer) while its original is still there is **locked**: 1.1 Setup says so, and bake, LiveLink, Send to iPad, renames and Clean Up wait. **Fork Textures** there forks it in place. When the original is gone (the project was moved), nothing is locked.
- **Old files** (names starting with the file name, `VHC_Tractor.Wheel`): 1.1 Setup says so. **Check All Links** takes the file name off and *copies* the textures to the new names, leaving the old files for any other .blend still using them. Clean Up offers them afterwards. Upgrade the main file before its test copies: a copy that finds its key already taken gets a new one.
- **Check All Links** checks and corrects it all, and scales textures that are not 8K. It also puts every face back on the object's own material (Setup Current does too): a face on another material shows none of the add-on's colors or Layers.
- A replaced file keeps one previous copy in `textures/_previous`.
- Shift+D makes a new object with its own material and no textures; Alt+D stays an instance.

## 0. iPad LiveLink
Connect the iPad once per PC: **Start LiveLink**, scan the QR code (**Setup Guide** beside Stop shows every step). Files from the iPad that no object answers to are listed here: **Assign** or drop each.

**Connection Details** (folds away): PC Address with the shared folder, the iPad User with its password, **Make iPad Login**, then the PC checks (Set Up This PC / Check Again). **Make iPad Login**: one Windows prompt makes a local Windows account (the **iPad User**, `ppdipad` unless you type another name) with a generated password, nothing to type. It can only open `PPD_Procreate` and cannot sign in at the PC. The panel shows the iPad User and its password on one line; the LiveLink page shows them to copy on the iPad, which logs in as Registered User with them (a Windows PIN never works over the network). The password is kept in Blender's config folder on this PC. **New iPad Password** gives it a new one; X removes the account.

The address contains a key: do not share the QR code.

The page, the QR code and the shared folder all use the PC's name (for example `AUCO.local`), so a new IP number changes nothing. If the iPad does not find the name, type the number into **PC Address**.

## 1. Color & Texture
Everything below works on the active set-up object, whose name heads this panel. A module switched off in Infos hides its step.

### 1.1 Setup Object
The file name with how many set-up objects it has and the 170 cm figure button beside it, the list of set-up objects, then **Setup Current** and **Check All Links** on one line. The X beside an object takes it out of the set-up objects (its material, outline and textures stay; Setup Current brings it back as it was).
Setup adds `GN_SharpTubes` and a `MAT_` material with the nodes `PPD_ALB`, `PPD_NOR`, `PPD_SHD`, `PPD_TEX` and the object's own shader `NPR_<name>`. An image node is linked into the shader only while it has an image. The add-on swaps the images on those four nodes and their links into the shader; the rest of the layout is yours.

#### The shader
| | |
|---|---|
| BASE | the split part's Mid color, flat |
| ALB | over BASE by its alpha (baked from the Original; erase it for the flat part colors) |
| TEX | over ALB by its alpha |
| NOR | bends the light before it is evaluated |
| Light | the part's ramp: Shadow, Mid, High. Painted ALB / TEX are shaded like the part (color x band / Mid) |
| Gloss | a highlight above the part's Gloss slider (its own scale: the highlight's strength) |
| Lights | every visible light counts, averaged (so 4 lights are not 4x as bright); Exposure scales it |
| SHD | gray: 0.5 changes nothing, darker pushes the light toward Shadow, lighter toward High |

Files made with an older version: **Check All Links** builds the new shader; the split parts stay.

### 1.2 Split Parts
Edit Mode: select faces, **Add Split Part**. Each part, and the faces in no part, has a color bar: Shadow, Mid, High, and beside it Gloss (color and slider).
- The main color (Mid) is first in the part's header; the button beside the name fills the ramp from the Concept Palette (without one, it estimates the shades from the main color).
- **View switch (trial):** *1 Bar* (below), *2 Ramp* (a list like Vertex Groups: one line per part with Default (faces in no split part) last, + - and arrows beside it; the ramp button opens the bands on a real color ramp, Keep takes it over), *3 Style* (Shadow Amount / Highlight Size / Gloss Size for every part at once, or drag the edge on the model: bands show in plain colors, Tab next edge, Shift fine, click keeps, Esc undoes). All three edit the same part data; nothing extra is saved on the object.
- Click a block for its color (with the eyedropper); drag a handle between two blocks left or right to move that border; + and - add or remove a shade (1 to 3).
- Files made with an older version get the new shader by themselves when opened; colors already set in the bar stay.
- Parts are one number per face (`PPD_PART`): a face is in one part only, the last one it was put in.
- The copy button gives a part's colors to all the other parts; the refresh button (end of the view switch) rebuilds the shader.

**Concept Palette** (Image Editor, N, tab PPD, in View, UV and Paint mode): **Pick Colors** takes the picture that editor shows; choose how many colors. The main colors come out in a row, similar hues side by side, dark to light. Drag a swatch onto a ramp block to use it. Transparent pixels do not count.

### 1.3 Bake & Send
**Source Mesh** (the Original), the Cage, and separate buttons: **Bake ALB + NOR** bakes (Cycles, Selected to Active, on `uv_normal` or else the active UV map); **Send** sends the PSD of what is there now; **Receive** unpacks a PSD LiveLink missed. Send and Receive show only with LiveLink on; Send works without a Source Mesh.
**Receive** (beside it) unpacks the object's newest PSD in `PPD_Procreate` right away, for when LiveLink did not pick it up (stopped, or it failed); the button is greyed out until such a PSD is there (and has not been written to for 2 seconds). LiveLink also starts again by itself after the add-on is reloaded, if it was running.
1. **Send** (the active object): the latest textures as one PSD (**Send Size** 8K or 4K) in `PPD_Procreate/To iPad`, also on the LiveLink page. From the top: `UV layout k<key>` 25 %, then the groups SHD (50 % gray, shown Overlay), TEX, ALB (transparent outside the UV islands), BASE (the parts' Mid, a guide), NOR (hidden). The line under the buttons shows the last PSD's canvas and MB.

**PSD Layers** (folded under Send Size, kept per PC like it): each layer in or out, and its **Detail** (Full, ½, ¼: built smaller, then scaled up). UV layout and BASE default to ¼. Procreate holds every layer at the full canvas, so only Send Size and leaving layers out save memory on the iPad (the header shows about how much); Detail makes sending faster and the file smaller. A layer left out is not in the PSD, so nothing comes back for it; the UV layout stays as an empty layer, it carries the key. PSD layers are PackBits-compressed (a typical 8K PSD: about 30 MB, it was 240 MB).
2. Procreate: Import > Files > `PPD_Procreate/To iPad`. Paint inside the groups; add as many layers as you like.
3. Share > PSD > Save to Files > `PPD_Procreate` (or *Send to Blender* on the page). ALB, TEX, SHD and NOR come back merged; BASE is ignored. The imported PSD is moved to `PPD_Procreate/Received` (the newest of each name), not deleted.

The canvas name carries the object's key, so renaming the object or the .blend does not lose the link. A renamed canvas is still found by the key in its UV layout layer. Versions are the artist's: Bake, then Send again for a fresh canvas (after a rebake or a new UV), the old one stays on the iPad.

### 1.4 Textures
The object's four textures: show one in the UV editor, load, open the folder, reload.

### 1.5 Shader Settings

How ALB and TEX were blended in Procreate (the group's mode and opacity, or those of its only layer), kept and applied in the shader. Inside a group, layers, masks, clipping masks, opacity and blend modes are merged when the PSD arrives, with every layer and group turned on: one hidden on the iPad still counts.

Then, for all set-up objects or the selected ones (the active one counts): **Light Color**, **Light Power** (each light counts by its own Power, so a stronger light adds up like copies of it; off, every light counts the same), **Outline** (viewport and render), **Exposure** and **True Colors** (Standard view instead of AgX, so the ramp colors show as picked), which layers show (BASE, ALB, TEX, NOR, SHD) and **Solo** for one layer flat. The details (PC checks, activity log) show only with the Infos debug switch.
**Clean Up Files** moves to the Recycle Bin what nothing uses any more: textures of objects that are gone, `_previous` copies, sent PSDs (off by default) and LiveLink's temp files. Only files named after this .blend are touched.

## 2. Line Art
Hand-drawn outlines (Grease Pencil): Blender's Line Art finds the lines, the node group `GP Sketch Lines v2` (in `assets/ppd_lineart.blend`, copied into each .blend) breaks, overlaps, wobbles and tapers them. In the customer's edition too.
1. **Setup**: the scene's camera, and the **Source** collection - the whole asset, so its parts hide each other's lines. **Create Line Art** makes `SL_<collection>`, in `Scene Setup` when the scene has that collection. **Add to Active** shows for a Grease Pencil object that has Line Art already.
2. **Strokes, Line Look, Line Wobble, Animation, Advanced**: the node group's inputs, in its own sub-panels. They follow the active line object, or the scene's first one.
3. **Boil Every**: the lines are redrawn every so many frames (0: never). The seed follows it. Lines made before that show **Update Line Nodes**.
4. **Bake** last: playback is fast, the settings are frozen until the bake is deleted.

## Install
`python install.py` copies the add-on into Blender 5.3 and reloads it; `python zip_addon.py` makes a zip.

## Tests
`blender -b --factory-startup -P tests/test_headless.py`, `tests/test_parts.py`, `tests/test_shader_render.py` (renders with EEVEE), `tests/test_unpacking.py`, `tests/test_palette.py` and `tests/test_lineart.py` (`-- external`: the customer's edition)

License: GPL-3.0-or-later. 0. iPad LiveLink is based on Procreate Live Link 1.0.0 (GPL-3.0-or-later).
