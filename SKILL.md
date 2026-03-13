---
name: tavily-rotator-skill
description: Call Tavily Search API with automatic multi-API-key rotation (round-robin) and basic retry/backoff on 429/5xx/network errors. Use when you need to run web search via Tavily from the CLI, debug Tavily requests (dry-run), or format Tavily results as JSON or Markdown.
---

## Usage

Run via the executable entrypoint in this skill directory:

```bash
cd /root/.openclaw/workspace/tavily-rotator-skill
./tavily --query "OpenAI o3 vs gpt-5" --max-results 5 --search-depth basic --include-answer true --include-raw-content false
```

Markdown output:

```bash
./tavily --query "vector database" --format md
```

Dry-run (do not send the request; print the JSON payload that *would* be sent):

```bash
./tavily --query "test" --dry-run
```

## Configure API keys (do NOT commit keys)

The script loads keys in this order:

1) `~/.config/tavily-rotator-skill/keys.json`
2) `TAVILY_API_KEYS` environment variable (comma-separated, optional override)

### Option A: Environment variable

```bash
export TAVILY_API_KEYS='tvly-xxx,tvly-yyy,tvly-zzz'
```

### Option B: keys.json

Create:

- Path: `~/.config/tavily-rotator-skill/keys.json`
- Format (recommended):

```json
{
  "api_keys": ["tvly-xxx", "tvly-yyy"]
}
```

Also accepted (bare list):

```json
["tvly-xxx", "tvly-yyy"]
```

## Key rotation + state

- State file: `~/.cache/tavily-rotator-skill/state.json`
- It stores `last_index` and is used for round-robin selection.
- On each attempt (including failures), the script advances to the next key so it doesn't get stuck on a bad key.

## Retry / failure behavior

- Tries up to `N` attempts where `N = number of keys`.
- Automatically switches to the next key on:
  - HTTP 429 (rate limit) → exponential backoff 1s, 2s, 4s ...
  - HTTP 5xx
  - network errors (timeouts, DNS, TLS, connection reset)

## Common errors

- **No API keys found**
  - Set `TAVILY_API_KEYS` or create `~/.config/tavily-rotator-skill/keys.json`.
  - Note: `--dry-run` works without keys.

- **HTTP 401/403** (auth)
  - Your key is invalid/expired or the account lacks access.
  - Remove the bad key from your key list.

- **HTTP 429** (rate limit)
  - The script will backoff and rotate keys.
  - If it still fails, you may be out of quota on all keys.

- **Network error**
  - Check connectivity and DNS. The script will try other keys but cannot fix network outages.
