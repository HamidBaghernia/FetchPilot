"""Conservative disk identity checks; never delete or overwrite a match."""
from pathlib import Path
import re

# VideoQueue's own final naming convention (including legacy numbered copies).
VIDEO_NAME = re.compile(r'\[([A-Za-z0-9_-]{11}|imdb-(?:vi|tt)\d+)\](?: \(\d+\))?\.(?:mp4|mkv|webm|mov|avi|flv|m4v|3gp|mpg|mpeg|ts|ogv|wmv)$', re.I)

class DiskIndex:
    def __init__(self, folder):
        self.names = {}; self.videos = {}
        try:
            for p in Path(folder).iterdir():
                if not p.is_file(): continue
                self.names[p.name.casefold()] = p
                match = VIDEO_NAME.search(p.name)
                if match: self.videos[match.group(1)] = p
        except FileNotFoundError:
            pass

    def file(self, name):
        return self.names.get(name.casefold())

    def video(self, identity):
        return self.videos.get(identity)


def history_init(db):
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS download_history (
            identity TEXT NOT NULL, target TEXT NOT NULL,
            PRIMARY KEY(identity,target))''')
