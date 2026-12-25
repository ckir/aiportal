# Security policy

## Reporting a vulnerability

Please do not open a public issue. Report it privately on GitHub: the repository's **Security** tab,
then **Report a vulnerability**. If that button is missing, use the contact details on the maintainer's
profile, <https://github.com/ckir>.

Say what you found, how to reproduce it, and what someone could do with it. Please leave out other
people's data, and give us reasonable time for a fix before you publish anything.

This is a small project run in spare time: reports are taken seriously, but there is no guaranteed
response time and no bounty.

## Supported versions

Only the current state of the `main` branch is supported.

## What matters most here

- A reader's address, or anything else a request carries, reaching a log, a file or the database.
- A vote that is counted twice, or counted under an address the reader chose.
- The gateway's access key or the cookie secret being disclosed.
- Text written by a model running as code in a reader's browser.

Please test on your own copy, not on the public site, and do not flood it with requests.
