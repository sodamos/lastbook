"""Read-only address lookup using the state indexes installed with offline maps."""
import math
import re
import sqlite3
from pathlib import Path

from engine.paths import ro_uri

# Keep normalization compatible with tools/build_addresses.py.
WORDS = {
    'boulevard': 'blvd', 'avenue': 'ave', 'av': 'ave', 'street': 'st',
    'drive': 'dr', 'road': 'rd', 'place': 'pl', 'court': 'ct', 'lane': 'ln',
    'terrace': 'ter', 'circle': 'cir', 'highway': 'hwy', 'parkway': 'pkwy',
    'square': 'sq', 'north': 'n', 'south': 's', 'east': 'e', 'west': 'w',
    'mount': 'mt', 'saint': 'st',
}
STATE_NAMES = (
    'Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|'
    'District of Columbia|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|'
    'Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|'
    'Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|'
    'New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|'
    'Pennsylvania|Puerto Rico|Rhode Island|South Carolina|South Dakota|'
    'Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming'
).split('|')
STATE_CODES = 'AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY'.split()
STATES = dict(zip((name.lower() for name in STATE_NAMES), STATE_CODES))
ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split()
ORDINALS = 'zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth'.split()
TO_DIGITS = {word: str(number) for number, word in enumerate(ONES)}
for number, word in enumerate(ORDINALS):
    suffix = 'th' if 10 <= number % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th')
    TO_DIGITS[word] = f'{number}{suffix}'
TO_WORDS = {value: key for key, value in TO_DIGITS.items()}
# How a street can end. Three of these are also state codes: Ct (Court, Connecticut), Mt (Mount, Montana), NE (northeast, Nebraska).
STREET_ENDINGS = set(WORDS.values()) | {'ne', 'nw', 'se', 'sw'}
DIAGONALS = {'ne': 'northeast', 'nw': 'northwest', 'se': 'southeast', 'sw': 'southwest'}
DIAGONALS.update({full: short for short, full in DIAGONALS.copy().items()})


def normalize(text):
    return ' '.join(WORDS.get(word, word) for word in re.sub(r'[^a-z0-9 ]+', ' ', text.lower()).split())


def is_address_query(query):
    """A standalone ZIP remains a place query. A number followed by words is an address."""
    return bool(re.match(r'^\s*\d[\w-]*\s+\S', query))


def street_forms(street):
    words = street.split()
    forms = [street, ' '.join(TO_DIGITS.get(word, word) for word in words),
             ' '.join(TO_WORDS.get(word, word) for word in words)]
    forms += [re.sub(r'\b(\d+)(st|nd|rd|th)\b', r'\1', form) for form in forms[:]]
    # Existing indexes keep both spellings, so try each without changing their normalization.
    for position in (0, -1):
        for form in forms[:]:
            parts = form.split()
            if parts[position] in DIAGONALS:
                parts[position] = DIAGONALS[parts[position]]
                forms.append(' '.join(parts))
    if words[0] not in ('n', 's', 'e', 'w') and words[0] not in DIAGONALS:
        forms += [f'{direction} {form}' for form in forms[:] for direction in ('n', 's', 'e', 'w')]
    return list(dict.fromkeys(forms))


def _parts(query, states=True):
    number, remainder = query.strip().split(None, 1)
    number = number.upper()
    remainder = re.sub(r'[^a-z0-9 ]+', ' ', remainder.lower()).split()
    # A ZIP+4 ("62704-1234", or "62704 1234" once the hyphen is gone) is the same place as its five-digit ZIP, which the
    # index keeps: drop the four extra digits so the ZIP and the state before it are still read.
    if len(remainder) > 1 and re.fullmatch(r'\d{4}', remainder[-1]) and re.fullmatch(r'\d{5}', remainder[-2]):
        remainder.pop()
    postcode = ''
    if remainder and re.fullmatch(r'\d{5}', remainder[-1]):
        postcode = remainder.pop()
    state = ''
    for count in (3, 2, 1):
        if not states or len(remainder) <= count:
            continue
        name = ' '.join(remainder[-count:])
        code = STATES.get(name) or (name.upper() if count == 1 and name.upper() in STATE_CODES else '')
        if code:
            state = code
            remainder = remainder[:-count]
            break
    return number, normalize(' '.join(remainder)).split(), state, postcode, remainder


def _readings(query):
    """The ways to read a query, likeliest first, as (number, words, state, postcode, plain, town).
    Words at the end that name a state can also be the street's own ending ('12 Oak Ct', '500 4th St NE') or a town
    ('Washington'), so the query is read both ways. The second reading stays narrow, so that a state that is not installed
    still finds nothing: a two-letter code is tried only as part of the street (town ''), and a state's name only as a town
    of exactly that name (town 'whole'). '100 Main St IN' does not find Inglewood, nor 'Maple Ave Kansas' Kansas City."""
    number, words, state, postcode, plain = _parts(query)
    if not state:
        return [(number, words, state, postcode, plain, 'starts')]
    typed = _parts(query, states=False)
    code = len(typed[1]) == len(words) + 1 and typed[1][-1].upper() in STATE_CODES
    by_state, as_typed = (number, words, state, postcode, plain, 'starts'), (*typed, '' if code else 'whole')
    return [as_typed, by_state] if code and typed[1][-1] in STREET_ENDINGS else [by_state, as_typed]


def find_addresses(query, geo_directory, limit=8, near=None):
    """Return exact house-number matches from installed indexes, never a guessed house."""
    if not is_address_query(query):
        return []
    for reading in _readings(query):
        found = _lookup(*reading, geo_directory, limit, near)
        if found:
            return found
    return []


def _reads_as_us(connection):
    """An index this lookup can read. A region index that records its own normalization in meta (norm = nl-1, de-1,
    pt-1) is written for another lookup and another way of writing addresses, so it is left to that lookup: read with
    the US rules it would match by chance and show its houses as US addresses. The US indexes record no norm."""
    try:
        return not any(value for (value,) in connection.execute("SELECT value FROM meta WHERE key = 'norm'"))
    except sqlite3.Error:
        return True   # no meta table: the older US and legacy indexes


def _lookup(number, words, state, postcode, plain, town, geo_directory, limit, near):
    if not words:
        return []
    geo_directory = Path(geo_directory)
    paths = sorted((geo_directory / 'addresses').glob('*.sqlite'))
    if state:
        paths = [path for path in paths if path.stem.upper() == state]
    legacy = geo_directory / 'addresses.sqlite'
    if not paths and legacy.is_file():
        paths = [legacy]
    connections = []
    try:
        for path in paths:
            try:
                connection = sqlite3.connect(ro_uri(path), uri=True)
            except sqlite3.Error:
                continue
            if _reads_as_us(connection):
                connections.append(connection)
            else:
                connection.close()
        for count in range(len(words), 0 if town else len(words) - 1, -1):
            street = ' '.join(words[:count])
            if all(word in set(WORDS.values()) for word in words[:count]):
                continue
            city = ' '.join(words[count:])
            rows = []
            for form in street_forms(street):
                conditions = ['num IN (?, ?)', 'norm >= ?', 'norm < ?']
                parameters = [number, number.lower(), form, form + '\uffff']
                if state:
                    conditions.append('state = ?')
                    parameters.append(state)
                if postcode:
                    conditions.append('zip = ?')
                    parameters.append(postcode)
                if city:
                    # normalize() keeps a word's first letter (north->n, saint->st, mount->mt) and only strips
                    # punctuation, so this cheap SQL prefilter never drops a row the Python city check would keep.
                    conditions.append('lower(substr(city,1,1)) = ?')
                    parameters.append(city[0])
                # The city is compared in Python, after normalize() on both sides: the query's "north", "saint" and
                # punctuation must meet the stored "North Hollywood", "Saint Paul" and "St. Louis" in the same form.
                sql = ('SELECT num,street,city,state,zip,lat,lon,norm FROM addr WHERE '
                       + ' AND '.join(conditions) + ' ORDER BY length(norm),norm')
                if not city:
                    sql += ' LIMIT ?'
                    parameters.append(limit * 3)
                plain_city = ' '.join(plain[count:])   # normalize() maps word for word, so the split lines up
                match = str.__eq__ if town == 'whole' else str.startswith   # 'whole': a state's name read as a town of just that name
                for connection in connections:
                    # Rows the city check drops must not use up the limit, so read on until enough pass it.
                    kept = 0
                    try:
                        for row in connection.execute(sql, parameters):
                            stored = row[2] or ''
                            if city and not (match(normalize(stored), city) or match(stored.lower(), plain_city)):
                                continue
                            rows.append(row)
                            kept += 1
                            if kept == limit * 3:
                                break
                    except sqlite3.Error:
                        continue
            if rows:
                def rank(row):
                    distance = 0
                    if near:
                        distance = (row[5] - near[0]) ** 2 + ((row[6] - near[1]) * math.cos(math.radians(near[0]))) ** 2
                    return len(row[7]), distance, row[3], row[2], row[1]
                results, seen = [], set()
                for num, name, city_name, state_code, zip_code, lat, lon, normalized in sorted(rows, key=rank):
                    key = (num, normalized, lat, lon)
                    if key in seen:
                        continue
                    seen.add(key)
                    results.append({
                        'name': f'{num} {name}', 'kind': 'Street address',
                        'detail': ', '.join(part for part in (city_name, state_code, zip_code) if part),
                        'lat': lat, 'lon': lon, 'source': 'Overture Maps', 'onMap': True,
                    })
                    if len(results) == limit:
                        break
                return results
        return []
    finally:
        for connection in connections:
            connection.close()
