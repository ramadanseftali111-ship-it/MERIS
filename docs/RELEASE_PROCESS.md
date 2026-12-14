# RAMADAN J.A.R.V.I.S. Desktop Release Process

## Overview

This document describes how to create and publish new releases of RAMADAN J.A.R.V.I.S. Desktop using GitHub Releases and Tauri's built-in updater system.

**Key Principle:** Releases are created automatically by GitHub Actions. Maintainers review and manually publish via GitHub UI (approval gate).

---

## Architecture

```
GitHub Actions (Windows runner)
  ├─ Build Setup.exe
  ├─ Sign with Tauri RSA key (Phase 2+)
  ├─ Create DRAFT release
  └─ Upload Setup.exe as asset

                ↓
        DRAFT Release
      (not public yet)

                ↓
         Maintainer Review
      (GitHub UI: Release page)

                ↓
       Click "Publish" Button
      (Release becomes public)

                ↓
       GitHub CDN (Akamai)
    (worldwide distribution)

                ↓
   End Users & Auto-Updater
     (no auth needed)
```

---

## Workflow

### Step 1: Prepare Release (Locally)

Update version in `desktop/package.json`:

```json
{
  "name": "ramadan-jarvis-desktop",
  "version": "0.3.1"
}
```

This version will automatically sync to:
- `desktop/src-tauri/tauri.conf.json`
- `desktop/src-tauri/Cargo.toml`
- GitHub release tag: `v0.3.1`

### Step 2: Create Git Tag

```bash
# Commit version update
git add desktop/package.json
git commit -m "Release v0.3.1: bug fixes and improvements"

# Create tag
git tag v0.3.1

# Push to GitHub (triggers Actions)
git push origin main --tags
```

**Result:** GitHub Actions automatically:
1. ✅ Runs all tests
2. ✅ Builds Setup.exe
3. ✅ Calculates SHA-256
4. ✅ Creates DRAFT release
5. ✅ Uploads Setup.exe as asset
6. ✅ Posts release notes with SHA-256

### Step 3: Review Release (Maintainer)

1. GitHub → Your Repository → Releases
2. Find release with **"DRAFT"** label
3. Check:
   - ✅ Setup.exe size (~50-55 MB)
   - ✅ SHA-256 hash in release notes
   - ✅ Release notes are clear & accurate
   - ✅ Build succeeded (check Actions log if unsure)
   - ✅ No errors during build

**Example Check List:**
```
- [ ] Setup.exe present in assets
- [ ] SHA-256 checksum visible
- [ ] Release notes readable
- [ ] No broken links
- [ ] Version number correct (matches tag)
- [ ] Build log shows no errors
- [ ] Ready for public release
```

### Step 4: Publish Release

1. GitHub → Releases → v0.3.1 (DRAFT)
2. Click green **"Publish"** button
3. Release becomes public immediately

**Result:**
- ✅ Release visible at: `https://github.com/YOUR_ORG/ramadan-jarvis/releases/v0.3.1`
- ✅ Users can download Setup.exe
- ✅ Auto-updater detects new version
- ✅ Users receive update silently

### Step 5: Verify Release (Post-Publish)

After publishing, verify:
1. Download Setup.exe from release page
2. Verify SHA-256 (optional, for QA):
   ```powershell
   certutil -hashfile Setup.exe SHA256
   # Compare with hash in release notes
   ```
3. Install on test machine
4. Verify app works correctly
5. Check auto-updater (if releasing v0.3.2+)

---

## Signing Keys (Phase 2+)

### Private Key Security

**MUST NEVER:**
- ❌ Commit to git
- ❌ Show in logs
- ❌ Share via email
- ❌ Hardcode in scripts

**MUST:**
- ✅ Store in GitHub Secrets only: `TAURI_SIGNING_PRIVATE_KEY`
- ✅ Regenerate annually (rotation policy)
- ✅ Rotate immediately if suspected compromise

### Key Rotation

**When to rotate:**
- Annually (best practice)
- Immediately if compromised
- After employee departure
- Major security updates

**How to rotate:**
1. Dev machine (local only):
   ```bash
   cd desktop/src-tauri/keys
   rm private.key public.key  # Delete old keys
   cd ..
   cargo tauri signer generate --key-path keys  # Generate new keys
   ```

2. Update GitHub Secret:
   - GitHub → Settings → Secrets and variables → Actions
   - Find: `TAURI_SIGNING_PRIVATE_KEY`
   - Update: Paste new private key content
   - Save

3. Update tauri.conf.json:
   - Read new `public.key`
   - Update `desktop/src-tauri/tauri.conf.json`
   - Replace `updater.pubkey` with new key (Base64)

4. Commit & Push:
   ```bash
   git add desktop/src-tauri/tauri.conf.json
   git commit -m "Rotate Tauri signing keys"
   git push origin main
   ```

5. Create new release (v0.3.2+):
   - Next release will use new signature

**Recovery Time:** ~15 minutes

---

## Rollback Procedures

### Scenario A: Bad Release Published (Critical Bug)

**Problem:** v0.3.1 crashes on startup

**Solution (5 minutes):**
1. GitHub → Releases → v0.3.1
2. Click delete (or uncheck "Latest")
3. Users stay on v0.3.0 (auto-update skipped)
4. Fix locally & test thoroughly
5. Release v0.3.2

---

### Scenario B: Signing Key Compromised

**Problem:** Private key exposed

**Solution (15 minutes):**
1. See "Key Rotation" section above
2. Generate new keys
3. Update GitHub Secret
4. Release next version with new signature
5. Old releases still work (old signature preserved)

---

### Scenario C: Workflow Build Failed

**Problem:** GitHub Actions error (version sync, test failure)

**Solution:**
1. Check Actions workflow logs
2. Fix issue (usually version mismatch)
3. Push fix to main
4. Re-create tag: `git tag -d v0.3.1 && git push origin :refs/tags/v0.3.1`
5. Recreate tag: `git tag v0.3.1 && git push origin main --tags`
6. Workflow re-runs automatically

---

## Version Management

### Single Source of Truth

**Primary:** `desktop/package.json`

```json
{
  "name": "ramadan-jarvis-desktop",
  "version": "0.3.1"
}
```

This version automatically propagates to:
- `desktop/src-tauri/tauri.conf.json` (Tauri config)
- `desktop/src-tauri/Cargo.toml` (Rust package)
- GitHub release tag: `v0.3.1`

**Keep these in sync manually** (future automation):
1. Update `desktop/package.json`
2. Run (or verify sync):
   - `desktop/src-tauri/tauri.conf.json` has same version
   - `desktop/src-tauri/Cargo.toml` has same version

---

## Semantic Versioning

Follow [SemVer 2.0.0](https://semver.org/):

```
MAJOR.MINOR.PATCH

v0.3.0  ← Initial release
v0.3.1  ← Bug fix (patch)
v0.4.0  ← New feature (minor)
v1.0.0  ← Breaking change / Major release
```

---

## Release Checklist

### Before Publishing

- [ ] All tests pass (GitHub Actions green)
- [ ] Setup.exe size reasonable (50-55 MB)
- [ ] SHA-256 visible in release notes
- [ ] Release notes clear & complete
- [ ] No hardcoded API keys in notes
- [ ] Version number matches tag
- [ ] Build log shows no warnings/errors
- [ ] Ready for end-user consumption

### After Publishing

- [ ] Announce in Discord/Slack (optional)
- [ ] Monitor download stats (GitHub releases page)
- [ ] Watch for user issues/feedback
- [ ] Be ready for quick hotfix if critical bug found

---

## Troubleshooting

### Q: Release creation failed in Actions

**A:** Check Actions workflow logs:
1. GitHub → Actions → `desktop-windows` workflow
2. Find failed run
3. Check "Create GitHub Release (DRAFT)" step logs
4. Usually: version sync issue (mismatch between files)

**Fix:**
1. Update all version references
2. Push to main
3. Delete tag and recreate: `git tag -d vX.Y.Z`
4. Push again

### Q: Release appears but Setup.exe missing

**A:** GitHub Actions artifact upload failed

**Check:**
1. Actions log → "Upload test setup artifact" step
2. Usually: build failed, no artifact
3. Fix build issue
4. Recreate release

### Q: Can't publish release (button greyed out)

**A:** Likely not a DRAFT release, or already published

**Check:**
1. Release has DRAFT label
2. No previous release with same version
3. GitHub permissions correct (repo admin)

### Q: Users not getting update notification

**A:** Auto-updater might be disabled or configuration issue

**Check:**
1. `tauri.conf.json` → `updater.active` is `true` (Phase 2+)
2. Latest release is published (not DRAFT)
3. Version comparison works (SemVer)
4. User app is older than published release

### Q: Update download slow for users

**A:** GitHub CDN distribution takes time for first requests

**Solution:** Normal - GitHub CDN spreads globally over 10-30 minutes. First wave of users might be slower.

---

## Security Checklist

Before every release:

- [ ] Private key not in git history
- [ ] Private key not in Actions logs
- [ ] Public key in repo (safe)
- [ ] GitHub Secret configured correctly
- [ ] Release is signed (if Phase 2+)
- [ ] SHA-256 matches Setup.exe
- [ ] No hardcoded API keys anywhere
- [ ] Version numbers consistent
- [ ] All tests passed

---

## Automation (Future)

Eventually, we can automate:
1. Version sync script (keep all files in sync)
2. Auto-publish DRAFT releases (after delay/approval)
3. Release notes generation (from git commit log)
4. Notification system (Discord/Slack webhooks)

For now, manual "Publish" button ensures quality control.

---

## References

- [Tauri Updater Documentation](https://tauri.app/en/develop/using-tauri/features/updating/)
- [GitHub Releases API](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
- [Semantic Versioning](https://semver.org/)
- [GitHub Actions Security](https://docs.github.com/en/actions/security-guides/security-hardening-for-github-actions)

---

**Last Updated:** December 14, 2026  
**Maintained By:** JARVIS Development Team
