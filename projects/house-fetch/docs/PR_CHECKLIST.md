# PR checklist (paste into every house-fetch PR)

- [ ] CI green (`house-fetch` workflow)
- [ ] `scripts/check_live_untouched.sh` passed (output pasted below)
- [ ] `sha256sum -c SHA256SUMS` passed in `src/house_fetch/planning/spec_v3/`
- [ ] Gate results pasted: command, commit, seeds, runs, failures by label
- [ ] No house, surface or grasp number typed into code: they are in `config/house_2bhk.yaml`
- [ ] Every failure found has an entry in `docs/failures.md` and a regression test
