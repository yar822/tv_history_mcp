"""Live metadata-only check; does not update production history or print tokens."""
import json
import sys
from tv_history.provider_metadata import collect_metadata
from tv_history.tv_auth import read_token

token = read_token()
for asset in (sys.argv[1:] or ('RUS:SI1!', 'COMEX:GC1!')):
    print(json.dumps({'asset':asset, 'provider_metadata':collect_metadata(asset,token)}))
