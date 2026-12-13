"""Read-only Spotify API snapshot; no exact lifetime play counts are inferred."""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

SCOPES = 'user-top-read user-read-recently-played user-library-read'
REDIRECT = 'http://127.0.0.1:8888/callback'
WINDOWS = ('short_term', 'medium_term', 'long_term')


def track(item):
    return {'id': item.get('id'), 'name': item.get('name'),
            'artists': [a['name'] for a in item.get('artists', [])]}


def collect(client):
    top_tracks = {w: [track(t) for t in client.current_user_top_tracks(limit=50, time_range=w)['items']] for w in WINDOWS}
    top_artists = {w: [{'id': a.get('id'), 'name': a.get('name')} for a in client.current_user_top_artists(limit=50, time_range=w)['items']] for w in WINDOWS}
    recent = [{'track': track(r['track']), 'played_at': r['played_at']} for r in client.current_user_recently_played(limit=50)['items']]
    saved = []
    page = client.current_user_saved_tracks(limit=50)
    while page:
        saved.extend(track(r['track']) for r in page['items'] if r.get('track'))
        page = client.next(page) if page.get('next') else None
    return {'source': 'Spotify Web API', 'collected_at': datetime.now(timezone.utc).isoformat(),
            'top_tracks': top_tracks, 'top_artists': top_artists,
            'recently_played': recent, 'saved_tracks': saved,
            'limitations': 'Top items are affinity rankings, not play counts. Recent playback is limited to the latest 50 returned events. Skip status and time listened are unavailable.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client-id', default=os.getenv('SPOTIPY_CLIENT_ID'))
    parser.add_argument('--output', type=Path, default=Path.home() / 'spotify_snapshot.json')
    args = parser.parse_args()
    if not args.client_id:
        parser.error('Set SPOTIPY_CLIENT_ID or pass --client-id (not a secret).')
    from spotipy import Spotify
    from spotipy.oauth2 import SpotifyPKCE
    from spotipy.cache_handler import MemoryCacheHandler
    auth = SpotifyPKCE(client_id=args.client_id, redirect_uri=REDIRECT,
                       scope=SCOPES, cache_handler=MemoryCacheHandler())
    client = Spotify(auth_manager=auth, requests_timeout=15, retries=0, status_retries=0)
    data = collect(client)
    output = args.output.expanduser()
    with output.open('x', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(data['saved_tracks'])} library tracks and {len(data['recently_played'])} recent events to {output}")


if __name__ == '__main__':
    main()
