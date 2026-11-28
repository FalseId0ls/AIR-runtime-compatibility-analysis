# Arena Runtime Toolkit — repository migration

Experimental tools for inspecting, debugging, launching and packaging a locally recovered AIR/AVM2 game client. The project uses **Arena Guard** as a neutral project alias.

The source-only Git bundle has been prepared with seven separate development histories. The full history import into this repository is pending.

| Branch | Scope |
| --- | --- |
| `main` | Overview and historical notebook |
| `arena-atlas-debug` | Texture atlas, asset loading and local diagnostics |
| `arena-macos-launcher` | Swift launcher and isolated runtime profiles |
| `arena-ios-aot` | iOS AOT packaging, signing and Xcode diagnostics |
| `arena-mobile-login-pvp` | Mobile SWF packaging and compatibility experiments |
| `fix/arena-girder-rotation-angle-1069` | Client-side patching and UI diagnostics |
| `test/forking-example` | Original test branch |

## Migration requirements

- Retain original commit ancestry, authors and dates from the sanitized bundle; rewritten text changes commit IDs.
- Use neutral aliases in documentation and comments while retaining executable identifiers necessary for compatibility.
- Import only source files; exclude account-bearing builds, session material, signing credentials and private logs.
- Review workflows before enabling or running them. Use only authorized local test environments.
- The separate PR exports describe another repository and are not represented as merged commits here.
- Live multiplayer, native deployment and production compatibility have not been established.
