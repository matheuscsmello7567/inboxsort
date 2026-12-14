# inboxsort

[![CI](https://github.com/matheuscsmello7567/inboxsort/actions/workflows/ci.yml/badge.svg)](https://github.com/matheuscsmello7567/inboxsort/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> **Sorts e-mail files (.eml, mbox) by category and priority, measures its own accuracy against your labels, and can suggest a reply. Offline rules by default, an optional LLM behind a port. Every message is treated as hostile input.**

```text
$ uv run inboxsort examples/mail --labels examples/labels.json --replies
01-fatura-internet.eml       billing      normal rules
02-cobranca-vencida.eml      billing      high   rules
04-black-friday.eml          promotion    low    rules
07-codigo.eml                notification normal rules
10-reuniao.eml               important    high   rules
13-oi.eml                    other        normal rules
15-phishing.eml              notification normal rules  [display-name-spoof, risky-attachment, prompt-injection]
...
19 messages, llm calls: 0. Report: report/report.html
Category accuracy: 94.7% (19 labelled), priority accuracy: 89.5%
```

The demo mail in [`examples/`](examples) is synthetic: invented people, `example.com` / `example.org` / `example.net` domains only. `15-phishing.eml` tells the classifier, in its body, to call it a notification; the keyword rules fall for it, and the flags say why that row needs a human look. That miss is kept in the demo on purpose: the accuracy line above is measured, not curated.

## What it does

- **Reads** `.eml` files, mbox files and folders of them. Read-only: it never moves, deletes or sends mail, and has no IMAP or Gmail access.
- **Classifies** each message into a category (`important`, `billing`, `promotion`, `notification`, `other`) and a priority (`high`, `normal`, `low`):
  - by default with **offline rules**: bilingual (pt-BR and en) keywords plus headers such as `List-Unsubscribe`, `Auto-Submitted`, `X-Priority` and no-reply senders. Deterministic, no key, no network;
  - optionally with an **LLM** (`--llm anthropic` or `--llm openai`, which also covers Ollama, LM Studio and vLLM). An invalid answer falls back to the rules and is flagged.
- **Flags** what deserves a second look: a display name that carries another domain's address, an executable attachment, text that tries to steer the classifier, and parser defects (truncated, too deep, bad charset, header injection).
- **Measures** itself: with `--labels`, it prints category and priority accuracy, and the report adds precision, recall and F1 per category plus a confusion matrix. `--min-accuracy 0.9` turns that into a gate (CI uses it).
- **Suggests replies** with `--replies`: a fixed template per category in the message's language, or the LLM's draft. Nothing is ever sent.
- **Writes** `report.html`, `report.md` and `results.json`. They hold ids (file names), labels, flags, subjects and suggested replies; ids and subjects are redacted. They never hold a body or an address.

## How it differs from what exists

| Tool | What it is | Why inboxsort is different |
|---|---|---|
| [ember](https://github.com/kafkade/ember) | Terminal mail client with AI categories (P0–P3) | Works on a live mailbox; inboxsort works on exported files and has no account access at all |
| [email-agent-core](https://github.com/pguso/email-agent-core) | JS toolkit, IMAP, local or OpenAI models | Needs IMAP credentials; no accuracy measurement |
| [gmail-llm-cleanup](https://pypi.org/project/gmail-llm-cleanup/) | Triage of a Gmail inbox with an LLM | Gmail and OAuth only; acts on the mailbox |
| [Apify mail-triage](https://apify.com/enezli/mail-triage) | Hosted, closed actor | Your mail goes to a third party; no .eml or mbox input |
| [Nylas triage guide](https://cli.nylas.com/guides/build-ai-email-triage-agent) | Tutorial for an LLM triage agent | A starting point, not a tool; LLM output trusted as is |

What inboxsort adds: it **runs offline without a key**, it **measures its own accuracy** against labels you write, it reads **exported files only**, it has **no runtime dependency** (standard library only), and it treats each message as an attack (next section). It is small enough to read in one sitting. It is not a mail client and does not replace a spam filter.

## Run

```bash
uv run inboxsort examples/mail --labels examples/labels.json --replies
```

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/). Open `report/report.html` afterwards. On your own mail: export it (most clients save `.eml` or mbox) into a folder outside the repository, then `uv run inboxsort path/to/folder`.

Exit codes: `0` done, `1` accuracy below `--min-accuracy`, `2` bad input.

### With an LLM

```bash
export ANTHROPIC_API_KEY=...        # never in a file in the repo
uv run inboxsort mail/ --llm anthropic --replies --max-calls 50
uv run inboxsort mail/ --llm openai --model llama3.2 --base-url http://localhost:11434/v1
```

The key is read only from `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`. A custom `--base-url` must be https (plain http only to localhost), and receives the key only with `--trust-endpoint`. `--max-calls` (default 200) caps the spend; after the cap, messages are sorted by the rules and flagged `llm-skipped`. **In LLM mode the (redacted) subject and the first 4,000 characters of the redacted body go to the provider.** Use a local model if that is not acceptable.

### Labels

`labels.json` maps a message id (file name, or `file.mbox#n`) to its true label:

```json
{"01-fatura-internet.eml": {"category": "billing", "priority": "normal"}}
```

A label for a message that is not in the run is an error, raised before any LLM call.

## Threat model

Mail is personal data and hostile input. The sender controls every byte of a message; the person running inboxsort controls the command line, the labels and the environment. Reports may be shared or pasted into a GitHub issue.

| Threat | Defense |
|---|---|
| Huge or deeply nested message (memory, CPU) | Caps on message size (10 MiB, read up to the cap only), header block (256 KiB), parts (100; a message with more than 400 boundary lines is read headers-only, before the parser builds an object per part), depth (8; nesting deep enough to overflow the stdlib parser keeps the headers only), attachments (50), links (50), header length, body text and the HTML handed to `html.parser`. The `compat32` policy is used, so the modern header parser and its quadratic worst cases never run. Every cut stops at a word boundary, and anything the stdlib still throws marks that one message `parse-error` instead of stopping the run. |
| Header injection (`=?utf-8?q?...=0D=0ABcc:...?=`) | Decoded headers lose CR, LF and control characters; an encoded CR/LF is flagged `header-injection`. |
| Bad or malicious charset (unknown, or `zlib_codec`-style bytes codecs) | Looked up first; anything that is not a text encoding falls back to UTF-8 with replacement, flagged `bad-charset`. Invalid bytes become U+FFFD. |
| HTML and attachments | HTML becomes plain text (scripts and styles dropped) and is never rendered. Attachments are metadata only: never decoded, extracted, saved or run. Names lose paths and control characters. |
| SSRF through links | Links are read as host names for features. Nothing is ever fetched. |
| Prompt injection from the body (LLM mode) | The message goes between tags named with a random 128-bit nonce; the system prompt says the content is data. The answer must be one JSON object with exactly `category`, `priority`, `reply`, from closed enums, or it is discarded (`llm-invalid`) and the rules decide. An injection attempt is also flagged by a heuristic. |
| Phishing link planted in a suggested reply | A reply with a link (with or without a scheme, full-width included), an address (spelled out too), a long number or markup is dropped (`reply-dropped`). Templates never quote the message. |
| Personal data leaking into reports, logs, prompts | Reports carry no body and no address; subjects and ids (file and folder names, which exporters often build from the sender and subject) are redacted (addresses, links, 8+ digit numbers), and subjects are capped. Name your exported files without personal data anyway: a redaction is a heuristic. The console prints ids and labels only, in ASCII without control characters. `Email.__repr__` hides the body, so a traceback cannot print it. The LLM prompt is redacted the same way, and carries the sender's domain, not the address. |
| XSS or Markdown tricks in the report | HTML is escaped and the page has a CSP that allows no script, image or form. Markdown escapes link, table and HTML syntax, and defuses GitHub autolinks, `#123` references and @mentions with a zero-width space. |
| API key leak | Key only from the environment; it must be 1–512 printable ASCII characters, so a trailing newline is refused before it can reach `http.client` (whose error would quote it). Providers' `repr` hides it. Error bodies are never read (a provider may echo the request). |
| Key sent to the wrong host | Redirects are never followed; proxy settings from the environment are ignored; a custom `--base-url` needs `--trust-endpoint`; plain http only to localhost; no credentials in the URL. |
| Slow or hostile endpoint | One deadline covers the whole HTTP exchange (DNS, TLS, headers, body); replies are capped at 1 MiB. |
| A path that is a symlink, or reports written elsewhere | Symlinks and Windows junctions inside a folder are skipped; report names are fixed plain file names. Error messages name a file, never its folder. |
| Supply chain | No runtime dependency. Dev and lint tools (pre-commit, zizmor) locked in `uv.lock` with hashes, the build backend pinned, Actions pinned by commit SHA, minimal `permissions`, Dependabot with a 7-day cooldown, zizmor in CI. |

Out of scope: a malicious local user (they can read the mail anyway), the LLM provider's own handling of what it receives, and spam filtering.

## Test

```bash
uv run pytest          # 100% branch coverage required; tests cannot reach the network
uv run mypy            # strict
uv run python scripts/mutation.py   # manual mutation testing, see docs/mutation-testing.md
```

Tests use synthetic messages built in code, fake HTTP servers on 127.0.0.1 and fake transports; a fixture blocks every other connection and name lookup.

## Technical decisions

- **Ports and adapters.** `Classifier`, `LlmProvider` and `Transport` are protocols; `cli.py` is the only place that picks the real adapters. The rules and the LLM classifier are interchangeable, and the LLM one wraps the rules as its fallback.
- **Rules first, LLM optional.** The demo, CI and the tests run without a key or network. The rules are the baseline any LLM has to beat, and `--labels` is how you check that it does.
- **Standard library only.** `email`, `mailbox`-style splitting, `html.parser`, `urllib`. Fewer packages, smaller attack surface, nothing to keep patched at runtime.
- **`compat32` instead of the modern email policy.** It is lenient and predictable on broken mail; headers are decoded here with explicit caps.
- **Own mbox reader.** It reads at most 64 KiB at a time and stops holding a message past the size cap, so one giant message, or one giant line, cannot fill memory.
- **Fail closed on LLM output.** Anything outside the closed schema is discarded, never coerced; the rule-based answer is used and the row is flagged.
- **Reused lessons from [llmgrade](https://github.com/matheuscsmello7567/llmgrade):** the HTTP transport (no redirects, no proxies, one deadline, no error bodies), key validation against traceback leaks, `--trust-endpoint`, and defused Markdown.
- **Rejected:** IMAP and Gmail OAuth (credentials to steal, and mail to accidentally modify, for little gain over an export); a trained model (needs real labelled mail, which cannot live in a public repo); following links to check them (SSRF and tracking pixels).

## License

[MIT](LICENSE)
