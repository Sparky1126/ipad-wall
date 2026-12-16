iPad Wall v2
1. Copy this folder to the mini PC (where Plex runs).
2. Get your Plex token: open Plex web, play anything, View XML - token is in the URL (X-Plex-Token=...). Keep it private.
3. Run:  PLEX_TOKEN=yourtoken python3 server.py
   (Windows: set PLEX_TOKEN=yourtoken then python server.py)
4. On the iPad, open Safari to http://<mini-pc-ip>:8099
5. Share button > Add to Home Screen. Open from that icon for full screen.
6. Settings > Display & Brightness > Auto-Lock > Never, keep it plugged in.
Tap-to-play needs Plex open on the TV. If the TV app refuses, daily + now-playing posters still work.
