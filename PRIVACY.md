# TruthLabs privacy policy

Last updated: 23 December 2026

This policy covers the TruthLabs Chrome extension and the TruthLabs server it connects to.

**In short:** the extension sends what you check to the server you choose. That server usually sends the
text to Anthropic, whose AI does the fact-checking, but it can also run an AI model of its own. There are no ads, no analytics and no tracking, and your
data is never sold.

## Who handles your data

You choose the server on the sign-in screen. Whoever runs it is responsible for the data on it:

- **You run it yourself:** the data stays with you, apart from what goes to the parties listed under
  [Who else receives data](#who-else-receives-data).
- **Someone else runs it,** such as your employer: ask them how they handle your data. They can see and
  change what is on their server, and may have a policy of their own.
- **The publisher of this extension runs it:** this whole policy applies to that server.

The publisher receives nothing from the extension unless you use a server the publisher runs.

## What the extension handles

| Data | When | Where it goes |
|---|---|---|
| Email address and password | When you sign in or create an account | To your server. The extension does not keep your password. |
| Text you check | When you choose **Fact-check** | To your server |
| Text you select on a page | Only when you right-click it and choose **Fact-check** | To your server. If you are signed out, it waits in Chrome until you sign in or close the browser. |
| Recordings and their file names | When you choose **Fact-check** | To your server |
| Sound of a tab | Only after you choose **Listen to a tab** and pick the tab in Chrome's window, until you stop, close the tab or close the panel | To your server, which sends back the text |

While it listens, the panel says so and Chrome marks the tab. The extension uses only the sound, not the
picture. The text of what was said stays in the open panel, and is gone when you close it or sign out. The
last minute of it goes to your server as text you check only when you choose **Check the last minute**.

The extension does not read the pages you visit or your browsing history.

In Chrome, on your device, it stores your email address, a sign-in token, the server address and the ID
of your last check. Signing out deletes all of these except the server address. Removing the extension
deletes everything.

Connections to a server use HTTPS, unless the server is on your own computer.

## What the server keeps

| Data | Why | How long |
|---|---|---|
| Email address | To identify your account | Until your account is deleted |
| Password, only as a hash | To check your sign-in | Until your account is deleted |
| Sign-in tokens, only as hashes | To keep you signed in | Until you sign out, or until they are cleared after expiring. They normally expire after 30 days. |
| Checked texts, transcripts, file names, results and times | To show you your results and recent checks | Until you delete them, or your account |
| Number of checks you made and seconds you listened | To apply the hourly limit | Until someone checks or listens in a later hour, or your account is deleted |
| IP address with a count of sign-ins and sign-ups | To stop password guessing and mass sign-ups | Until anyone signs in or signs up in a later period (15 minutes for sign-ins, a day for sign-ups) |
| IP address, time and requested address, in the server's log | To find faults and abuse | Depends on how the server is set up |

Recordings and the sound of tabs are transcribed on the server by software that runs there. They are not
sent to anyone else, and they are deleted after transcription. The server does not keep the text of what
it heard in a tab, unless you check it.

## Who else receives data

- **Anthropic,** if the server uses Claude, receives the text you check, or the transcript of your recording. It does not receive
  your recording, email address, password or IP address from the server. Anthropic normally deletes this
  data within 30 days, and does not use it to train its models unless the person who runs the server has
  agreed to that. See [Anthropic's data retention policy](https://privacy.claude.com/en/articles/7996866).
- **Web search** receives search queries about the claims in your text. A query can contain words from
  your text. With Claude, the queries go through Anthropic. Otherwise the server sends them to public
  search engines, which see the server's address, not yours.
- **The websites that the search finds** may be opened by the server, to read what they say. They see the
  server's address, not yours, and not what you are checking.
- **Another AI provider,** if the person who runs the server has set one up in place of Claude or a model
  of their own. Ask them.
- **The company that hosts the server,** if there is one, stores the server's data.

Data is otherwise shared only if the law requires it. When you open a source, you visit that website, and
its own privacy policy applies.

Do not check text or recordings, or listen to tabs, that you are not allowed to share with these parties.
That includes calls and meetings, where the other people may have to agree first.

## Limits on use

Your data is used only to fact-check what you submit, to run your account and to keep the server secure.
This use complies with the
[Chrome Web Store User Data Policy](https://developer.chrome.com/docs/webstore/program-policies/policies),
including the Limited Use requirements. In particular, the publisher does not:

- sell your data, or pass it to data brokers or advertisers
- use it for advertising, or to judge whether you qualify for credit
- read what you check, unless you ask for help with it, security requires it or the law requires it

## Seeing or deleting your data

You can see your 20 most recent checks in the extension, and delete any of them, all of them or your
whole account. Deleting removes the data from the server's database at once and for good. Copies can
remain in backups that the person who runs the server made earlier, and at Anthropic for the time given
above.

If you can't sign in, ask the person who runs your server to delete your account. You can also ask them
for a copy of your data or a correction. Depending on where you live, the law may give you a right to
these.

## Changes

Changes appear on this page with a new date. The page's
[history](https://github.com/KriszW/truthlabs/commits/main/PRIVACY.md) shows every earlier version.

## Contact

For questions about the extension or a server the publisher runs, use the contact address on the
extension's Chrome Web Store page. For any other server, contact the person who runs it.
