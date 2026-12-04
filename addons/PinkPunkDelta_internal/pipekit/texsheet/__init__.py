"""A texture sheet: a set of textures and one layered PSD that carries them to other devices
and apps (Procreate on an iPad, Photoshop, Affinity, Krita) and back.

spec      no bpy  Stack / Layer: what the PSD holds, top first; unpack, flat, for_device, items
images    bpy     pixels for the PSD: image files, UV layouts, faces flat in a color each
link      bpy     Hub: a device link (HTTP page + watched folder) and Router: which target a
                  file that arrives is for
pack      no bpy  bring a PSD up to date with what changed in Blender, as new layers on top

Out:  Stack.items(pixels) -> psd.write          (or the packed PSD) -> Stack.for_device
Back: Stack.unpack(PSD) -> {kind: png} + group blend modes -> the add-on's deliver()"""
