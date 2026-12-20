# External case study: validators.mac_address mixed-separator fix

This is a **real upstream change**, not a self-authored mirror. It uses the
actual validator functions from the public MIT-licensed
[python-validators/validators](https://github.com/python-validators/validators)
project at two pinned commits.

## Pinned upstream evidence

| Role | Commit | Upstream source |
|---|---|---|
| Old | `54404420a226c2a3c1603b81cb9958ef197b52a7` (parent of the fix) | [old mac_address.py](https://github.com/python-validators/validators/blob/54404420a226c2a3c1603b81cb9958ef197b52a7/src/validators/mac_address.py) |
| New | `402b3517eb09be188df13e5c57ea4d1400b7cc20` — “fix: reject MAC addresses with mixed separators”, 2025-07-18 | [new mac_address.py](https://github.com/python-validators/validators/blob/402b3517eb09be188df13e5c57ea4d1400b7cc20/src/validators/mac_address.py) |

The new commit adds this actual upstream check before its existing regex:

```python
# Check for mixed separators: MAC addresses cannot use both ':' and '-' simultaneously
if ":" in value and "-" in value:
    return False
```

Both commits' `mac_address.py` and its imported `utils.py` are vendored
**verbatim** under `upstream/old/validators/` and `upstream/new/validators/`.
The only difference between old and new is the upstream fix shown above;
`utils.py` is byte-identical in both. `UPSTREAM_LICENSE.txt` is the upstream
MIT license. `adapters.py` only decodes ASCII bytes to `str` and converts
upstream's `True` / falsy `ValidationError` result to an exact `bool`; it
reimplements no validation logic. The SHA-256 hashes are checked by
`reproduce.py`:

```text
1206b80bcdcd6a528ede7823140ecd49f92cebf9cfe577ef47e3f4140d7fbc2c  upstream/old/validators/mac_address.py
53bca6c1d8b2d7755aa6ebb054113485c005cf147be87d49ba5c71c4fee93a65  upstream/new/validators/mac_address.py
f1840ca47947542471a543f887c091725f5b115396307ae2da109419b036484f  upstream/{old,new}/validators/utils.py
```

## What changed and what Witness finds

The old validator regex accepts each separator independently:

```text
(?:[0-9A-Fa-f]{2}[:\-]){5}[0-9A-Fa-f]{2}
```

After the fix, mixed separators are rejected, equivalent for these inputs to
all-colon or all-hyphen MAC addresses:

```text
(?:(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}|(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2})
```

The contract declares the MAC field domain as 0–17 characters from
`[0-9A-Fa-f:-]` and policy `allow_narrowing=true, allow_widening=false`
(this upstream change is an intentional tightening).

```bash
python -m witness.contracts case_studies/validators_mac/contract.json
```

Actual result:

```text
Decision: PASS
Policy: allow_narrowing=true, allow_widening=false
Validator adapters: old=case_studies.validators_mac.adapters:old_validate, new=case_studies.validators_mac.adapters:new_validate
OLD_ONLY: b'00-00-00-00-00:00' (17 bytes) allowed
NEW_ONLY: NONE
Execution old_only: VERIFIED (old=True, new=False)
Conformance: no divergence observed across 512 deterministic probes (332 accepted by a declared pattern; not a proof).
```

The conformance probes include uppercase and lowercase hex-letter MAC
addresses; the 332 positive domain probes cover every hex digit and uppercase
and lowercase hex letter after bounded single-character substitutions. The
shortest old-only witness is the 17-byte mixed-separator address
`b'00-00-00-00-00:00'`. The actual old vendored function returns `True` on it
and the actual new function returns `False`; Witness's execution check is
`VERIFIED`. The new function is a strict subset, so there is no new-only
witness.

If policy instead disallows narrowing, the same actual change is **`BLOCKED`**
exit 1 with `UNEXPECTED_NARROWING`, and the generated conformance test fails
exactly one method. Both policy outcomes are reproduced.

## One-command reproduction

From the repository root:

```bash
python case_studies/validators_mac/reproduce.py
```

It verifies the four vendored hashes, calls the actual old/new functions,
runs the contract on the default allowed policy (`PASS`, exit 0) and on a
temporary disallowing policy (`BLOCKED`, exit 1), runs both generated test
modules (allowed passes; blocked has one deliberate failure), and runs a
negative control that replaces the new callable with the old one
(`MISMATCH`, exit 5).

Last local run output:

```text
Upstream vendored file hashes: VERIFIED (4 files)
Actual vendored validators: old(b'00-00-00-00-00:00')=True, new=False; canonical hyphen MAC accepted by both
Pinned upstream contract: PASS, old-only witness b'00-00-00-00-00:00', 512 conformance probes (332 positive), generated test passes
Policy disallows this real narrowing: BLOCKED exit1; generated test fails exactly one method
Negative control (new callable replaced by old): MISMATCH exit5
```

The CI workflow runs the same reproduction script.

## Honest scope and translation notes

- This is a real change in a third-party public project at immutable commits;
  no claim of adoption, contact with maintainers, reported incident, or user
  research. The upstream commit is the primary evidence.
- Witness uses the closed Python-bytes fragment. Upstream takes `str` and
  uses `re.IGNORECASE`; the adapter decodes ASCII bytes and the declared
  patterns spell out the equivalent upper/lower hex classes explicitly. This
  is semantics-preserving for the declared ASCII MAC field domain only.
- The declared old/new patterns are the upstream regex logic with anchors
  dropped because Witness is full-match, plus the mixed-separator condition
  expressed as the equivalent colon-or-hyphen alternation. The actual
  upstream functions remain the executables; the contract is not merely a
  hand-written mirror claimed to be upstream.
- Domain restriction excludes non-ASCII and arbitrary invalid input bytes;
  the claim is about the declared MAC-character domain, not all strings.
  This is the standard migration-contract domain qualification.
- Conformance sampling checks 512 allowed probes and reports no divergence;
  it is bounded evidence, not proof about arbitrary code. Witness's exact
  directional proof applies to the declared byte-fragment patterns.
- This case exercises a real tightening fix, not an accidental production
  regression. It is evidence that Witness works on pinned third-party code
  and actual callables; it is not a claim about deployment or impact.
