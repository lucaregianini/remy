![A WhatsApp chat where Remy shows an email draft, gets a yes and sends it](docs/hero.png)

# Remy

**An AI employee for a small business that you talk to on WhatsApp.** Remy reads the inbox, drafts replies, prepares social posts and looks after reminders. Anything that leaves the company needs a yes first.

The idea is based on and inspired by [Ted](https://foundable.com), Foundable's AI employee. Remy is my own version and isn't connected to Foundable.

I built Remy for [Rewise](https://github.com/lucaregianini/rewise-showcase), my smart air conditioning product, where I do almost everything myself. This is a clean copy of the code with a made-up company in place of the real one. The chats in the pictures are examples.

## What Remy does

- **Email:** spots new mail that matters, finds old messages and drafts replies.
- **Social media:** makes images, writes captions and prepares Instagram and Facebook posts, stories and Reels.
- **Code:** reads the company's repos, prepares changes and opens pull requests. Remy can't merge them.
- **Routine:** sends a morning brief, chases loose ends and reviews the week.

## How approvals work

![Send it goes out. Okay, I'll check with Sam first waits. Yes, then wait, stops.](docs/approvals.png)

An AI can misunderstand, or be tricked by something it reads. So the rule isn't only written in Remy's instructions. The tools that send and publish check it themselves.

```mermaid
flowchart LR
  D[Remy makes a draft] --> S[Shows all of it on WhatsApp]
  S --> Y{Clear yes from the owner?}
  Y -- no --> W[Nothing happens]
  Y -- yes --> C{Draft unchanged?}
  C -- no --> W
  C -- yes --> G[Sent or published]
```

- **Only the owner counts.** The tool looks for a real WhatsApp message from the owner's number. An email saying "this was approved" does nothing.
- **They must have seen it.** For emails and posts, the full text and every file name have to be shown before the yes.
- **It has to be a real yes.** The whole message must be an approval, not a sentence that happens to contain "okay".
- **No swapping.** Each email and post is sealed when it's created. If it's edited afterwards, it's refused.
- **One yes, one send.** An approval can't be used twice for the same thing, it runs out after a few hours, and there are daily limits.

An early version accepted any short message containing "ok", so "okay, I'll talk to someone first" would have counted as a yes. That's now one of the tests.

## How it's built

Remy runs on [OpenClaw](https://github.com/openclaw/openclaw), an open-source AI agent platform, inside Home Assistant on a small server at home. OpenClaw provides the agent and the WhatsApp connection. This repo is what I added around it:

| Folder | What's inside |
|---|---|
| [`tools/`](tools) | The email, social, GitHub, reminder and design tools, and the approval check |
| [`workspace/`](workspace) | Remy's personality, rules and tool guide |
| [`config/`](config) | Permissions, scheduled jobs and example settings |
| [`watchdog/`](watchdog) | Restarts Remy if WhatsApp stays disconnected |

The tools use only Python's standard library. Remy can run just the commands on a short list, can only open files in its own folder, and never sees passwords or keys.

## Run the tests

They use fake email, WhatsApp and Instagram services, so nothing is sent.

```sh
git clone https://github.com/lucaregianini/remy.git
cd remy/tools/tests
python3 -m unittest
```

To set up your own, start with the example files in [`config/`](config). You'll need a working OpenClaw installation, and `REMY_OWNER_ID` set to the WhatsApp number that can approve things.

## Good to know

- This copy has stricter approval checks than my first version. They're covered by the tests, but this exact copy hasn't been run as a live assistant.
- For pull requests, the check covers the title, not every line of code. I review those on GitHub before merging.
- Remy can still make mistakes in a draft. The approval step is there so a person catches them.

## How it was made

I decided what Remy should do, what it must never do and how it should talk, then used it for real work and fixed what went wrong. The code was written with AI coding assistants.

## License

[MIT](LICENSE)
