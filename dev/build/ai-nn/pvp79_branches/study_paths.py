"""The second sampling rule requires both active alternatives to be legal at once."""
import os
from build_native import BUILD, OUT as BASE

CONTESTED = os.environ.get('PVZ_BRANCH_EXPERIMENT') == 'contested'
OUT = BASE / 'four-way' if CONTESTED else BASE
BINARY = BUILD / 'Release' / 'event_match.exe'
OUT.mkdir(exist_ok=True)
