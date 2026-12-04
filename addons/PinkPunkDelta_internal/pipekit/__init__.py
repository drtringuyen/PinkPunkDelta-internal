"""pipekit: pipeline pieces shared between add-ons. Nothing in here knows the add-on it ships in.

Layers - an import only ever goes down this list, never up, never into the add-on:

    core/         no bpy  files (atomic json), hooks (services the add-on provides)
    psd/          no bpy  read, write and byte-exact edit of layered 8-bit PSDs
    devicelink/   no bpy  a token-guarded HTTP server, a watched folder, Windows PC setup, QR
    texsheet/     bpy     a sheet: textures <-> one layered PSD, edited on other devices/apps
    handoff/      bpy     pieces (mesh, weights, rig) sent between .blend files by key
    addon/        bpy     module registry (with requirements), name prefixes

Shipping: every add-on carries its own copy (<addon>/pipekit) and imports it relatively
(`from .pipekit import ...`), never as a top-level package - two add-ons with different
pipekit versions must not share sys.modules.

The add-on adapts pipekit to itself: it gives handoff a PieceAdapter, texsheet a Stack (the
layers of its PSD) and a Router, and provides hooks (core.hooks) for what only it knows."""

VERSION = (0, 1, 0)
