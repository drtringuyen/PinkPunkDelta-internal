"""Pieces (mesh, modifiers, shading, weights) handed between .blend files of a project - a
master that holds the rig and working files where pieces are modelled and baked - and the
master's rig linked into the working files as a library override.

layout    no bpy*  the project folder: root, roles (master / working file), hand-off paths
blendio   bpy      write / append / link datablocks, purge what a load left unused
rig       bpy      which rig deforms a piece, bind, link the master's rig as an override
pieces    bpy      travel copies, taking over a received mesh, weights, fingerprints
sources   bpy      a source (high-poly) moved into its own .blend and linked back
adapter   -        PieceAdapter: what handoff needs to know about the add-on's pieces
flow      bpy      Handoff: send_new / send_back / receive / send_out / receive_from_master
worker    script   a background Blender that makes a new working file

(* layout reads bpy.data.filepath for 'this file', nothing else.)"""
