
## Browser tabs
To open a URL in a browser, use `deck-open <url>` (not `open` or `open -a "Google Chrome"`). It routes the tab into this project's Chrome tab group automatically, from this folder `deck-open` figures out which project, so you don't need to name it.
To open ANY PDF — one you generate OR an existing file you want to show James — use `deck-pdf <file.pdf>` instead of `open`, so it lands in The Office PDF panel instead of a stray Preview window. Videos (mp4, mov, m4v, webm, mkv) the same way: `deck-video <file>` plays them in that panel, never `open`/QuickTime.
