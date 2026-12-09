# rsquick

An opinionated [Copier](https://copier.readthedocs.io/) template for small Rust
projects. Generated projects are Cargo workspaces with one crate under
`crates/`, using the mise, prek, release-plz, and GitHub Actions setup from
[bibx](https://github.com/binado/bibx).

## Create a project

```console
copier copy gh:binado/rsquick <dir>
```

Rendering runs `cargo generate-lockfile`, which Copier treats as an untrusted
task, so pass `--trust`. Rust and Cargo must be on `PATH`.

```console
copier copy --trust gh:binado/rsquick <dir>
```

The same command pinned to the Copier release this template is tested with:

```console
uvx copier@9.19.1 copy --trust gh:binado/rsquick <dir>
```

The questionnaire asks for the repository name, crate name, description,
author name and email, GitHub user, license, MSRV, and whether the crate is a
binary CLI, a library, or both. Defaults follow this organization: GitHub user
`binado`, the MIT license, Rust 1.88, and a binary CLI. When the destination
is not already inside a git work tree, the template runs `git init -b main`.

Copier selects the newest release tag by default. This template therefore uses
PEP 440-compatible tags such as `v1.0.0`.

## Update a generated project

From the generated project directory:

```console
copier update --trust
```

Pinned:

```console
uvx copier@9.19.1 update --trust
```

Review the changes, run `mise run ci`, and commit the template updates together
with the refreshed `Cargo.lock`.

## Develop the template

```console
just setup
just check
```

`just test` renders a CLI, a library, and a crate that is both, then runs
`cargo build`, `cargo test`, `cargo clippy -- -D warnings`, `cargo fmt --check`,
and the prek hooks. Those commands also run on each variant's MSRV toolchain
(Rust 1.85.0 and 1.88.0, plus stable) with rustfmt and clippy installed.
