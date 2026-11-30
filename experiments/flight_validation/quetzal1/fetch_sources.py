"""Download immutable published inputs and verify their content hashes."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent


def fetch():
    manifest = json.loads((ROOT/'sources.json').read_text())
    folder = ROOT/'source'
    folder.mkdir(exist_ok=True)
    for item in manifest['files']:
        path = folder/Path(item['remote_path']).name
        if not path.exists():
            temporary = path.with_suffix(path.suffix+'.part')
            urllib.request.urlretrieve(manifest['base_url']+item['remote_path'], temporary)
            if hashlib.sha256(temporary.read_bytes()).hexdigest() != item['sha256']:
                raise ValueError(f'Checksum mismatch: {temporary}')
            temporary.replace(path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError(f'Local source has changed: {path}; original not overwritten')
        print('Verified', path.name, flush=True)


if __name__ == '__main__':
    fetch()
