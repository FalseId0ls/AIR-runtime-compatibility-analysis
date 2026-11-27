# Arena Runtime Toolkit

Experimental tools for inspecting, debugging, launching and packaging a locally recovered AIR/AVM2 game client. The project uses **ArenaGuard** (Arena Guard) as a neutral project alias.

The original development lines are retained separately instead of combining independent experiments. Main contains the historical notebook; the working implementations are on the branches below.

| Branch | Scope |
| --- | --- |
| `main` | Overview and historical notebook |
| `arena-atlas-debug` | Texture atlas, asset loading and local diagnostics |
| `arena-macos-launcher` | Swift launcher and isolated runtime profiles |
| `arena-ios-aot` | iOS AOT packaging, signing and Xcode diagnostics |
| `arena-mobile-login-pvp` | Mobile SWF packaging and compatibility experiments |
| `fix/arena-girder-rotation-angle-1069` | Client-side patching and UI diagnostics |
| `test/forking-example` | Original test branch |

## Notes on the migration

- The original commit ancestry, authors and dates are retained; commit IDs have changed because text and branch names were rewritten.
- Documentation uses neutral aliases, including illustrative names for local recovery folders, filenames and signing identifiers. Use the actual values from your authorized local recovery when invoking scripts. Executable compatibility selectors, upstream package namespaces, routes and required runtime filenames may retain upstream identifiers intentionally. Do not rename those upstream resources merely to match documentation examples.
- For private repositories, clone and check out the relevant branch instead of relying on unauthenticated raw download links in historical documentation.
- The experiments are not evidence of successful live multiplayer, iOS deployment or production compatibility. Use only your own authorized test environment.
- Never publish account-bearing builds, session material, signing credentials or private logs. The source archive itself warns that prebuilt SWFs and CI artifacts may contain account credentials. Review all content before enabling Actions or publishing.
- The separate PR exports describe another repository, not this repository. They are not represented as merged commits here.

This source-only import excludes prebuilt SWF and ZIP artifacts throughout history. The mobile packaging branch requires a locally supplied, authorized input before its original workflow can run.
