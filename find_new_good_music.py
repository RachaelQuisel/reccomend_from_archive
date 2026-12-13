"""Private, history-first entry point for the upstream DIY Discovery engine."""
import argparse
import json
import math
import os
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

PLAYLIST = 'Songs Rachael Might Like'


def track_id(uri):
    return uri.split(':')[-1] if isinstance(uri, str) and uri.startswith('spotify:track:') else None


def identity(artist, title):
    title = re.sub(r'\s*(?:[-–—]|\(|\[)\s*(?:\d{4}\s+)?(?:remaster(?:ed)?|live|acoustic|radio edit|demo|mono|stereo)\b.*$', '', title, flags=re.I)
    return (' '.join(artist.casefold().split()), ' '.join(title.casefold().split()))


def read_history(folder):
    files = sorted(set(folder.rglob('Streaming_History_Audio_*.json')) | set(folder.rglob('endsong_*.json')))
    if not files:
        raise ValueError('No extended streaming history files found')
    events = []
    seen = set()
    for path in files:
        records = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(records, list):
            raise ValueError('Expected an array in ' + path.name)
        for row in records:
            if not track_id(row.get('spotify_track_uri')):
                continue
            ts = datetime.fromisoformat(row['ts'].replace('Z', '+00:00'))
            ms = row['ms_played']
            if ts.tzinfo is None or not isinstance(ms, int) or ms < 0:
                raise ValueError('Invalid playback timestamp or duration in ' + path.name)
            key = (row['spotify_track_uri'], ts, ms, row.get('reason_end'), row.get('skipped'))
            if key not in seen:
                seen.add(key)
                events.append(row)
    if not events:
        raise ValueError('No music playback events found')
    return events


def read_library(path):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or not isinstance(data.get('tracks'), list):
        raise ValueError('Expected Account Data YourLibrary.json with a tracks array')
    ids, names = set(), set()
    for row in data['tracks']:
        tid = track_id(row.get('uri'))
        if tid:
            ids.add(tid)
        if row.get('artist') and row.get('track'):
            names.add(identity(row['artist'], row['track']))
        elif not tid:
            raise ValueError('A saved track has no usable identity')
    return ids, names


def summarize(events, now, years=3):
    try:
        cutoff = now.replace(year=now.year-years)
    except ValueError:
        cutoff = now.replace(year=now.year-years, day=28)
    stats = {}
    for row in events:
        ts = datetime.fromisoformat(row['ts'].replace('Z', '+00:00'))
        if not cutoff <= ts <= now:
            continue
        tid = track_id(row.get('spotify_track_uri'))
        if not tid:
            continue
        ms = row['ms_played']
        skipped = row.get('skipped') is True or row.get('reason_end') == 'fwdbtn'
        completed = row.get('reason_end') == 'trackdone' and not skipped
        s = stats.setdefault(tid, dict(plays=0, skips=0, completed=0, ms_played=0, weight=0.0,
            artist=row.get('master_metadata_album_artist_name') or '', title=row.get('master_metadata_track_name') or ''))
        s['plays'] += 1
        s['skips'] += int(skipped)
        s['completed'] += int(completed)
        s['ms_played'] += ms
        if not skipped and (ms >= 30000 or completed):
            decay = 2 ** (-(now-ts).total_seconds() / (365.25*86400))
            s['weight'] += (ms/60000) * decay * (1.25 if completed else 1.0)
    for s in stats.values():
        s['weight'] *= 1 - 0.5 * s['skips'] / s['plays']
    return stats


def rank_candidates(candidates, excluded_ids, excluded_names, favorite_artists, limit=35):
    ranked = []
    for c in candidates:
        key = identity(c['artist'], c['name'])
        if c['id'] in excluded_ids or key in excluded_names:
            continue
        match = float(c['score'])
        if not math.isfinite(match):
            continue
        popularity = c.get('popularity')
        known = isinstance(popularity, (int, float)) and math.isfinite(popularity) and 0 <= popularity <= 100
        rarity = 1 - popularity/100 if known else 0.5
        familiar = key[0] in favorite_artists
        score = 0.55 * max(0, min(1, match)) + 0.20 * rarity + 0.15 * familiar + 0.10
        if known and popularity >= 80:
            score *= 0.5
        reason = f'Audio/mood fit {match:.0%}; ' + ('favorite artist' if familiar else 'new artist')
        reason += f'; catalog popularity {popularity}/100' if known else '; popularity unknown'
        reason += '; no matching saved song or recorded play'
        ranked.append(dict(c, discovery_score=score, reason=reason))
    result, ids, names = [], set(), set()
    for c in sorted(ranked, key=lambda x: (-x['discovery_score'], x['id'])):
        key = identity(c['artist'], c['name'])
        if c['id'] not in ids and key not in names:
            ids.add(c['id'])
            names.add(key)
            result.append(c)
        if len(result) >= limit:
            break
    return result


def run(args):
    history = read_history(args.history)
    liked_ids, liked_names = read_library(args.library)
    excluded_ids = liked_ids | {track_id(r['spotify_track_uri']) for r in history}
    excluded_names = liked_names | {identity(r.get('master_metadata_album_artist_name') or '',
        r.get('master_metadata_track_name') or '') for r in history}
    stats = summarize(history, datetime.now(timezone.utc))
    top = sorted((tid for tid in stats if stats[tid]['weight'] > 0), key=lambda t: -stats[t]['weight'])[:150]
    if not top:
        raise ValueError('No positive listening evidence in the past three years')
    # Reuse upstream audio features, mood clustering and candidate discovery.
    import recommend as engine
    import numpy as np
    for db in (engine.DB_PATH, engine.AUDIO_FEATURES_DB_PATH):
        if not Path(db).is_file():
            raise FileNotFoundError('Missing required catalog database: ' + Path(db).name)
    engine.config.popularity_max = 100
    engine.config.similar_popularity_max = 100
    engine.USE_API_RELATED_ARTISTS = False
    artist_weights = defaultdict(float)
    for s in stats.values():
        if s['artist']:
            artist_weights[s['artist']] += s['weight']
    artists = sorted(artist_weights, key=artist_weights.get, reverse=True)[:20]
    favorites = {identity(a, '')[0] for a in artists}
    features = engine.get_audio_features_from_db(top).dropna().reset_index(drop=True)
    if features.empty:
        raise ValueError('Catalog has no usable audio features for the listening profile')
    centers, shares, clusters, scaler, weights = engine.train_mood_clusters(features,
        np.array([stats[t]['weight'] for t in features['track_id']]))
    with sqlite3.connect(engine.DB_PATH) as db:
        genre_counts = defaultdict(float)
        for artist in artists:
            for (genre,) in db.execute('SELECT DISTINCT ag.genre FROM artist_genres ag JOIN artists a ON ag.artist_rowid=a.rowid WHERE a.name=?', (artist,)):
                genre_counts[genre] += artist_weights[artist]
    genres = sorted(genre_counts, key=genre_counts.get, reverse=True)[:10]
    client = None
    if args.publish:
        from spotipy import Spotify
        from spotipy.oauth2 import SpotifyOAuth
        if not all(os.getenv(k) for k in ('SPOTIPY_CLIENT_ID','SPOTIPY_CLIENT_SECRET','SPOTIPY_REDIRECT_URI')):
            raise ValueError('Set Spotify credentials in environment variables before publishing')
        client = Spotify(auth_manager=SpotifyOAuth(scope='user-library-read playlist-modify-private', cache_path=str(Path.home()/'.find-new-good-music-token')))
        page = client.current_user_saved_tracks(limit=50)
        while page:
            for item in page['items']:
                t = item.get('track') or {}
                if t.get('id'):
                    excluded_ids.add(t['id'])
                for a in t.get('artists', []):
                    if a.get('name') and t.get('name'):
                        excluded_names.add(identity(a['name'], t['name']))
            page = client.next(page) if page.get('next') else None
    candidates = {}
    for _ in range(3):
        pool = (engine.query_candidates(genres, excluded_ids, limit=250) if genres else [])
        pool += engine.get_similar_artist_tracks_local(artists, excluded_ids, limit=150)
        for c in pool:
            candidates[c['id']] = c
    if not candidates:
        raise ValueError('No candidates found in the catalog')
    ranked = engine.recommend(centers, shares, clusters, list(candidates.values()), scaler, weights)
    picks = rank_candidates(ranked, excluded_ids, excluded_names, favorites)
    output = args.output.expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({'playlist': PLAYLIST, 'profile_tracks': len(stats),
        'profile_audio_coverage': f'{len(features)}/{len(top)}', 'tracks': picks}, indent=2), encoding='utf-8')
    print(f'{len(picks)} recommendations written to {output}')
    if len(picks) < 30:
        raise ValueError('Fewer than 30 eligible recommendations; no playlist created. Expand catalog coverage.')
    if client:
        user = client.current_user()
        playlist = client.user_playlist_create(user['id'], PLAYLIST, public=False)
        client.playlist_add_items(playlist['id'], ['spotify:track:'+c['id'] for c in picks])
        print(playlist['external_urls']['spotify'])


def main():
    parser = argparse.ArgumentParser(description='Find New Good Music')
    parser.add_argument('--history', required=True, type=Path)
    parser.add_argument('--library', required=True, type=Path)
    parser.add_argument('--output', type=Path, default=Path.home()/'find-new-good-music'/'recommendations.json')
    parser.add_argument('--publish', action='store_true', help='Create a private Spotify playlist; otherwise preview only')
    args = parser.parse_args()
    run(args)


if __name__ == '__main__':
    main()
