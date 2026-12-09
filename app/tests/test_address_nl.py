"""Dutch addresses (engine/address_nl.py, indexes whose meta norm is nl-1): the Flevoland pilot asked for in #31.

The Dutch rows are the nine invented Flevoland addresses of app/tests/fixtures/nl_fl_queries.json (their streets and
postcodes are not in the BAG); the US rows are invented here; the German rows are the DE-BE fixture. The checks are the
ones in #31: a Dutch query gives one BAG result, every US and German answer is the same before and after the Dutch index
is installed, and taking the index away again leaves the map's files as they were.

  python3 -B -m unittest app.tests.test_address_nl
"""
import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import address_nl
from engine.address_search import find_addresses, normalize

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
NL = json.loads((FIXTURES / 'nl_fl_queries.json').read_text(encoding='utf-8'))
DE = json.loads((FIXTURES / 'de_be_queries.json').read_text(encoding='utf-8'))
NL_ROWS = {row['id']: row for row in NL['address_rows']}
NL_SOURCE = NL['index_contract']['meta']['source']
US_SOURCE = 'Overture Maps addresses 2026-10-21.0 (open licences, mostly CDLA-Permissive-2.0)'
US_ROWS = [   # num, street, city, state, zip, lat, lon: invented; the second is the Dutch fixture street as a US one
    ('123', 'Main Street', 'Fresno', 'CA', '93721', 36.73, -119.78),
    ('7', 'Burgemeester Oefenlaan', 'Exampleton', 'CA', '93999', 36.80, -119.70),
]
US_QUERIES = ('123 Main Street Fresno', '123 Main St, Fresno, CA 93721', '7 Burgemeester Oefenlaan',
              '7 Burgemeester Oefenlaan Exampleton CA', '7 Burgemeester Oefenlaan Lelystad', '124 Main Street', '8245 XZ 7')


def write_nl(path, rows=NL['address_rows'], norm=NL['norm']):
    """The NL-FL index contract from the fixture: the DE-BE table and meta region, norm nl-1 and a source line."""
    db = sqlite3.connect(path)
    try:
        db.execute(f"CREATE TABLE {NL['index_contract']['table']}")
        for index in NL['index_contract']['indexes']:
            db.execute(f'CREATE INDEX {index}')
        db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)')
        db.executemany('INSERT INTO meta VALUES (?,?)', {**NL['index_contract']['meta'], 'norm': norm}.items())
        db.executemany('INSERT INTO addr VALUES (?,?,?,?,?,?,?,?,?)',
                       [(r['num'], r['street'], r['norm'], r['city'], r['state'], r['zip'], r['lat'], r['lon'], r['district'])
                        for r in rows])
        db.commit()
    finally:
        db.close()      # Windows will not remove an open file


def write_de(path):
    """DE-BE as app/tests/test_address_search.py writes it: meta norm de-1 and the fixture's own source line."""
    rows = DE['address_rows']
    db = sqlite3.connect(path)
    try:
        db.execute('CREATE TABLE addr(num TEXT,street TEXT,norm TEXT,city TEXT,state TEXT,zip TEXT,lat REAL,lon REAL,district TEXT)')
        db.execute('CREATE INDEX addr_norm ON addr(norm,num)')
        db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT)')
        db.executemany('INSERT INTO addr VALUES(?,?,?,?,?,?,?,?,?)',
                       [(r['num'], r['street'], r['norm'], r['city'], r['state'], r['zip'], r['lat'], r['lon'], r['district'])
                        for r in rows])
        db.executemany('INSERT INTO meta VALUES(?,?)', [('region', DE['region']), ('norm', DE['norm']), ('source', rows[0]['source'])])
        db.commit()
    finally:
        db.close()


def write_us(path, rows=US_ROWS):
    """A published US state index: the US table, a source line and no norm key."""
    db = sqlite3.connect(path)
    try:
        db.execute('CREATE TABLE addr(num TEXT,street TEXT,norm TEXT,city TEXT,state TEXT,zip TEXT,lat REAL,lon REAL)')
        db.execute('CREATE INDEX addr_num_norm ON addr(num,norm)')
        db.executemany('INSERT INTO addr VALUES(?,?,?,?,?,?,?,?)',
                       [(n, s, normalize(s), c, st, z, la, lo) for n, s, c, st, z, la, lo in rows])
        db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT)')
        db.execute("INSERT INTO meta VALUES('source',?)", (US_SOURCE,))
        db.commit()
    finally:
        db.close()


def shown(row):
    """How a fixture row is shown, by the fixture's display rule: ('Proefstraat 12A', '1309 ZX Almere')."""
    place = ' '.join(x for x in (address_nl.show_postcode(row['zip']), row['city']) if x)
    return f"{row['street']} {row['num']}", place + (f" ({row['district']})" if row['district'] != row['city'] else '')


class FlevolandFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.geo = Path(self.temp.name)
        (self.geo / 'addresses').mkdir()
        write_nl(self.geo / 'addresses' / NL['index_filename'])
        self.ids = {shown(row): key for key, row in NL_ROWS.items()}

    def tearDown(self):
        self.temp.cleanup()

    def found(self, query):
        return [self.ids.get((hit['name'], hit['detail']), f"not a fixture row: {hit['name']} | {hit['detail']}")
                for hit in find_addresses(query, self.geo)]

    def test_the_fixture_names_this_scheme_and_one_spelling_of_the_id(self):
        self.assertEqual((NL['norm'], NL['index_contract']['meta']['norm']), (address_nl.NORM, address_nl.NORM))
        self.assertEqual((NL['region'], NL['index_filename']), ('NL-FL', 'NL-FL.sqlite'))   # a bare FL is Florida
        self.assertTrue(all(row['state'] == 'NL-FL' for row in NL['address_rows']))

    def test_normalization_examples(self):
        for example in NL['normalization_examples']:
            with self.subTest(text=example['input']):
                self.assertEqual(address_nl.normalize(example['input']), example['expected'])
        for row in NL['address_rows']:
            self.assertEqual(address_nl.normalize(row['street']), row['norm'])

    def test_each_query_finds_its_houses_in_order(self):
        """Street first and postcode first, with or without letter and addition; four that must find nothing."""
        for case in NL['queries']:
            with self.subTest(form=case['form'], query=case['query']):
                self.assertEqual(self.found(case['query']), case['expected_fixture_ids'])

    def test_a_separated_house_letter_after_the_postcode_finds_only_that_house(self):
        """'1309 ZX 12 a' is 12A, as '1309ZX12A' is: not every number 12, and a place after it still narrows (#654)."""
        joined = self.found('1309ZX12A')
        self.assertEqual(joined, ['proef-12a'])
        for query in ('1309 ZX 12 a', '1309 ZX 12 a Almere', '1309zx 12 A almere', '1309 ZX 12A Almere'):
            with self.subTest(query=query):
                self.assertEqual(self.found(query), joined)
        self.assertEqual(self.found('1309 ZX 12 b'), [])                 # no 12B: nothing, not 12 or 12A
        self.assertEqual(self.found('1309 ZX 12 a Lelystad'), [])        # 12A is in Almere
        self.assertEqual(self.found('8307 XZ 3 ts'), [])                 # 'ts' is not a letter: read as a place, as before

    def test_a_separated_i_is_still_the_addition_where_the_street_has_no_letter_i(self):
        """'12 i' reads as 12I first and, with no 12I in the index, as the addition of 12-I, as '12-I' does (#654). The
        place stays in the query, so the answer is 12-I in Almere only."""
        written = self.found('Proefstraat 12-I')
        self.assertEqual(written, ['proef-12-i'])
        for query in ('1309 ZX 12 i Almere', '1309zx 12 I almere', 'Proefstraat 12 i Almere', '1309 ZX 12-I Almere'):
            with self.subTest(query=query):
                self.assertEqual(self.found(query), written)
        for query in ('1309 ZX 12 i Lelystad', 'Proefstraat 12 i Lelystad'):
            with self.subTest(query=query):
                self.assertEqual(self.found(query), [])
        self.assertEqual(self.found('1309 ZX 12 a Almere'), ['proef-12a'])   # a letter that is no addition: only 12A

    def test_the_spelling_as_typed_wins_where_a_street_has_both_12I_and_12_I(self):
        """Proefweg has 12I and 12-I, as 195 streets do in the BAG (48A and 48-A on one street and postcode): '12-I'
        names 12-I only, '12I' and '12 i' 12I only. Where a street has just one of them (Proefstraat: 12-I, no 12I),
        either spelling still finds it."""
        for query, expected in (('Proefweg 12-I Almere', ['proefweg-12-i']), ('1309 ZW 12-I', ['proefweg-12-i']),
                                ('1309 ZW 12-i Almere', ['proefweg-12-i']), ('Proefweg 12I Almere', ['proefweg-12i']),
                                ('1309ZW12I', ['proefweg-12i']), ('Proefweg 12 i Almere', ['proefweg-12i']),
                                ('1309 ZW 12 i Almere', ['proefweg-12i']), ('Proefweg 12 Almere', ['proefweg-12i', 'proefweg-12-i']),
                                ('Proefstraat 12-I Almere', ['proef-12-i']), ('1309 ZX 12 i Almere', ['proef-12-i']),
                                ('Proefweg 12-I Lelystad', [])):
            with self.subTest(query=query):
                self.assertEqual(self.found(query), expected)

    def test_each_hit_is_a_street_address_credited_to_the_index(self):
        for hit in find_addresses('Proefstraat 12', self.geo):
            self.assertEqual((hit['kind'], hit['source'], hit['onMap']), ('Street address', NL_SOURCE, True))

    def test_the_index_is_chosen_by_its_norm_not_its_name(self):
        path = self.geo / 'addresses' / NL['index_filename']
        path.rename(self.geo / 'addresses' / 'renamed.sqlite')
        self.assertEqual(self.found('8245 XZ 7'), ['oefen-7'])
        (self.geo / 'addresses' / 'renamed.sqlite').unlink()
        write_nl(path, norm='nl-0')     # a later scheme this reader does not know: left alone
        self.assertEqual(find_addresses('8245 XZ 7', self.geo), [])


class BesideUsAndGermanIndexes(unittest.TestCase):
    """CA.sqlite, DE-BE.sqlite and NL-FL.sqlite in one addresses folder."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.geo = Path(self.temp.name)
        (self.geo / 'addresses').mkdir()
        write_us(self.geo / 'addresses' / 'CA.sqlite')
        write_de(self.geo / 'addresses' / DE['index_filename'])

    def tearDown(self):
        self.temp.cleanup()

    def install_nl(self):
        write_nl(self.geo / 'addresses' / NL['index_filename'])

    def test_a_dutch_query_gives_one_bag_result(self):
        """The street is in the US index as well; read the Dutch way only the BAG house answers."""
        self.install_nl()
        for query in ('Burgemeester Oefenlaan 7, Lelystad', 'Burg. Oefenlaan 7', '8245 XZ 7', '8245XZ7'):
            with self.subTest(query=query):
                hit, = find_addresses(query, self.geo)
                self.assertEqual((hit['name'], hit['detail'], hit['source']),
                                 ('Burgemeester Oefenlaan 7', '8245 XZ Lelystad', NL_SOURCE))

    def test_us_answers_are_the_same_before_and_after_installing_the_dutch_index(self):
        before = [find_addresses(query, self.geo) for query in US_QUERIES]
        self.assertEqual([hit['source'] for hit in before[0]], ['Overture Maps'])
        self.assertEqual(before[2][0]['detail'], 'Exampleton, CA, 93999')
        self.install_nl()
        self.assertEqual([find_addresses(query, self.geo) for query in US_QUERIES[:-1]], before[:-1])
        # '8245 XZ 7' has the US shape: no US house, so the Dutch index answers it instead of nothing
        self.assertEqual([hit['source'] for hit in find_addresses('8245 XZ 7', self.geo)], [NL_SOURCE])

    def test_german_answers_are_the_same_before_and_after_installing_the_dutch_index(self):
        """The de-1 path keeps every answer of its fixture, street first and number first."""
        queries = [case['query'] for case in DE['address_queries'] + DE['no_house_queries']]
        queries += ['77 Unter den Linden', '12a Müllerstraße', '77 Linden']
        before = [find_addresses(query, self.geo) for query in queries]
        self.assertTrue(any(before))
        self.install_nl()
        self.assertEqual([find_addresses(query, self.geo) for query in queries], before)

    def test_each_lookup_answers_only_with_its_own_rows(self):
        self.install_nl()
        german = {DE['address_rows'][0]['source']}
        for case in NL['queries']:
            with self.subTest(query=case['query']):
                self.assertTrue(all(hit['source'] == NL_SOURCE for hit in find_addresses(case['query'], self.geo)))
        for case in DE['address_queries']:
            with self.subTest(query=case['query']):
                self.assertTrue({hit['source'] for hit in find_addresses(case['query'], self.geo)} <= german)

    def test_app_route(self):
        """server.places: the US house, the Dutch house (also as '1309ZX12A'), a Dutch street with no such house and a
        place with the address shape still go to the place finder."""
        import server
        root = self.geo / 'root'
        geo = root / 'derived' / 'geo'
        shutil.copytree(self.geo / 'addresses', geo / 'addresses')
        write_nl(geo / 'addresses' / NL['index_filename'])
        places = sqlite3.connect(geo / 'places.sqlite')
        try:
            places.executescript(
                "CREATE TABLE place(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, detail TEXT, lat REAL, lon REAL, rank INTEGER, source TEXT);"
                "CREATE VIRTUAL TABLE place_fts USING fts5(name, detail, content='place', content_rowid='id', tokenize='unicode61');"
                "INSERT INTO place(name,kind,detail,lat,lon,rank,source) VALUES ('Route 66','Locale','Arizona',35.2,-113.9,3,'gnis');"
                "INSERT INTO place(name,kind,detail,lat,lon,rank,source) VALUES ('Almere','Town','Flevoland',52.37,5.21,1,'test');"
                "INSERT INTO place_fts(place_fts) VALUES('rebuild');")
            places.commit()
        finally:
            places.close()
        with patch.object(server, 'HERE', root), patch.object(server, 'PLACEDB', geo / 'places.sqlite'), \
                patch.object(server, 'WATERDB', root / 'no-water.sqlite'), patch.object(server, 'home_area', return_value=None):
            self.assertEqual([(hit['name'], hit['source']) for hit in server.places('123 Main Street Fresno')],
                             [('123 Main Street', 'Overture Maps')])
            for query in ('Burgemeester Oefenlaan 7, Lelystad', '8245 XZ 7', '1309ZX12A', '1309 ZX 12 a', '1309 ZX 12 a Almere',
                          '1309 ZX 12 i Almere'):
                with self.subTest(query=query):
                    hit, = server.places(query)
                    self.assertEqual((hit['kind'], hit['source']), ('Street address', NL_SOURCE))
            self.assertEqual(server.places('1309ZX12A')[0]['name'], 'Proefstraat 12A')
            self.assertEqual([hit['name'] for hit in server.places('Route 66')], ['Route 66'])
            self.assertEqual([hit['name'] for hit in server.places('Almere')], ['Almere'])
            self.assertEqual(server.places('124 Main Street'), [])      # an unknown US house: an empty address answer, as before
            hit, = server.places('Unter den Linden 77')
            self.assertEqual(hit['source'], DE['address_rows'][0]['source'])


class RemovingTheDutchIndex(unittest.TestCase):
    """The address index is a sidecar beside the map: installing it, searching and taking it away again leave every map
    file as it was, and the answers as they were before it came."""

    MAP_FILES = ('map-set.json', 'derived/geo/map.sqlite', 'derived/geo/national.sqlite', 'derived/geo/places.sqlite')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.geo = self.root / 'derived' / 'geo'
        (self.geo / 'addresses').mkdir(parents=True)
        (self.root / 'map-set.json').write_text(json.dumps({'name': 'NL-FL', 'files': {}}), encoding='utf-8')
        for name in ('map.sqlite', 'national.sqlite'):
            db = sqlite3.connect(self.geo / name)
            db.executescript('CREATE TABLE poi(cls TEXT, lon REAL, lat REAL); INSERT INTO poi VALUES (\'hospital\', 5.21, 52.37);')
            db.commit()
            db.close()
        db = sqlite3.connect(self.geo / 'places.sqlite')
        db.executescript(
            "CREATE TABLE place(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, detail TEXT, lat REAL, lon REAL, rank INTEGER, source TEXT);"
            "CREATE VIRTUAL TABLE place_fts USING fts5(name, detail, content='place', content_rowid='id', tokenize='unicode61');"
            "INSERT INTO place(name,kind,detail,lat,lon,rank,source) VALUES ('Lelystad','Town','Flevoland',52.51,5.47,1,'test');"
            "INSERT INTO place_fts(place_fts) VALUES('rebuild');")
        db.commit()
        db.close()
        write_us(self.geo / 'addresses' / 'CA.sqlite')

    def tearDown(self):
        self.temp.cleanup()

    def files(self):
        return {str(path.relative_to(self.root)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(self.root.rglob('*')) if path.is_file()}

    def test_install_search_remove_leaves_the_map_as_it_was(self):
        import server
        queries = ('123 Main Street Fresno', '7 Burgemeester Oefenlaan', 'Lelystad', 'Burgemeester Oefenlaan 7, Lelystad', '8245 XZ 7')
        with patch.object(server, 'HERE', self.root), patch.object(server, 'PLACEDB', self.geo / 'places.sqlite'), \
                patch.object(server, 'WATERDB', self.root / 'no-water.sqlite'), patch.object(server, 'home_area', return_value=None):
            before_files, before = self.files(), [server.places(query) for query in queries]
            index = self.geo / 'addresses' / NL['index_filename']
            write_nl(index)
            during = [server.places(query) for query in queries]
            self.assertEqual(during[:3], before[:3])
            self.assertEqual([hit['source'] for hit in during[3]], [NL_SOURCE])
            self.assertEqual({k: v for k, v in self.files().items() if k != f"derived/geo/addresses/{NL['index_filename']}"},
                             before_files)     # searching wrote nothing: every lookup opens its index read-only
            index.unlink()
            self.assertEqual(self.files(), before_files)
            self.assertEqual([server.places(query) for query in queries], before)
        for name in self.MAP_FILES:
            self.assertIn(name, before_files)


if __name__ == '__main__':
    unittest.main()
