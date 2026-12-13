# Find New Good Music

Personalized discovery based on Spotify Extended Streaming History, not just top artists. The original MIT-licensed DIY Discovery engine remains intact.

## Inputs

Request Extended Streaming History and Account Data at https://www.spotify.com/account/privacy/. Extract the audio history files and locate YourLibrary.json. Keep both outside this public repository. The original engine also requires spotify_clean.sqlite3 and spotify_clean_audio_features.sqlite3; see its README for database requirements. Their availability and coverage must be verified before a live run.

Install with Python 3.10+:

    pip install -r requirements.txt pandas
    python -m unittest -v test_discovery

Preview without creating a playlist:

    python find_new_good_music.py --history /private/history --library /private/YourLibrary.json

The preview writes recommendations.json under your home directory (or use --output outside the repository). It includes a reason for each track. The program excludes recorded plays across the supplied archive and saved songs, including many common alternate versions. It uses the last three years to learn preferences.

## Ranking

- 55% audio/mood similarity to the weighted listening profile (repeat plays, time listened, completed plays, recent listening, and skip penalties)
- 20% lower catalog popularity
- 15% favorite-artist affinity
- 10% novelty (constant across eligible unheard tracks)

Popularity of 80/100 or higher halves the score. Unknown popularity receives a neutral rarity score. Catalog popularity may be historical rather than current. Unliked popular tracks are not necessarily disliked. Recommendations are limited to 35; fewer than 30 eligible tracks prevents publishing.

## Optional publishing

Set SPOTIPY_CLIENT_ID, SPOTIPY_CLIENT_SECRET and SPOTIPY_REDIRECT_URI as environment variables, not in GitHub. Add --publish to the preview command only when ready to create a private Spotify playlist named Songs Rachael Might Like. The program checks the live saved library again before publishing. Spotify authorization and endpoint compatibility must be verified on a live account. No private inputs, tokens or output should be committed.

The new entry point is independent of the original web configuration interface.
