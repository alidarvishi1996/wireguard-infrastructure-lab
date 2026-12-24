"""Replace only a recognizable inline lab table. Reject ambiguous input."""
import re
import sys
from pathlib import Path

name = sys.argv[1]
include = 'include "/etc/nftables.d/lab.nft"'
source = Path('/etc/nftables.conf').read_text()
header = r'table\s+ip\s+' + re.escape(name) + r'\b'
block = header + r'\s*\{[^{}]*\{[^{}]*\}[^{}]*\}'
if len(re.findall(header, source)) > 1:
    sys.exit('Multiple lab tables: inspect /etc/nftables.conf')
match = re.search(block, source)
if match:
    def normalize(text):
        text = re.sub(r'#.*', '', text)
        text = re.sub(r'packets\s+\d+\s+bytes\s+\d+', '', text)
        return re.sub(r'[;\s]', '', text)
    if normalize(match.group()) != normalize(sys.stdin.read().split('\n', 1)[1]):
        sys.exit('Unexpected inline lab table. Review before migration.')
    source = source[:match.start()] + source[match.end():]
elif re.search(header, source):
    sys.exit('Cannot safely parse inline lab table')
lines = [line for line in source.splitlines() if line.strip() != include]
if any(re.match(r'\s*include\s+', line) and
       ('lab.nft' in line or '*' in line) for line in lines):
    sys.exit('Review overlapping nftables includes before migration')
print('\n'.join(lines).rstrip() + '\n\n' + include)
