"""A Dutch address index installed beside a US one (#31): one geo folder holding addresses/CA.sqlite and
addresses/NL-FL.sqlite. A US query must find the US house, a Dutch query the Dutch house, and neither lookup may return
the other's rows. The Dutch rows are the Flevoland fixture (app/tests/fixtures/nl_fl_queries.json); the US rows are
invented for this test."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine import address_nl as nl
from engine import address_search as us

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / 'app' / 'tests' / 'fixtures' / 'nl_fl_queries.json').read_text(encoding='utf-8'))
US_ROWS = [   # num, street, city, state, zip, lat, lon: made up
    ('123', 'Main Street', 'Fresno', 'CA', '93721', 36.73, -119.78),
    ('7', 'Burgemeester Oefenlaan', 'Exampleton', 'CA', '93999', 36.80, -119.70),   # the Dutch fixture street, as a US one
]


def make_us_index(geo):
    db = sqlite3.connect(geo / 'addresses' / 'CA.sqlite')
    db.executescript('CREATE TABLE addr(num TEXT, street TEXT, norm TEXT, city TEXT, state TEXT, zip TEXT, lat REAL, lon REAL);'
                     'CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);'
                     'CREATE INDEX addr_norm ON addr(norm, num);')
    db.executemany('INSERT INTO addr VALUES (?,?,?,?,?,?,?,?)',
                   [(n, s, us.normalize(s), c, st, z, la, lo) for n, s, c, st, z, la, lo in US_ROWS])
    db.executemany('INSERT INTO meta VALUES (?,?)', [('state', 'CA'), ('count', str(len(US_ROWS)))])
    db.commit()
    db.close()


def make_nl_index(geo):
    db = sqlite3.connect(geo / 'addresses' / FIXTURE['index_filename'])
    db.execute(f"CREATE TABLE {FIXTURE['index_contract']['table']}")
    db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)')
    for index in FIXTURE['index_contract']['indexes']:
        db.execute(f'CREATE INDEX {index}')
    db.executemany('INSERT INTO meta VALUES (?,?)', FIXTURE['index_contract']['meta'].items())
    db.executemany('INSERT INTO addr VALUES (?,?,?,?,?,?,?,?,?)',
                   [(r['num'], r['street'], r['norm'], r['city'], r['state'], r['zip'], r['lat'], r['lon'], r['district'])
                    for r in FIXTURE['address_rows']])
    db.commit()
    db.close()


class SideBySide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.geo = Path(self.tmp.name)
        (self.geo / 'addresses').mkdir()
        make_us_index(self.geo)
        make_nl_index(self.geo)

    def tearDown(self):
        self.tmp.cleanup()

    def test_us_lookup_leaves_the_dutch_index_alone(self):
        """The Dutch street is in both indexes; read the US way only the US row may come back."""
        found = us.find_addresses('7 Burgemeester Oefenlaan', self.geo)
        self.assertEqual([(r['name'], r['detail']) for r in found], [('7 Burgemeester Oefenlaan', 'Exampleton, CA, 93999')])
        self.assertEqual(us.find_addresses('7 Burgemeester Oefenlaan Lelystad', self.geo), [])

    def test_us_lookup_still_finds_us_houses(self):
        self.assertEqual(us.find_addresses('123 Main Street Fresno', self.geo)[0]['detail'], 'Fresno, CA, 93721')

    def test_dutch_fixture_queries_unchanged_beside_a_us_index(self):
        for case in FIXTURE['queries']:
            with self.subTest(query=case['query']):
                found = nl.find(case['query'], self.geo)
                self.assertEqual(len(found), len(case['expected_fixture_ids']))
                self.assertTrue(all(r['source'] == nl.SOURCE for r in found))

    def test_app_route_gives_each_lookup_its_own_addresses(self):
        import server
        with mock.patch.object(server, 'MAP_DIR', str(self.geo)), \
                mock.patch.object(server, 'PLACEDB', self.geo / 'none.sqlite'):
            us_house = server.places('123 Main Street Fresno')
            self.assertEqual([(r['name'], r['source']) for r in us_house], [('123 Main Street', 'Overture Maps')])
            dutch_house = server.places('Burgemeester Oefenlaan 7, Lelystad')
            self.assertEqual([(r['name'], r['source']) for r in dutch_house], [('Burgemeester Oefenlaan 7', nl.SOURCE)])
            postcode = server.places('8245 XZ 7')
            self.assertEqual([r['source'] for r in postcode], [nl.SOURCE])
            # Dutch words in the US order: not a Dutch reading, and the US lookup does not read the Dutch index.
            self.assertEqual(server.places('7 Burgemeester Oefenlaan Lelystad'), [])

    def test_without_a_dutch_index_the_app_route_is_as_before(self):
        import server
        (self.geo / 'addresses' / FIXTURE['index_filename']).unlink()
        with mock.patch.object(server, 'MAP_DIR', str(self.geo)), \
                mock.patch.object(server.address_search, 'find_addresses', return_value=[]) as lookup:
            self.assertEqual(server.places('123 Main Street Fresno'), [])
            lookup.assert_called_once()


if __name__ == '__main__':
    unittest.main()
