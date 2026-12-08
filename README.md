# DebateOS
Open index.html directly to use the practice desk. The seeded invitational is editable. Switch to Judge to submit its first ballot. Practice changes stay in this browser.

## Shared tournament server
Install Python 3.9 or newer. Extract this folder, open a terminal in it, and run:

    python server.py

On Windows you can use py server.py. Visit http://localhost:8000 and select Account, then Create account. The server starts with an empty shared workspace. Each teammate and judge needs a separate account. Use separate browser profiles to test multiple accounts on one computer.

Create an event. Each team registers once under its team code, and each judge registers under their name. Pairing requires an even number of teams and one judge per room. The organizer pairs one round at a time in round-robin order. Finish all ballots before pairing again. Judges use the Judge workspace to enter a decision. Standings reflect submitted ballots. Broadcasts appear in other signed-in desks on a ten-second refresh.

For access from other computers, host the Python process on a server with persistent storage and an HTTPS reverse proxy. HOST controls the bind address (defaults to loopback), PORT the port, DEBATE_DB the SQLite path, and HTTPS_ONLY=1 enables secure cookies. Back up the SQLite database while the service is stopped. This package has no hosted instance, email recovery, elimination brackets or manual pairing overrides.

## Preparation
Save evidence with citations, build contention outlines, and save speech-by-speech flows. Save flow edits before closing the editor. Cases start private and can be published to signed-in accounts or returned to draft. Event formats include Public Forum, Lincoln-Douglas and Policy. The timer keeps counting when navigating between tools in the same tab. Reloading resets it.
