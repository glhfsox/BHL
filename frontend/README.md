# Screenshot Perfect

Implement exactly the screenshot and nothing else

This project was built with [Lovable](https://lovable.dev).

## Build with Lovable

Continue developing this project in the [Lovable editor](https://lovable.dev/projects/6dfc51b1-e627-445f-8bac-1838e06ca83a).

- **Ship faster**: describe what you want to build and Lovable handles the code.
- **Stay in sync**: every change made in Lovable is committed straight to this repository.
- **Full ownership**: this code is yours. Push to `main` on GitHub and your changes sync back into Lovable, ready for your next prompt.

## Development

Prefer working locally? You need Node.js and npm — [install with nvm](https://github.com/nvm-sh/nvm#installing-and-updating).

```sh
git clone <this-repository-url>
cd <repository-name>
npm i
npm run dev
```

## Notes

- All times on the dashboard are UTC, shown without a `Z` suffix. They are cut from the ISO strings in `src/monitor/derive.ts` (`formatTime`, `formatTimeSec`, `formatDateTime`), not converted to the machine's local time zone.

## Live data

By default the dashboard reads the local SQLite store when its file exists, and the bundled fixture otherwise. Create the store from the repo root:

```sh
python3 data/kb/load_kb.py
cd data/store && python3 -m store init --seed seed/demo.json
```

- `BHL_DB_PATH`: path to the SQLite file (default `data/var/bhl.db`; a relative path is taken from the repo root).

For local recovery, start the dashboard with `npm run dev -- --host 127.0.0.1` and open **Failed inbox**. Choose **New request** or select an existing request for a repeat. The save endpoint uses Python on PATH and the same SQLite file as the dashboard. Blank item quantities are saved for clarification.
- `BHL_DASHBOARD_SOURCE`: `sqlite` always reads the store (stale snapshot if it cannot be read), `fixture` always uses the demo data; unset picks the store when the file exists.
- `?data=stale` keeps the simulated stale demo, whatever the source.

The dashboard only reads; it polls about every 5 seconds.
