import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from find_new_good_music import read_history, read_library, summarize, rank_candidates

NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)

def event(track, ts, ms, reason='trackdone', **extra):
    return dict(spotify_track_uri='spotify:track:' + track, ts=ts, ms_played=ms,
                master_metadata_track_name=track, master_metadata_album_artist_name='Artist',
                reason_end=reason, **extra)

class DiscoveryTests(unittest.TestCase):
    def test_history_retains_short_skips_and_excludes_old_from_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            records = [event('a','2026-12-01T00:00:00Z',180000),
                       event('a','2026-12-02T00:00:00Z',2000,'fwdbtn'),
                       event('old','2022-12-01T00:00:00Z',180000)]
            (p/'endsong_0.json').write_text(json.dumps(records))
            (p/'Streaming_History_Audio_1.json').write_text(json.dumps(records[:1]))
            history = read_history(p)
            self.assertEqual(len(history),3)
            stats = summarize(history, NOW)
            self.assertEqual(set(stats),{'a'})
            self.assertEqual(stats['a']['plays'],2)
            self.assertEqual(stats['a']['skips'],1)
            self.assertEqual(stats['a']['completed'],1)
            self.assertEqual(stats['a']['ms_played'],182000)

    def test_skip_flag_unknown_and_back_button_are_not_automatic_skips(self):
        records = [event('a','2026-12-01T00:00:00Z',2000,'backbtn'),
                   event('a','2026-12-02T00:00:00Z',2000,'fwdbtn',skipped=False),
                   event('a','2026-12-03T00:00:00Z',2000,'unknown',skipped=True)]
        stats = summarize(records, NOW)['a']
        self.assertEqual(stats['skips'],2)
        self.assertEqual(stats['weight'],0)

    def test_library_requires_valid_tracks_and_preserves_liked_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'YourLibrary.json'
            f.write_text(json.dumps({'tracks':[{'uri':'spotify:track:liked','artist':'Artist','track':'Song'}]}))
            ids, names=read_library(f)
            self.assertEqual(ids,{'liked'})
            self.assertIn(('artist','song'),names)
            f.write_text('{}')
            with self.assertRaises(ValueError): read_library(f)

    def test_ranking_excludes_history_likes_versions_duplicates_and_penalizes_hits(self):
        def c(id, name, popularity, score=.9):
            return dict(id=id,name=name,artist='Artist',popularity=popularity,score=score)
        ranked=rank_candidates([c('heard','Heard',10),c('liked','Liked',10),
            c('remaster','Song - 2011 Remaster',10),c('hit','Hit',95),
            c('gem','Gem',20),c('dup','Gem',30),c('unknown','Unknown',None)],
            {'heard','liked'},{('artist','song')},{'artist'},35)
        self.assertEqual([x['id'] for x in ranked],['gem','unknown','hit'])
        self.assertTrue(all(x['reason'] for x in ranked))

if __name__=='__main__': unittest.main()
