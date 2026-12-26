# Security

Please report a vulnerability through **Security → Report a vulnerability** on GitHub
([direct link](https://github.com/IsaakVervenne/study-explainer-video/security/advisories/new)), and not in a public issue. I look at reports next to my
studies, so an answer can take a week or two. Only the latest version gets fixes.

## What to know about the design

- **The video library** listens on `127.0.0.1` only. It refuses requests with another `Host` header (DNS rebinding) and requests that come from other
  websites, unless you click a link there yourself. Such a link can only show a video that the library already has; it cannot add a file. The library
  has no password, so other users and programs on the same computer can reach it.
- **A built video** is an HTML file with scripts. Its content security policy blocks every request to another server. Treat a video from someone else
  like any other HTML file you receive: it can contain other code than this player.
- **Someone else's video in the library.** The library lists every `explainer_*.html` in its folders and next to your own videos, and a video that you open
  there runs on the same origin as the library. A malicious one can read the titles, paths and transcripts of all your videos. The library sends the
  player's policy along, which blocks requests to other servers, but a script can still open a web address with that data in it. Do not put videos you do not
  trust in those folders.
- **Papers and slides are untrusted input.** The skill tells Claude to treat their text as material to explain and not as instructions. That lowers the
  risk of prompt injection but does not remove it. Keep Claude Code's permission prompts on when you work with files you do not trust.
- **The default voice is online.** The README says what leaves your computer.
