import unittest
from spotify_snapshot import collect

class FakeSpotify:
    def current_user_top_tracks(self, **kw):
        return {'items':[{'id':kw['time_range'],'name':'Song','artists':[{'name':'Artist'}]}]}
    def current_user_top_artists(self, **kw):
        return {'items':[{'id':kw['time_range'],'name':'Artist'}]}
    def current_user_recently_played(self, **kw):
        return {'items':[{'track':{'id':'recent','name':'Song','artists':[]},'played_at':'2026-12-13T12:00:00Z'}]}
    def current_user_saved_tracks(self, **kw):
        return {'items':[{'track':{'id':'saved1','name':'A'}}], 'next':'next'}
    def next(self, page):
        return {'items':[{'track':{'id':'saved2','name':'B'}}], 'next':None}

class SnapshotTests(unittest.TestCase):
    def test_all_windows_and_library_pages(self):
        data=collect(FakeSpotify())
        self.assertEqual(set(data['top_tracks']), {'short_term','medium_term','long_term'})
        self.assertEqual(set(data['top_artists']),set(data['top_tracks']))
        self.assertEqual([x['id'] for x in data['saved_tracks']], ['saved1','saved2'])
    def test_no_invented_play_duration_or_skips(self):
        data=collect(FakeSpotify())
        self.assertEqual(data['recently_played'][0]['played_at'],'2026-12-13T12:00:00Z')
        self.assertNotIn('ms_played',data['recently_played'][0])
        self.assertNotIn('skipped',data['recently_played'][0])
    def test_failed_library_does_not_yield_partial_snapshot(self):
        client=FakeSpotify()
        def fail(page): raise RuntimeError('API failure')
        client.next=fail
        with self.assertRaises(RuntimeError): collect(client)

if __name__=='__main__': unittest.main()
