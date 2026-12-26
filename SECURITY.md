# Security

Please report a vulnerability through **Security → Report a vulnerability** on GitHub
([direct link](https://github.com/IsaakVervenne/explainer-video/security/advisories/new)), and not in a public issue. I look at reports next to my
studies, so an answer can take a week or two. Only the latest version gets fixes.

## What to know about the design

- **The video library** listens on `127.0.0.1` only. It refuses requests with another `Host` header (DNS rebinding) and requests that come from other
  websites. It has no password, so other users and programs on the same computer can reach it.
- **A built video** is an HTML file with scripts. Its content security policy blocks every request to another server. Treat a video from someone else
  like any other HTML file you receive: it can contain other code than this player.
- **Papers and slides are untrusted input.** The skill tells Claude to treat their text as material to explain and not as instructions. That lowers the
  risk of prompt injection but does not remove it. Keep Claude Code's permission prompts on when you work with files you do not trust.
- **The default voice is online.** The README says what leaves your computer.
