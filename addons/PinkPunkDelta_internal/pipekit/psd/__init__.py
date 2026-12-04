"""No bpy: layered 8-bit RGB PSD files.

read   a PSD -> one merged image per group (masks, clipping, blend modes), in bands of rows
write  layers (groups, masks, blend modes) -> a PackBits-compressed PSD; a fast PNG writer
edit   change a PSD without re-encoding it: what cannot be read (adjustment layers, effects,
       smart objects, text) is copied byte for byte"""
