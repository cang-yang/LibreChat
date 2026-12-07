# Codex Proxy image error compatibility

The upstream v2.1.26 image turns an explicit `moderation_blocked` result into an
unexplained 502. This temporary layer returns its safe error code as HTTP 400
instead. It does not change requests to the image provider or retry a block.

Build from upstream commit `2f1cde0cdfe67131e107ac95de6f847f3c265718`. Apply
`git apply --unidiff-zero /path/to/moderation.patch`, run `npm ci` from the source root, then run
`npx vitest run tests/e2e/images.test.ts` and `npx tsc --noEmit`. In
`packages/electron`, run `node electron/build.mjs` and use
`dist-electron/server.mjs` as `server-bundle.mjs` in the Docker build context
next to this Dockerfile. No separate proxy fork or service is required.

When upstream preserves the image error code, switch the Compose image back
to the upstream Lite image and remove this layer. The original image for a
rollback is the digest in `Dockerfile`. Keep the same config and data mounts.
