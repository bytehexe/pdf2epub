# pdf2epub

Fork of [overcuriousity/pdf2epub](https://github.com/overcuriousity/pdf2epub).
`origin` is the fork (bytehexe), `upstream` is the original.

## Keep "Changes in this fork" up to date

The section "Changes in this fork" at the top of `README.md` lists what differs
for users compared with the original.

- Update it in the same change whenever user-visible behaviour, options, output,
  installation or distribution changes.
- Remove an entry once upstream has the same change.
- Describe only what a user notices; leave out refactoring, tests and CI details.
- To check it against reality: `git fetch upstream && git diff upstream/main`.

## Development

Run the tests with `hatch test`. They stub out the marker-pdf conversion, so
they don't cover PDF parsing itself.
