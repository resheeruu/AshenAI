"""Print a fresh 32-byte master key (base64). Run once, save it in .env AND in a separate backup."""
import base64
import os

print(base64.b64encode(os.urandom(32)).decode())
