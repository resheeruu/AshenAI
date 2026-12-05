"""Safe SQLite backup (works while the bot is running). Keeps the newest 7 copies.
The backup holds only ciphertext. Back up MASTER_KEY separately; without it saved keys are unreadable."""
import glob
import os
import sqlite3
import time

from dotenv import load_dotenv

load_dotenv()
src_path = os.getenv("DB_PATH", "data/ashen.db")
os.makedirs("backups", exist_ok=True)
dst_path = f"backups/ashen-{time.strftime('%Y%m%d-%H%M%S')}.db"

src = sqlite3.connect(src_path)
dst = sqlite3.connect(dst_path)
src.backup(dst)
dst.close()
src.close()

for old in sorted(glob.glob("backups/ashen-*.db"))[:-7]:
    os.remove(old)
print("Backup written:", dst_path)
