"""Generate one shared, human-readable channel catalogue from the pinned Tuner ADX."""
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
# MS4X Dev Team ADX, via raph559/MS43_TUNER. See notices/THIRD_PARTY.md.
ADX = 'Siemens_MS43_MS43X001_Logging.adx'
SHA = 'c48198e5146ca101fd66d07051337f2feac63177ce1ff6ea12ecc2b6be9cd0f4'


def catalogue(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("Unexpected logging definition")
    rows = []
    for element in ET.fromstring(data).findall("ADXVALUE"):
        name = element.attrib["id"]
        title = element.attrib["title"].strip()
        unit = re.search(r'\(([^()]*)\)\s*$', element.findtext("units", ""))
        scale = element.find("range")
        rows.append(dict(id=name, title=title, unit=unit[1] if unit else "",
                         low=float(scale.attrib["low"]), high=float(scale.attrib["high"]),
                         digits=int(element.findtext("digcount", "2"))))
    assert len(rows) == len({row['id'] for row in rows}) == 96
    return rows


if __name__ == '__main__':
    channels = catalogue(ROOT / '.build/tuner-source/definitions' / ADX)
    (ROOT / 'pi/ms43pi/channels.json').write_text(json.dumps(channels, ensure_ascii=False, indent=2) + '\n')
