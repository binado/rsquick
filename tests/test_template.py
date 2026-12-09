from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import tomllib
from pathlib import Path
from typing import NamedTuple

import pytest
from copier import run_copy

ROOT = Path(__file__).parents[1]

# Toolchain names for the MSRV choices in copier.yml. Stable covers 1.100.
MSRV_TOOLCHAINS = {
    "1.85": "1.85.0",
    "1.88": "1.88.0",
    "1.100": "stable",
}


class Rendered(NamedTuple):
    destination: Path
    crate_kind: str
    rust_version: str
    license_id: str
    project_name: str
    crate_name: str


def run(
    *command: str,
    cwd: Path,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = None
    if extra_env is not None:
        env = os.environ.copy()
        env.update(extra_env)
    completed = subprocess.run(
        command,
        cwd=cwd,
        check=False,
        text=True,
        capture_output=True,
        env=env,
    )
    if completed.returncode != 0:
        rendered = " ".join(command)
        raise AssertionError(
            f"{rendered} failed with exit code {completed.returncode}\n"
            f"stdout:\n{completed.stdout}\n"
            f"stderr:\n{completed.stderr}"
        )
    return completed


def cargo(
    toolchain: str | None,
    *args: str,
    cwd: Path,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    command = ["cargo"]
    if toolchain is not None:
        command.append(f"+{toolchain}")
    command.extend(args)
    return run(*command, cwd=cwd, extra_env=extra_env)


def toolchains_for(rust_version: str) -> list[str | None]:
    pinned = MSRV_TOOLCHAINS[rust_version]
    if pinned == "stable":
        return [None]
    return [pinned, None]


def ensure_git_repo(destination: Path) -> None:
    if not (destination / ".git").exists():
        run("git", "init", cwd=destination)
    run("git", "config", "user.email", "test@example.com", cwd=destination)
    run("git", "config", "user.name", "Test Author", cwd=destination)
    head = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=destination,
        capture_output=True,
        text=True,
        check=False,
    )
    status = run("git", "status", "--porcelain", cwd=destination)
    if head.returncode != 0 or status.stdout.strip():
        run("git", "add", "--all", cwd=destination)
        run("git", "commit", "-m", "Initial commit", cwd=destination)


@pytest.fixture(
    scope="module",
    params=[
        ("cli", "MIT", "1.88", None),
        ("library", "Apache-2.0", "1.85", "sample_lib"),
        ("both", "MIT", "1.100", None),
    ],
    ids=["cli", "library", "both"],
)
def rendered_project(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Rendered:
    crate_kind, license_id, rust_version, crate_name_override = request.param
    project_name = f"sample-{crate_kind}"
    source = tmp_path_factory.mktemp(f"source-{crate_kind}")
    destination = tmp_path_factory.mktemp(project_name) / project_name
    shutil.copytree(
        ROOT,
        source,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(
            ".git",
            ".venv",
            ".pytest_cache",
            ".ruff_cache",
            ".ty_cache",
            "__pycache__",
            "target",
        ),
    )
    data = {
        "project_name": project_name,
        "description": f"A sample {crate_kind}.",
        "crate_kind": crate_kind,
        "author_name": "Test Author",
        "author_email": "test@example.com",
        "github_username": "example",
        "license": license_id,
        "rust_version": rust_version,
    }
    if crate_name_override is not None:
        data["crate_name"] = crate_name_override
    run_copy(
        src_path=str(source),
        dst_path=str(destination),
        data=data,
        defaults=True,
        unsafe=True,
    )
    crate_name = crate_name_override or project_name
    return Rendered(
        destination,
        crate_kind,
        rust_version,
        license_id,
        project_name,
        crate_name,
    )


def test_toml_strings_escape_freeform_answers(tmp_path: Path) -> None:
    description = 'A "small" Rust CLI.\\with\nnew lines\t\x01\x7f'
    author_name = 'Ann "A" Smith'
    author_email = 'a"b@example.com'
    github_username = 'octo"cat'
    project_name = "quoted-name"
    source = tmp_path / "source"
    destination = tmp_path / project_name
    shutil.copytree(
        ROOT,
        source,
        ignore=shutil.ignore_patterns(
            ".git",
            ".venv",
            ".pytest_cache",
            ".ruff_cache",
            ".ty_cache",
            "__pycache__",
            "target",
        ),
    )
    run_copy(
        src_path=str(source),
        dst_path=str(destination),
        data={
            "project_name": project_name,
            "description": description,
            "crate_kind": "library",
            "author_name": author_name,
            "author_email": author_email,
            "github_username": github_username,
            "license": "MIT",
            "rust_version": "1.88",
        },
        defaults=True,
        unsafe=True,
    )

    assert not (destination / "_toml").exists()
    workspace = tomllib.loads((destination / "Cargo.toml").read_text())
    crate = tomllib.loads(
        (destination / "crates" / project_name / "Cargo.toml").read_text()
    )
    assert workspace["workspace"]["package"]["authors"] == [
        f"{author_name} <{author_email}>"
    ]
    assert workspace["workspace"]["package"]["repository"] == (
        f"https://github.com/{github_username}/{project_name}"
    )
    assert crate["package"]["description"] == description
    rendered_workspace = (destination / "Cargo.toml").read_text()
    assert r"Ann \"A\" Smith" in rendered_workspace
    assert 'octo\\"cat' in rendered_workspace


def test_rendered_structure(rendered_project: Rendered) -> None:
    project = rendered_project
    destination = project.destination
    crate_dir = destination / "crates" / project.crate_name
    ident = project.crate_name.replace("-", "_")

    manifest = tomllib.loads((destination / "Cargo.toml").read_text())
    workspace = manifest["workspace"]
    metadata = workspace["package"]
    assert workspace["members"] == ["crates/*"]
    assert workspace["resolver"] == "3"
    assert "dependencies" not in workspace
    assert metadata["edition"] == "2024"
    assert metadata["rust-version"] == project.rust_version
    assert metadata["license"] == project.license_id
    assert metadata["version"] == "0.1.0"
    assert metadata["authors"] == ["Test Author <test@example.com>"]
    assert (
        metadata["repository"] == f"https://github.com/example/{project.project_name}"
    )
    assert manifest["profile"]["release"] == {"lto": "thin", "strip": True}
    assert manifest["workspace"]["lints"]["rust"] == {
        "unsafe_code": "forbid",
        "unused": {"level": "warn", "priority": -1},
    }
    assert manifest["workspace"]["lints"]["clippy"] == {
        "all": {"level": "warn", "priority": -1},
        "pedantic": {"level": "warn", "priority": -1},
    }

    crate_manifest = tomllib.loads((crate_dir / "Cargo.toml").read_text())
    assert crate_manifest["package"]["name"] == project.crate_name
    assert crate_manifest["package"]["description"] == f"A sample {project.crate_kind}."
    for field in (
        "version",
        "edition",
        "rust-version",
        "license",
        "repository",
        "authors",
    ):
        assert crate_manifest["package"][field] == {"workspace": True}
    assert crate_manifest["lints"] == {"workspace": True}
    if project.crate_kind == "library":
        assert "bin" not in crate_manifest
    else:
        assert crate_manifest["bin"] == [
            {"name": project.crate_name, "path": "src/main.rs"}
        ]

    assert (crate_dir / "src" / "main.rs").is_file() is (
        project.crate_kind != "library"
    )
    assert (crate_dir / "src" / "lib.rs").is_file() is (project.crate_kind != "cli")
    assert (crate_dir / "tests" / "cli.rs").is_file() is (
        project.crate_kind != "library"
    )
    assert not (destination / "justfile").exists()
    assert (destination / ".git").is_dir()
    branch = run("git", "branch", "--show-current", cwd=destination)
    assert branch.stdout.strip() == "main"
    assert (destination / "Cargo.lock").is_file()
    assert project.crate_name in (destination / "Cargo.lock").read_text()
    assert (destination / ".copier-answers.yml").is_file()

    if project.crate_kind == "both":
        main = (crate_dir / "src" / "main.rs").read_text()
        assert f"use {ident}::hello;" in main
    if project.crate_kind != "library":
        cli = (crate_dir / "tests" / "cli.rs").read_text()
        assert f'env!("CARGO_BIN_EXE_{project.crate_name}")' in cli

    license_text = (destination / "LICENSE").read_text()
    if project.license_id == "MIT":
        assert license_text.startswith("MIT License\n")
        assert "Copyright (c) Test Author\n" in license_text
    else:
        assert "Apache License" in license_text
        assert "Version 2.0, January 2004" in license_text
        assert "APPENDIX:" in license_text

    assert (destination / "CLAUDE.md").readlink() == Path("AGENTS.md")
    assert (crate_dir / "CLAUDE.md").readlink() == Path("AGENTS.md")
    assert (crate_dir / "LICENSE").readlink() == Path("../../LICENSE")
    assert (crate_dir / "LICENSE").resolve() == (destination / "LICENSE").resolve()

    agents = (destination / "AGENTS.md").read_text()
    assert f"Rust {project.rust_version}" in agents
    assert f"crates/{project.crate_name}/" in agents
    readme = (destination / "README.md").read_text()
    assert f"# {project.project_name}\n" in readme
    assert f"A sample {project.crate_kind}." in readme
    assert "copier update --trust" in readme

    prek = tomllib.loads((destination / "prek.toml").read_text())
    assert [hook["id"] for hook in prek["repos"][0]["hooks"]] == [
        "cargo-fmt",
        "cargo-clippy",
    ]
    mise = tomllib.loads((destination / "mise.toml").read_text())
    assert mise["hooks"]["postinstall"] == "prek install"
    for task in ("format-check", "lint", "test", "build", "check", "doc", "ci"):
        assert task in mise["tasks"]
    assert "bless" not in mise["tasks"]
    doc_command = mise["tasks"]["doc"]["run"]
    if project.crate_kind == "cli":
        assert "--bins" in doc_command
    else:
        assert "--lib" in doc_command

    release = tomllib.loads((destination / "release-plz.toml").read_text())
    assert release["workspace"]["release_always"] is False
    assert release["workspace"]["semver_check"] is False
    assert release["package"] == [{"name": project.crate_name}]

    workflow = (destination / ".github" / "workflows" / "ci.yml").read_text()
    assert f'rust: ["{project.rust_version}", stable]' in workflow
    if project.crate_kind == "cli":
        assert "--bins" in workflow
        assert "--lib" not in workflow
    else:
        assert "--lib" in workflow
    if project.crate_kind == "library":
        assert "cargo install" not in workflow
    else:
        assert f"cargo install --path crates/{project.crate_name} --locked" in workflow

    release_workflow = (
        destination / ".github" / "workflows" / "release-plz.yml"
    ).read_text()
    assert "github.repository_owner == 'example'" in release_workflow

    answers = (destination / ".copier-answers.yml").read_text()
    assert f"project_name: {project.project_name}" in answers
    assert f"crate_name: {project.crate_name}" in answers
    assert f"crate_kind: {project.crate_kind}" in answers
    assert f"license: {project.license_id}" in answers

    for path in destination.rglob("*"):
        if ".git" in path.parts or not path.is_file() or path.is_symlink():
            continue
        text = path.read_text(errors="replace")
        assert "bibx" not in text, path


def test_rendered_toolchain(rendered_project: Rendered) -> None:
    destination = rendered_project.destination
    crate_name = rendered_project.crate_name
    lock_before = (destination / "Cargo.lock").read_bytes()

    for toolchain in toolchains_for(rendered_project.rust_version):
        cargo(toolchain, "build", cwd=destination)
        cargo(toolchain, "test", cwd=destination)
        cargo(toolchain, "clippy", "--", "-D", "warnings", cwd=destination)
        cargo(
            toolchain,
            "clippy",
            "--all-targets",
            "--",
            "-D",
            "warnings",
            cwd=destination,
        )
        cargo(toolchain, "fmt", "--check", cwd=destination)
        cargo(toolchain, "fmt", "--all", "--", "--check", cwd=destination)
        cargo(
            toolchain,
            "clippy",
            "--workspace",
            "--all-features",
            "--all-targets",
            "--",
            "-D",
            "warnings",
            cwd=destination,
        )
        if rendered_project.crate_kind != "library":
            completed = cargo(
                toolchain, "run", "--quiet", "-p", crate_name, cwd=destination
            )
            assert completed.stdout == f"Hello from {crate_name}!\n"

    assert (destination / "Cargo.lock").read_bytes() == lock_before

    doc_flag = "--bins" if rendered_project.crate_kind == "cli" else "--lib"
    cargo(
        None,
        "doc",
        "--workspace",
        "--no-deps",
        doc_flag,
        "--all-features",
        cwd=destination,
        extra_env={"RUSTDOCFLAGS": "-D warnings"},
    )
    # cargo package refuses a git checkout with uncommitted files. The template
    # only runs `git init`, so commit here the way the generated README does.
    ensure_git_repo(destination)
    cargo(
        None,
        "package",
        "--workspace",
        "--locked",
        "--no-verify",
        cwd=destination,
    )
    archive_path = destination / "target" / "package" / f"{crate_name}-0.1.0.crate"
    with tarfile.open(archive_path) as archive:
        names = set(archive.getnames())
    prefix = f"{crate_name}-0.1.0"
    assert f"{prefix}/LICENSE" in names
    assert f"{prefix}/README.md" in names
    if rendered_project.crate_kind != "cli":
        assert f"{prefix}/src/lib.rs" in names
    if rendered_project.crate_kind != "library":
        assert f"{prefix}/src/main.rs" in names

    run("prek", "validate-config", "prek.toml", cwd=destination)
    run("prek", "run", "--all-files", cwd=destination)
