# TruthLabs

Fact-checks text and recordings, and shows the sources behind every verdict.

- `backend/`: a FastAPI server that transcribes, fact-checks, and handles accounts and limits
- `extension/`: a Chrome extension (side panel) that uses it

## Run it

You need [uv](https://docs.astral.sh/uv/) and an [Anthropic API key](https://platform.claude.com/).

```bash
cd backend
cp .env.example .env    # then put your API key in .env
uv run uvicorn truthlabs.main:app --env-file .env
```

The API documentation is at <http://localhost:8000/docs>. The first recording takes longer, because
the speech model (about 500 MB) is downloaded from Hugging Face.

Then load the extension: open `chrome://extensions`, turn on **Developer mode**, choose **Load
unpacked** and pick the `extension` folder. Click the TruthLabs icon to open the panel, or select
text on a page, right-click it and choose **Fact-check**.

## API

| Request | Purpose |
|---|---|
| `POST /v1/auth/signup`, `/signin`, `/signout` | Accounts. The first two return a `token`. |
| `GET /v1/me` | The signed-in user and their remaining allowance |
| `POST /v1/checks/text` | Check a text: `{"text": "..."}` |
| `POST /v1/checks/audio` | Check a recording: multipart form, field `file` |
| `GET /v1/checks/{id}` | Progress and result of a check |
| `GET /v1/checks` | The 20 most recent checks |

Send the token as `Authorization: Bearer <token>`. A check takes from seconds to a few minutes, so
the two `POST` endpoints answer at once with an `id`. Poll `GET /v1/checks/{id}` until `status` is
`done` or `failed`.

## How a check works

1. A recording is transcribed on the server by Whisper, a speech recognition neural network.
2. Claude picks out the claims that evidence could confirm or refute.
3. For each claim, Claude searches the web. The API attaches the URL and quoted passage of each
   search result it relies on.
4. A separate request judges the claim from those citations only: supported, refuted, mixed or
   unverified. It refers to sources by number, so it cannot make up a link. If no source backs the
   verdict, the server changes it to unverified.

Verdicts can still be wrong: a source may be unreliable, or misread.

## Limits

Each user gets 20 text checks and 5 recordings an hour. Counting happens in the database in one
atomic step, so parallel requests cannot get around it. Checks that fail because of the server or
the AI service are given back. Sign-ins and sign-ups are limited by IP address. All limits are in
`backend/truthlabs/config.py`.

## Before you put it online

- Serve it over HTTPS. Set the address in `extension/config.js` and in `host_permissions` in
  `extension/manifest.json`.
- Behind a proxy, start uvicorn with `--proxy-headers` and `--forwarded-allow-ips`. Otherwise all
  users share one IP address, and one sign-in limit.
- Email addresses are not verified and there is no password reset. Until there is, someone can open
  several accounts to get a larger allowance (5 a day per IP address).
- Run a single server process. Checks run inside it, and starting a second one marks the first
  one's running checks as failed.
- Submitted text goes to Anthropic. Claude Opus 5.6 requires 30-day data retention; to use another
  model, set `TRUTHLABS_MODEL`. Recordings stay on the server and are not saved, but texts and
  transcripts are stored in the database.

## Develop

```bash
cd backend
uv run pytest
uv run ruff check .
```

The tests never call the real Claude API. To see real verdicts on statements with known answers,
which uses your API key and costs money:

```bash
uv run --env-file .env python scripts/live_check.py
```

`backend/tests/fake_claude.py` is a stand-in for the Claude API. The file explains how to run the
whole app against it without an API key.
