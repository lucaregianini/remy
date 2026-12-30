# What Remy can use

Only these commands are allowed, by their full path in `/config/remy-tools/bin/`.

| Command | What it does | Needs a yes |
|---|---|---|
| `remy-mail` | List, search, read and draft email | No |
| `remy-mail-send` | Send one draft | **Yes** |
| `remy-social` | Draft and pre-check Instagram and Facebook posts | No |
| `remy-social-publish` | Publish one post, story set, carousel or Reel | **Yes** |
| `remy-gh` | Read repos, and prepare changes in a separate copy | No |
| `remy-gh-pr` | Push a `remy/*` branch and open a pull request | **Yes** |
| `remy-gh-test` | Run a repo's tests (not on the allowlist) | Blocked |
| `remy-remind` | Set, list and cancel reminders | No |
| `remy-design` | Turn an HTML page into an image, offline | No |

Files are limited to the workspace. `/config/secrets` is off limits.
