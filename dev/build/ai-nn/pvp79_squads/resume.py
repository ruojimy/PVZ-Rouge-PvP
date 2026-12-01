from bounded import main
from study import OUT
if not (OUT/'collection.json').exists():main('collect')
if not (OUT/'results.json').exists():main('finish')
