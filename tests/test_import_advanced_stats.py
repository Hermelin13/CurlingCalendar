"""Offline regression tests: a successful import is not necessarily a change."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import import_advanced_stats as stats

A = 'https://vysledky.curling.cz/match/default/played?seasonId=6&leagueId=351'
B = 'https://vysledky.curling.cz/match/default/played?seasonId=6&leagueId=352'
OLD_A = '2026-12-01T10:00:00+00:00'
OLD_B = '2026-12-02T10:00:00+00:00'
NEW_TIME = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)


def match(url, number=1, score=None):
    return {
        'id': f'{url}|2026-12-{number:02}|08:30|1|cb butchers|opponent',
        'team': 'CB Butchers', 'date': f'2026-12-{number:02}',
        'time': '08:30', 'opponent': 'Opponent',
        'score': [2, 1] if score is None else score,
        'ends': [{'end': 1, 'for': 2, 'against': 0, 'hammer': True}],
        'lsd': [{'direction': 'cw', 'cm': 10.1, 'player': 'Player'}],
        'players': ['Player'],
    }


class TestAdvancedStatsWrite(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'config').mkdir()
        (self.root / 'data').mkdir()
        self.out = self.root / 'data' / 'advanced_stats.json'
        self.config = self.root / 'config' / 'advanced-stats-sources.json'
        (self.root / 'config' / 'sources.json').write_text(
            json.dumps({'officialResults': {'url': A, 'team': 'CB Butchers'}}),
            encoding='utf-8',
        )
        self.config.write_text(json.dumps({'divisionSources': [
            {'url': A, 'league': '5. liga'}, {'url': B, 'league': '2. liga'},
        ]}), encoding='utf-8')
        for name, value in (('ROOT', self.root), ('OUT', self.out)):
            patcher = patch.object(stats, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.archive = {'schemaVersion': 1, 'team': 'CB Butchers', 'sources': {
            A: {'updatedAt': OLD_A, 'matches': [match(A, 1), match(A, 2)], 'league': '5. liga'},
            B: {'updatedAt': OLD_B, 'matches': [match(B)], 'league': '2. liga'},
        }}
        self.write_archive()

    def write_archive(self):
        # Compact serialization makes it easy to detect even redundant rewrites.
        self.out.write_text(json.dumps(self.archive, ensure_ascii=False), encoding='utf-8')

    def run_import(self, results):
        def parse(_html, _team, url):
            value = results[url]
            if isinstance(value, Exception):
                raise value
            return deepcopy(value)
        with patch.object(stats.requests, 'get'), patch.object(stats, 'parse', side_effect=parse), \
             patch.object(stats, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = NEW_TIME
            stats.main()
            return clock.now.call_count

    def unchanged_results(self):
        return {url: source['matches'] for url, source in self.archive['sources'].items()}

    def assert_file_unchanged(self, before, stamp):
        self.assertEqual(self.out.read_bytes(), before)
        self.assertEqual(self.out.stat().st_mtime_ns, stamp)
        self.assertFalse(self.out.with_suffix('.tmp').exists())

    def test_identical_import_does_not_write_file_or_timestamps(self):
        before, stamp = self.out.read_bytes(), self.out.stat().st_mtime_ns
        rows = self.unchanged_results()
        rows[A] = list(reversed(rows[A]))  # Order of the same games is not a change.
        self.assertEqual(self.run_import(rows), 0)
        self.assert_file_unchanged(before, stamp)

    def test_only_changed_league_gets_new_timestamp_and_repeat_is_noop(self):
        rows = deepcopy(self.unchanged_results())
        rows[A][0]['lsd'][0]['cm'] = 12.5
        self.assertEqual(self.run_import(rows), 1)
        new = json.loads(self.out.read_bytes())
        self.assertEqual(new['sources'][A]['updatedAt'], NEW_TIME.isoformat())
        self.assertEqual(new['sources'][A]['matches'][0]['lsd'][0]['cm'], 12.5)
        self.assertEqual(new['sources'][B], self.archive['sources'][B])
        before, stamp = self.out.read_bytes(), self.out.stat().st_mtime_ns
        self.assertEqual(self.run_import(rows), 0)
        self.assert_file_unchanged(before, stamp)

    def test_partial_source_preserves_archived_information_and_timestamp(self):
        rows = deepcopy(self.unchanged_results())
        rows[A] = rows[A][:1]  # The second historical game is temporarily absent.
        rows[A][0]['ends'] = []
        rows[A][0]['players'] = []
        rows[A][0]['lsd'][0]['player'] = None
        rows[B] = ValueError('source offline')
        before, stamp = self.out.read_bytes(), self.out.stat().st_mtime_ns
        self.assertEqual(self.run_import(rows), 0)
        self.assert_file_unchanged(before, stamp)

    def test_new_and_corrected_games_are_saved_even_if_other_source_fails(self):
        rows = deepcopy(self.unchanged_results())
        rows[A][0]['score'] = [4, 1]
        rows[A].append(match(A, 3))
        rows[B] = ValueError('source offline')
        self.assertEqual(self.run_import(rows), 1)
        new = json.loads(self.out.read_bytes())['sources']
        self.assertEqual(new[A]['updatedAt'], NEW_TIME.isoformat())
        self.assertEqual(len(new[A]['matches']), 3)
        self.assertEqual(new[A]['matches'][0]['score'], [4, 1])
        self.assertEqual(new[B], self.archive['sources'][B])

    def test_legacy_record_migration_is_not_overlooked(self):
        rows = deepcopy(self.unchanged_results())
        legacy = self.archive['sources'][A]['matches'][0]
        del legacy['team']
        legacy['id'] = legacy['id'].replace('|cb butchers|', '|')
        self.write_archive()
        self.assertEqual(self.run_import(rows), 1)
        new = json.loads(self.out.read_bytes())['sources'][A]
        self.assertEqual(new['matches'], rows[A])
        self.assertEqual(new['updatedAt'], NEW_TIME.isoformat())

    def test_missing_archive_is_written(self):
        self.out.unlink()
        self.assertEqual(self.run_import(self.unchanged_results()), 2)
        new = json.loads(self.out.read_bytes())['sources']
        self.assertTrue(all(source['updatedAt'] == NEW_TIME.isoformat() for source in new.values()))

    def test_new_phase_from_calendar_is_imported_without_replacing_old_sources(self):
        spring = 'https://vysledky.curling.cz/match/default/played?seasonId=6&leagueId=372'
        (self.root / 'data/events.json').write_text(json.dumps([
            {'id': 'csc-demo', 'source': {'type': 'pdf'}, 'officialResultsUrl': spring, 'officialLeague': '4. liga - jaro'},
        ]), encoding='utf-8')
        rows = self.unchanged_results()
        rows[spring] = [match(spring)]
        self.assertEqual(self.run_import(rows), 1)
        saved = json.loads(self.out.read_bytes())['sources']
        self.assertEqual(saved[A], self.archive['sources'][A])
        self.assertEqual(saved[B], self.archive['sources'][B])
        self.assertEqual(saved[spring]['league'], '4. liga - jaro')
        self.assertEqual(saved[spring]['updatedAt'], NEW_TIME.isoformat())

    def test_league_metadata_change_is_saved(self):
        self.archive['sources'][A]['league'] = 'Starý název'
        self.write_archive()
        self.assertEqual(self.run_import(self.unchanged_results()), 1)
        new = json.loads(self.out.read_bytes())['sources']
        self.assertEqual(new[A]['league'], '5. liga')
        self.assertEqual(new[A]['updatedAt'], NEW_TIME.isoformat())
        self.assertEqual(new[B], self.archive['sources'][B])


if __name__ == '__main__':
    unittest.main()
