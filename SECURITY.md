# Security policy

## Supported versions

PDF Studio is a development preview. Only the latest release receives fixes.

| Version | Supported |
| --- | --- |
| 0.1.1 | Yes |
| Older releases | No |

## Reporting a vulnerability

Please **do not open a public issue** for a security problem. A public issue
tells everyone about the flaw before a fix exists.

Send the report by email to **osdev.admin@gmail.com**, with the subject line
`[PDF Studio security]`. Include:

- what the problem is and which file or feature it affects;
- the version you tested, and your operating system;
- the steps to reproduce it, or a small PDF that triggers it;
- what an attacker could achieve.

You should get an acknowledgement within a few days. Please give the project a
reasonable window to publish a fix before disclosing it publicly.

If you have encrypted a report for yourself, that is fine, but the project
cannot open an encrypted attachment without the key; please send it in plain
text or as a signed message.

## What counts as a security problem

- A crafted PDF that makes PDF Studio execute code, read files outside the
  document, or write outside the intended output.
- A path traversal in the import, export or recovery paths.
- A leak of a document's content, a password or a recovery file to a place the
  user did not intend.
- A weakness in the protection feature that lets a protected copy be opened
  without the password.

## What is out of scope

- The application is not a sandbox for hostile PDFs. It relies on PyMuPDF and
  Qt to parse untrusted input, and a parser crash or an out-of-bounds read in
  one of those libraries is upstream's problem unless PDF Studio mishandles the
  result.
- The visual signature feature is not a cryptographic signature, and its
  limitations are documented in the README.
- Password-protected copies are a deterrent, not encryption at rest; the
  security of the file depends on the user's own storage.
- Social engineering, or a compromised operating system.
- Denial of service through a legitimately huge document.

## Data handling

PDF Studio is local-first. It has no account system, no telemetry, and no
document-upload path. Recents store only paths, names, timestamps and page
counts; recovery copies are local temporary files that expire after seven days.
The Privacy Notice in `docs/PRIVACY.md` has the detail.
