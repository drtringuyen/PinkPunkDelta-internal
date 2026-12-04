"""No bpy: the way files reach another device and come back.

server  HTTP on the local network; every address carries a token (only who scanned the QR
        code gets in). Uploads are queued as jobs for the main thread.
watch   a folder another device saves into (a network share), imported once each file is still
pc      Windows: share the folder, open the firewall, a local account for the device
qr      a QR code encoder (no library needed)"""
