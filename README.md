# Lookout

Nature, space and history documentaries worth your evening.

- **Bored?** Open the site, pick a mood, get one good documentary. Hit "Another one" until something sticks.
- **Never miss one.** A daily check emails you when a new title gets a release date, and again the day it's out.

Nobody curates it by hand after setup. A script looks for new titles every morning, keeps the good ones and turns the rest away.

## Set it up

1. Create an empty public repo called `lookout` and push these files to the `main` branch.
2. In the repo, go to **Settings > Pages** and set **Source** to **GitHub Actions**.
3. Get a free key at [themoviedb.org](https://www.themoviedb.org/settings/api). Then go to **Settings > Secrets and variables > Actions > New repository secret**, name it `TMDB_KEY`, and paste the key.
4. Go to **Actions > Daily check > Run workflow**.

The site will be at `https://<your-username>.github.io/lookout/`.

Without the key it still works, using only the hand-picked list in `data/curated.json`, with no pictures and no new finds.

## Alerts

Out of the box, alerts are posted as issues on this repo, and GitHub emails them to you.

To let other people subscribe, and to switch from plain GitHub emails to the designed one, make a free [Buttondown](https://buttondown.com) account, then:

1. Add your API key as a repository secret named `BUTTONDOWN_API_KEY`.
2. Put your username in `config.json` under `buttondown_username`. The signup popup, button and form appear on the site.
3. Subscribe yourself. Alerts now go through Buttondown instead of GitHub.
4. To see the design first, go to **Actions > Daily check > Run workflow**, and tick the sample box. It lands in your own inbox and nobody else's.

If Buttondown can't send an alert, or you aren't a confirmed subscriber, you still get it by GitHub.

Addresses live in Buttondown, never in this repo. The popup waits until someone has looked at three picks or spent a while on the page, and a "no thanks" keeps it away for 60 days.

## For search engines and calendars

`site/releases/` is a plain page of every upcoming release, rebuilt each morning. `site/calendar.ics` is the same list as a calendar feed. Every pick has its own link, so sharing one opens that exact title.

## How it decides

All the taste lives in `scripts/rules.py`. A title gets in only if it:

1. is a documentary, and not reality, crime, drama, music or a kids' show
2. avoids every blocked topic (ancient aliens, true crime, celebrity profiles, treasure hunters and so on)
3. is clearly about nature, space or history
4. comes from one of a short list of studios that only make the good stuff (BBC Natural History Unit, Silverback, Wildstar, Lion Television and others), is a PBS strand like NOVA, or is a new title, squarely on topic, from a big name such as Nat Geo, PBS or the BBC
5. isn't season 5 or later of a long-running show, unless it's one of those studios and viewers love it
6. isn't rated poorly once enough people have seen it

History on Netflix doesn't count on its own, because it's too often actors in costume. `data/turned-away.txt` lists what was kept out on the last check and why.

To change its mind, edit the lists at the top of `scripts/rules.py`. To add a favorite of your own, add a line to `data/curated.json`.

## The library

It grows in three ways: hand-picked titles in `data/curated.json`, every new release that gets past the rules, and a daily sweep of the best studios' back catalogs that keeps only what viewers rate highly. Anything that can't be watched in the US is left off the site until it can.

## Early news

Databases can take weeks to pick up a new announcement. So once a week, a scheduled Claude task reads the news and adds well-sourced new titles to `data/curated.json`. `tests/test_curated.py` checks every entry, so a bad one can't reach the site.

## The full list

Arrange it by year, studio, mood, length or A to Z, show one mood, search by title, studio or narrator, and tick off what you've seen. Once the daily check knows where most titles stream, an extra "Service" option appears, so you can see what's on the services you pay for.

## The look

Point at a mood and it opens up. Point at a card and it widens. On a phone, tap. Every title has an illustrated cover, drawn in code in `site/covers.js`, and a real photo takes its place once the TMDB key is in.

## Run it on your computer

```
python scripts/update.py
python scripts/notify.py --preview
python -m http.server -d site
```

Then open http://localhost:8000. It needs Python and nothing else.

## Credits

Titles and pictures come from [TMDB](https://www.themoviedb.org). This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability comes from [JustWatch](https://www.justwatch.com), and some upcoming dates from [TVmaze](https://www.tvmaze.com) (CC BY-SA). TMDB and JustWatch data are free for non-commercial use, so don't put ads on it.

Fonts: Young Serif and Carlito, both under the SIL Open Font License. Artwork and code: MIT.
