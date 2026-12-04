# Spec Delta

## Purpose

Provides a local macOS application bundle patcher that clones a user's locally installed `.app` bundle, applies modular patches, and re-signs the output bundle so fixes can be distributed without redistributing copyrighted Apple software.

## ADDED Requirements

### Requirement: No copyrighted binaries in repository
The repository SHALL NOT contain or track Apple application binaries, assets, or extracted `.app` bundle payloads, and SHALL exclude extracted bundle directories and patched build outputs from version control.

#### Scenario: Clean repository check
- **WHEN** a user inspects tracked files in the repository
- **THEN** only patcher scripts, patch source code/manifests, documentation, and configuration files are tracked, and extracted `Contents/` or output `.app` bundles are ignored

### Requirement: Non-destructive local bundle cloning
The patcher script SHALL accept a source `.app` bundle path (or bundle `Contents/` directory, defaulting to `/System/Applications/Weather.app`) and stage an on-device copy in a temporary directory before moving the completed, verified bundle to a separate writable output `.app` bundle path (defaulting to `./dist/Weather.app`), never modifying the source bundle or leaving a partial output bundle on failure.

#### Scenario: Successful copy from system Weather.app
- **WHEN** the user runs the patcher with default source and a writable destination path (default `./dist/Weather.app` or a specified `--output` path)
- **THEN** the source `/System/Applications/Weather.app` remains unmodified and the destination bundle contains a complete, patched, re-signed on-device copy

#### Scenario: Failure during patching or signing cleans up staging
- **WHEN** patching or re-signing fails mid-run
- **THEN** the patcher removes its temporary staging directory, exits with a non-zero status, and leaves any pre-existing destination path untouched

#### Scenario: Invalid or missing source bundle
- **WHEN** the user specifies a source path that does not contain a valid `Contents/Info.plist` and `Contents/MacOS/` executable
- **THEN** the patcher exits with a non-zero status and reports an actionable error without creating a partial output bundle

#### Scenario: Existing output bundle conflict
- **WHEN** the destination `.app` bundle already exists and `--force` / `--overwrite` is not specified
- **THEN** the patcher refuses to overwrite it and exits with a non-zero status prompting the user to pass an overwrite flag or choose another path

### Requirement: Modular patch execution and verification
The patcher SHALL support selecting one or more named patches (defaulting to all enabled patches), checking preconditions before applying each patch, and validating that each applied patch modified its target cleanly.

#### Scenario: Applying selected patches with dry-run or verification
- **WHEN** the user invokes the patcher with `--list`
- **THEN** the patcher outputs the available patch names and descriptions without modifying any files

#### Scenario: Patch precondition failure
- **WHEN** a patch's target binary or expected structure is missing or incompatible with the source app version
- **THEN** the patcher aborts with a clear diagnostic message identifying which patch failed its precondition

### Requirement: Code re-signing and entitlement handling
After patching, the patcher SHALL re-sign the modified Mach-O components and outer `.app` bundle using either a user-supplied signing identity or ad-hoc signing (`-`), and SHALL support an explicit entitlement mode for re-signed copies.

#### Scenario: Ad-hoc re-signing after patching
- **WHEN** patching completes without a custom `--sign` identity
- **THEN** the patcher strips invalid original signatures and re-signs modified nested bundles and the outer `.app` bundle ad-hoc so `codesign --verify` succeeds on the patched bundle

#### Scenario: Signing failure or restricted entitlements warning
- **WHEN** ad-hoc signing is used on an Apple system app whose original signature contains restricted/private Apple entitlements
- **THEN** the patcher handles entitlement stripping or preservation according to the selected `--entitlements` mode and warns the user about macOS AMFI/sandbox implications when launching the re-signed copy
