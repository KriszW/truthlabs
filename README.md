<p align="center">
  <img src="docs/banner.png" alt="TruthLabs: fact-check text and recordings, with sources you can open" width="100%">
</p>

<p align="center">
  <a href="https://github.com/KriszW/truthlabs/actions/workflows/ci.yml"><img src="https://github.com/KriszW/truthlabs/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-1f49b6" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/Docker-ready-1f49b6" alt="Docker ready">
  <img src="https://img.shields.io/badge/Chrome-116%2B-7a2b99" alt="Chrome 116 or newer">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> &nbsp;|&nbsp;
  <a href="#put-it-online">Put it online</a> &nbsp;|&nbsp;
  <a href="#use-a-local-model">Local models</a> &nbsp;|&nbsp;
  <a href="#settings">Settings</a> &nbsp;|&nbsp;
  <a href="#api">API</a> &nbsp;|&nbsp;
  <a href="#look-after-your-server">Maintenance</a> &nbsp;|&nbsp;
  <a href="#troubleshooting">Troubleshooting</a>
</p>

TruthLabs finds the claims in a text or a recording, looks each one up on the web, and tells you
what holds up. Every verdict comes with the pages and passages behind it. You run the server
yourself, with Claude or a model on your own hardware, and use it from a Chrome side panel or over HTTP.

<table>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/panel-dark.png">
        <img src="docs/panel-light.png" alt="The side panel. A checked text is marked blue, red, purple and grey, one colour per verdict.">
      </picture>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/claims-dark.png">
        <img src="docs/claims-light.png" alt="Three claims with their verdicts, explanations and numbered sources.">
      </picture>
    </td>
  </tr>
</table>

<p align="center"><sub>The Chrome extension. These screenshots show sample data, not real sources.</sub></p>

## What you get

| Feature | Details |
|---|---|
| **Text and audio** | Paste text, select it on any page, or upload a recording of up to 15 minutes. |
| **Videos while they play** | Listen to a tab, read along, and check the last minute with one click. |
| **Sources you can open** | Links and quotes come from the search tool itself. The AI cannot make one up. |
| **Honest verdicts** | Supported, refuted, mixed or unverified. Without a source behind it, a verdict becomes "unverified". |
| **Claude or your own model** | Use Claude with an API key, or a local model through Ollama and similar servers. |
| **Private sound** | Speech recognition runs on your server. Sound never leaves it and is not saved. |
| **Accounts and limits** | Everyone signs in, and each person has an hourly allowance. |
| **Small to run** | One container and one SQLite file. HTTPS takes two extra lines. |

## How it works

```mermaid
flowchart LR
    T[Text, or a recording<br>transcribed by Whisper] --> C[Find<br>the claims]
    C --> R[Search the web<br>for each one]
    R --> J[Judge it from the<br>passages found]
    J --> V[Verdict<br>with sources]
```

1. **Transcribe.** Whisper, a speech recognition neural network, turns a recording into text.
2. **Find claims.** The model picks out what evidence could confirm or refute. Opinions, jokes and
   predictions are left alone.
3. **Research.** For each claim, the model searches the web. The search itself supplies the address and
   passage of every source.
4. **Judge.** A separate request decides from those sources alone. It refers to sources by number,
   so it has no way to add a link of its own.

> [!IMPORTANT]
> Verdicts can be wrong. A source may be unreliable, or misread. Open the sources before you rely on
> one.

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) with Compose, 2 GB of free memory, and an
[Anthropic API key](https://platform.claude.com/). To do without the key, [use a local
model](#use-a-local-model) instead.

**1. Get the code**

```bash
git clone https://github.com/KriszW/truthlabs.git
cd truthlabs/backend
cp .env.example .env
```

**2. Put your key in `.env`**

```ini
ANTHROPIC_API_KEY=your-key
```

**3. Start the server**

```bash
docker compose up -d --build
```

Open <http://localhost:8000/health>. You should see `{"service":"truthlabs","status":"ok"}`.

**4. Add the extension**

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Choose **Load unpacked** and pick the `extension` folder.
3. Click the TruthLabs icon and create an account.

To check something on a page, select it, right-click and choose **Fact-check**.

### Check a video while it plays

1. In the panel, choose **Live**, then **Listen to a tab**.
2. Pick the tab in Chrome's window, and leave the switch for its audio on.
3. When you hear something doubtful, choose **Check the last minute**.

What is said appears in the panel, usually within 20 seconds. Verdicts take a minute or two more, and you
can keep watching meanwhile. Each person can listen for 15 minutes an hour. Music and people talking over
each other make the transcript worse, and copy-protected video may stay silent.

> [!NOTE]
> The first recording takes longer, because the speech model (about 500 MB) is downloaded once.

<details>
<summary><b>Run it without Docker</b></summary>

<br>

Install [uv](https://docs.astral.sh/uv/), then run this in the `backend` folder:

```bash
uv run uvicorn truthlabs.main:app --env-file .env
```

The database is created in the folder you start it from.

</details>

## Use a local model

TruthLabs can run without Claude. A model on your own hardware does the fact-checking, and
[SearXNG](https://docs.searxng.org/), a search engine that you also run yourself, finds the sources. It
costs nothing per check, and your texts stay with you. Only the search queries go out, to public search
engines.

> [!WARNING]
> Expect weaker verdicts than with Claude. Small models misread evidence more often, and they only see
> the short snippets that the search returns, not the whole pages.

**1. Put this in `.env`:**

```ini
COMPOSE_PROFILES=local
TRUTHLABS_LOCAL_LLM_URL=http://ollama:11434/v1
TRUTHLABS_MODEL=qwen3:8b
TRUTHLABS_SEARCH_URL=http://search:8080
TRUTHLABS_MAX_PARALLEL_CLAIMS=1
```

For HTTPS as well, write `COMPOSE_PROFILES=https,local`.

**2. Start everything.** This downloads about 4 GB, and needs 10 GB of disk space:

```bash
docker compose up -d --build
```

**3. Download the model,** about 5 GB for this one:

```bash
docker compose exec ollama ollama pull qwen3:8b
```

**Choosing a model.** Any model from the [Ollama library](https://ollama.com/library) works. Bigger ones
judge better. It should fit in the memory of your graphics card, with a few GB to spare.

**Speed.** Use a GPU if you can. For an NVIDIA card, uncomment `gpus: all` in `compose.yaml`. Without a GPU,
pick `qwen3:4b-instruct-2507-q4_K_M`. On GitHub's machines, a claim then takes about
two minutes, sometimes four. Do not use plain `qwen3:4b` for this. That version always reasons at length
first, which takes far longer, and with reasoning turned off it mixes up its sources.

<details>
<summary><b>Use Ollama, LM Studio, llama.cpp or vLLM outside Docker</b></summary>

<br>

On a Mac this is the better way, because Docker cannot use its graphics chip there. Any server works that
offers OpenAI's chat API with JSON schemas. From inside Docker, your own machine is called
`host.docker.internal`:

```ini
TRUTHLABS_LOCAL_LLM_URL=http://host.docker.internal:11434/v1
```

- The server must accept connections from Docker. For Ollama on Linux, set `OLLAMA_HOST=0.0.0.0`, and make
  sure that a firewall keeps strangers out.
- **Give the model room for at least 16,000 tokens.** Ollama cuts off longer prompts without a word. Set
  `OLLAMA_CONTEXT_LENGTH=16384`.
- To start only the search engine from this setup, run `docker compose up -d api search`.

</details>

## Put it online

The server only accepts connections from its own machine until you do this.

**1. Point a domain at your server,** and open ports 80 and 443.

**2. Add two lines to `.env`:**

```ini
DOMAIN=truthlabs.example.com
COMPOSE_PROFILES=https
```

**3. Start it again:**

```bash
docker compose up -d
```

Your server is now at `https://truthlabs.example.com`. The second line starts
[Caddy](https://caddyserver.com/), a small web server that sits in front of TruthLabs. It encrypts the
connection, so nobody can read your password on the way, and renews the certificate for you.

**4. Connect the extension.** On its sign-in screen, open **Server**, enter your address and choose
**Use this server**. Chrome asks for permission to connect to it.

**5. Close sign-ups** once everyone has an account. Otherwise anyone who finds your server can spend
your API credit:

```ini
TRUTHLABS_ALLOW_SIGNUPS=false
```

Run `docker compose up -d` again to apply it. You can still [add people yourself](#look-after-your-server).

<details>
<summary><b>Use your own reverse proxy</b></summary>

<br>

Leave out `COMPOSE_PROFILES`, and forward your domain to `127.0.0.1:8000`. The proxy must:

- **pass on `X-Forwarded-For`.** The sign-in and sign-up limits are per IP address. Without it, all
  visitors share one limit.
- **allow uploads of 26 MB.** In nginx that is `client_max_body_size 26m;`.

</details>

### Closer checks

Normally, the model researches a claim once and then judges it. With `TRUTHLABS_WORKFLOW=full`, a claim
goes through more hands:

1. A **planner** works out what would settle it.
2. Two **researchers** search separately, one for evidence that it is true and one for evidence that it is
   false.
3. A **judge** decides from the sources they found.
4. A **reviewer** answers the claim again from the same sources. If they disagree, or if something is
   missing after one more search, the verdict becomes "unverified".

`TRUTHLABS_WORKFLOW=auto` does this only when the first round leaves doubt: the sources disagree, or fewer
than two websites back the verdict.

**Both are off by default, because they have not proved useful yet.** With a small local model, the simple
check got 75 of 78 test statements right and the full workflow 76 of 78, in more than three times the time.
They have not been measured with Claude. See the [results](docs/verification-plan.md#results), or
[measure the verdicts](#measure-the-verdicts) yourself.

### What it costs

With a [local model](#use-a-local-model), a check costs nothing but electricity. With Claude, you pay
Anthropic for what your server uses. By default, one check covers up to 8 claims with up to 4
searches each. Searches cost $10 per 1,000, so at most $0.32 a check, and
[Claude usage](https://platform.claude.com/docs/en/about-claude/pricing) comes on top. Lower
`TRUTHLABS_MAX_CLAIMS` or `TRUTHLABS_MAX_SEARCHES_PER_CLAIM` to spend less. A monthly spending limit
in the Claude Console protects you from surprises.

### What leaves your server

| Data | Where it goes |
|---|---|
| Recordings, and the sound of tabs | Nowhere. They are transcribed on your server and then deleted. |
| Texts and transcripts | Into your database, and to Anthropic for checking. The default model, Claude Opus 5.6, requires 30-day data retention at Anthropic. With a local model they go nowhere else. |
| Search queries about the claims | To Anthropic's web search. With a local model, to the search engines that SearXNG asks. |
| Passwords and sign-in tokens | Only into your database, as hashes |

The [privacy policy](PRIVACY.md) covers the extension and the server in full. If other people use your
server, you are responsible for their data.

## Settings

Set these in `.env`, then run `docker compose up -d`. Everything is optional, except the API key or a
local model.

| Setting | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | | Your key for the Claude API. Not needed with a local model. |
| **Access** | | |
| `TRUTHLABS_ALLOW_SIGNUPS` | `true` | Whether anyone can create an account |
| `TRUTHLABS_SESSION_DAYS` | `30` | Days until people have to sign in again |
| `TRUTHLABS_SIGNINS_PER_15_MINUTES` | `10` | Sign-in attempts per IP address |
| `TRUTHLABS_SIGNUPS_PER_DAY` | `5` | New accounts per IP address |
| **Allowance per user** | | |
| `TRUTHLABS_TEXT_CHECKS_PER_HOUR` | `20` | Text checks |
| `TRUTHLABS_AUDIO_CHECKS_PER_HOUR` | `5` | Recordings |
| `TRUTHLABS_LIVE_MINUTES_PER_HOUR` | `15` | Minutes of listening to a tab. `0` turns it off. |
| **Fact-checking** | | |
| `TRUTHLABS_MODEL` | `claude-opus-5-6` | Model that finds, researches and judges claims. With a local model, its name there. |
| `TRUTHLABS_MODEL_FALLBACKS` | `true` | Retry a declined request on another Claude model. Set to `false` for Claude Haiku. |
| `TRUTHLABS_LOCAL_LLM_URL` | | Address of a model server with an OpenAI-style API. Setting it turns Claude off. |
| `TRUTHLABS_LOCAL_LLM_KEY` | | Its API key, if it needs one |
| `TRUTHLABS_LOCAL_LLM_REASONING` | | How long a reasoning model thinks: `none`, `low`, `medium` or `high` |
| `TRUTHLABS_SEARCH_URL` | | Address of the SearXNG server that a local model searches with |
| `TRUTHLABS_READ_PAGES` | `false` | With a local model: open the pages that the search finds, instead of relying on its short snippets |
| `TRUTHLABS_WORKFLOW` | `simple` | How thoroughly a claim is checked: `simple`, `auto` or `full`. See [Closer checks](#closer-checks). |
| `TRUTHLABS_MAX_CLAIMS` | `8` | Claims per check. The rest are counted and reported. |
| `TRUTHLABS_MAX_SEARCHES_PER_CLAIM` | `4` | Web searches per claim |
| `TRUTHLABS_MAX_PARALLEL_CLAIMS` | `6` | Claims checked at the same time, over all users |
| `TRUTHLABS_MAX_TEXT_CHARS` | `20000` | Longest text |
| **Speech recognition** | | |
| `TRUTHLABS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3` or `turbo`. Bigger is more accurate, slower and needs more memory. |
| `TRUTHLABS_WHISPER_COMPUTE_TYPE` | `int8` in Docker, else `default` | Number format. `int8` is fastest on a CPU. |
| `TRUTHLABS_WHISPER_DEVICE` | `auto` | `cpu`, `cuda` or `auto`. The Docker image has no GPU support. |
| `TRUTHLABS_MAX_AUDIO_SECONDS` | `900` | Longest recording |
| `TRUTHLABS_MAX_AUDIO_BYTES` | `26214400` | Largest upload (25 MB) |
| **Server** | | |
| `DOMAIN` | | Domain to serve over HTTPS (Docker only) |
| `COMPOSE_PROFILES` | | `https` turns HTTPS on, `local` starts Ollama and SearXNG, `https,local` does both (Docker only) |
| `PORT` | `8000` | Port on your machine (Docker only) |
| `TRUTHLABS_DATABASE_URL` | `/data/truthlabs.db` in Docker | SQLite database, as `sqlite+aiosqlite:///path` |

## API

Interactive documentation is at `/docs` on your server.

| Request | Purpose |
|---|---|
| `POST /v1/auth/signup` | Create an account. Returns a `token`. |
| `POST /v1/auth/signin` | Sign in. Returns a `token`. |
| `POST /v1/auth/signout` | End this session |
| `GET /v1/me` | Your email and what is left of your allowance |
| `POST /v1/checks/text` | Check a text |
| `POST /v1/checks/audio` | Check a recording |
| `POST /v1/transcribe` | Turn up to 30 seconds of sound into text. Send raw 16 kHz, mono, 16-bit little-endian samples. |
| `GET /v1/checks/{id}` | Progress and result of a check |
| `GET /v1/checks` | Your 20 most recent checks |
| `DELETE /v1/checks/{id}` | Delete a check for good, and stop it if it is running |
| `DELETE /v1/checks` | Delete all your checks |
| `POST /v1/me/delete` | Delete your account and all your checks. Needs your `password`. |
| `GET /health` | Whether the server is up. Needs no sign-in. |

**Sign in**

```bash
curl http://localhost:8000/v1/auth/signin \
  -H "Content-Type: application/json" \
  -d '{"email": "ada@example.com", "password": "your password"}'
```

**Check a text,** with the token from the first reply:

```bash
curl http://localhost:8000/v1/checks/text \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"text": "The Great Wall of China is visible from the Moon."}'
```

**Or a recording.** MP3, M4A, WAV, OGG, FLAC and WebM all work:

```bash
curl http://localhost:8000/v1/checks/audio \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@interview.mp3"
```

**Get the result.** A check can take a few minutes, so both requests answer at once with an `id`. Ask
for it every second or two until `status` is `done` or `failed`:

```bash
curl http://localhost:8000/v1/checks/$ID -H "Authorization: Bearer $TOKEN"
```

<details>
<summary><b>Example result</b> (sample data)</summary>

<br>

```json
{
  "id": "d0572221a6804a378c78aae8991393d3",
  "kind": "text",
  "status": "done",
  "filename": null,
  "text": "The Great Wall of China is visible from the Moon.",
  "claims": [
    {
      "text": "The Great Wall of China is visible from the Moon.",
      "quote": "The Great Wall of China is visible from the Moon.",
      "status": "done",
      "verdict": "refuted",
      "explanation": "The wall is far too narrow to make out from the Moon [1].",
      "sources": [
        {
          "id": 1,
          "url": "https://space.example/great-wall",
          "title": "Seeing the wall",
          "quotes": ["It cannot be seen from the Moon without aid."],
          "stance": "contradicts"
        }
      ]
    }
  ],
  "omitted_claims": 0,
  "error": null,
  "created_at": "2026-12-22T22:19:04Z",
  "completed_at": "2026-12-22T22:19:51Z"
}
```

- `status` goes through `queued`, `transcribing` (recordings only), `finding_claims` and `verifying`.
  Claims fill in one by one while it is `verifying`.
- `quote` is the passage of your text that makes the claim, or `null` if it could not be matched.
- `[1]` in an explanation refers to the source with that `id`.

</details>

<details>
<summary><b>Errors</b></summary>

<br>

Errors have a `detail` that says what went wrong.

| Code | Meaning |
|---|---|
| `401` | Not signed in, or a wrong email or password |
| `403` | This server is closed to new accounts, or the password to delete an account is wrong |
| `404` | No such check, or it belongs to someone else |
| `409` | That email already has an account |
| `413` | The text or file is too large |
| `422` | The input is not valid, or the file is not readable audio |
| `429` | Limit reached. `Retry-After` says how many seconds to wait. |

A check that fails because of the server or the AI service does not count towards the allowance.

</details>

## Look after your server

Run these in the `backend` folder.

**Add someone, or reset a password.** It asks for the new password, and signs that person out
everywhere:

```bash
docker compose exec api python -m truthlabs.users ada@example.com
```

**Delete someone** and all their checks. It asks you to confirm:

```bash
docker compose exec api python -m truthlabs.users ada@example.com --delete
```

**Update to the latest version.** Checks that are running at that moment fail and can be run again:

```bash
git pull && docker compose up -d --build
```

**Read the logs:**

```bash
docker compose logs -f api
```

**Back up** accounts and checks to `truthlabs-backup.db`. The server can stay on. People you delete later
are still in older backups, so delete those too:

```bash
docker compose exec -T api sh -c "python -m sqlite3 /data/truthlabs.db \"VACUUM INTO '/tmp/backup.db'\" && cat /tmp/backup.db && rm /tmp/backup.db" > truthlabs-backup.db
```

<details>
<summary><b>Restore a backup</b></summary>

<br>

This replaces everything in the current database.

```bash
docker compose stop api
```

```bash
docker compose run --rm -T api sh -c "rm -f /data/truthlabs.db* && cat > /data/truthlabs.db" < truthlabs-backup.db
```

```bash
docker compose start api
```

On Windows, run the backup and restore commands in WSL or Git Bash. PowerShell damages the file.

</details>

<details>
<summary><b>Remove it</b></summary>

<br>

This stops the server and keeps your data:

```bash
docker compose --profile https down
```

Add `--volumes` to delete the database, the speech model and the certificates as well. That cannot be
undone.

</details>

## Troubleshooting

| What you see | What to do |
|---|---|
| **Can't reach TruthLabs** | See if it is running with `docker compose ps`, and check the address under **Server** on the sign-in screen. |
| **Fact-checking is not set up correctly on the server** | The API key is missing or wrong. Fix `ANTHROPIC_API_KEY` in `.env`, then run `docker compose up -d`. With a local model, check that `docker compose exec ollama ollama list` shows it. |
| **Web search is unavailable right now** | With a local model: public search engines may be turning your server away, often only for a while. See `docker compose logs search`. |
| **The fact-checker took too long** | The local model is too slow for this machine. Use a smaller one, or one that does not reason first. |
| **Speech recognition is not set up correctly on the server** | The speech model could not be loaded. The server needs to reach `huggingface.co` and its download servers once. The logs have the details. |
| **The container restarts during a recording** | It probably ran out of memory. Try `TRUTHLABS_WHISPER_MODEL=base`. |
| **No certificate** | The domain must point at this server, with ports 80 and 443 open. See `docker compose logs https`. |
| **Port is already in use** | Set `PORT` to another number, and use that address in the extension. |

## Know before you rely on it

- Email addresses are not verified, and people cannot reset their own password. With sign-ups open,
  someone can create several accounts to get a larger allowance.
- Recordings and live listening take turns in speech recognition. A long recording can hold up live text
  for a few minutes, and on 4 CPU cores about two people can listen at the same time.
- Run one copy of the server. Checks run inside it, and a second copy sharing the same database would
  mark the first one's running checks as failed.

## Develop

```
backend/truthlabs/    FastAPI server
  factcheck.py        finds and judges claims
  claude.py           Claude and its web search
  local.py            local models and SearXNG
  pages.py            opens web pages, and only public ones
  transcribe.py       speech recognition
  checks.py           check endpoints and background work
  auth.py             accounts and sessions
  ratelimit.py        limits
extension/            Chrome extension, plain JavaScript with no build step
backend/evals/        statements with known answers, to measure verdicts
scripts/              publishing the extension
```

Run the tests and the linter in the `backend` folder:

```bash
uv run pytest
```

```bash
uv run ruff check .
```

The tests never call the real Claude API. To see real verdicts on statements with known answers,
which costs money if you use Claude:

```bash
uv run --env-file .env python scripts/live_check.py
```

### Test it end to end

This checks a known fact ("The Eiffel Tower is in Paris") and a known lie ("... in Berlin") the way a
person does: in the extension, in a real browser. The server must be running with a real model:

```bash
uv run --group e2e playwright install chromium
```

```bash
uv run --group e2e pytest e2e
```

On GitHub it runs on every push, with a small local model and real web search, so it needs no API key.

### Measure the verdicts

`backend/evals/statements.jsonl` holds 80 statements with known answers: numbers, dates, quotes, outdated
facts, half-truths, myths, things nobody can know, other languages and attempts to trick the AI. Use it to
compare models, or to see whether a change helps. Start with a few, which also shows what all of them
would cost:

```bash
uv run --env-file .env python -m evals.run --sample 8
```

```bash
uv run --env-file .env python -m evals.run
```

Each verdict counts as **right**, **wrong** (it misleads) or **unsure** ("unverified", although there is
an answer). Wrong ones matter most. Failed requests are not counted. Results are saved in
`backend/evals/results`. To see what changed between two runs:

```bash
uv run python -m evals.run --show evals/results/NEW.jsonl --compare evals/results/OLD.jsonl
```

To compare settings with a small local model on GitHub's machines, without an API key, list them in
`backend/evals/variants.json` and push. The report is in the log of the **Measure verdicts** action.

This measures research and judging. It does not test how well claims are picked out of a longer text, or
speech recognition.

`backend/tests/fake_claude.py` stands in for the Claude API. The file explains how to run the whole
app against it without a key.

[docs/verification-plan.md](docs/verification-plan.md) describes the workflow that checks claims with several
agents, and what the measurements say about it.

To release the extension on the Chrome Web Store, follow [docs/publishing.md](docs/publishing.md).
