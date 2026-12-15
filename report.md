# Postfiatd NFToken mint safety assessment

Pinned upstream: postfiatorg/postfiatd `0085a1ff885d6a446369cf73a4430f75af22be55`. All file:line citations are at this commit, verified in a local checkout of the pinned commit.

Labels: [source-derived] = read directly from pinned source; [modelled] = deterministic harness model of that source, not a live node run; [unsupported] = not established by this pack.

## Source inventory [source-derived]
- `include/xrpl/protocol/Protocol.h#L86` maxTransferFee=50000; `Protocol.h#L223` maxTokenURILength=256.
- `src/xrpld/app/tx/detail/NFTokenMint.cpp#L42-L53` hasOfferFields (Amount/Destination/Expiration); checkExtraFeatures requires featureNFTokenMintOffer when offer fields are present (amendment gating).
- `NFTokenMint.cpp#L56-L81` getFlagsMask: fixRemoveNFTokenAutoTrustLine removes tfTrustLine minting (auto-trustline reserve attack described in the source comment); featureDynamicNFT adds the mutable-URI flag variant.
- `NFTokenMint.cpp#L84-L131` preflight: TransferFee over 50000 temBAD_NFTOKEN_TRANSFER_FEE; non-zero fee without tfTransferable temMALFORMED; Issuer == Account temMALFORMED; URI empty or over 256 temMALFORMED; offer fields without Amount temMALFORMED; sell-offer validation delegated to tokenOfferCreatePreflight.
- `NFTokenMint.cpp#L133-L179` createNFTokenID packs flags, fee, issuer, ciphered taxon and token sequence big-endian into 32 bytes.
- `NFTokenMint.cpp#L182-L220` preclaim: named Issuer missing tecNO_ISSUER; caller not the issuer's sfNFTokenMinter tecNO_PERMISSION; expired mint-offer tecEXPIRED; offer validation delegated to tokenOfferCreatePreclaim.
- `NFTokenMint.cpp#L223-L295` doApply token sequence: pre-fixNFTokenRemint uses sfMintedNFTokens counter with overflow tecMAX_SEQUENCE_REACHED; post-fix sets sfFirstNFTokenSequence (account sequence, minus one for a self-mint consuming a sequence, as-is for minter/ticket) and tokenSeq = first + minted count, with overflow checks.
- `NFTokenMint.cpp#L298-L363` token inserted for the minter account; optional sell offer created via tokenOfferCreateApply; reserve checked only when owner count increased, shortfall tecINSUFFICIENT_RESERVE.

## Harness cases [modelled]
Deterministic model in `harness/nftmint.py`, unedited output in `evidence/harness.log`, fresh-clone transcript in `evidence/transcript.txt`. Cases cover amendment gating, flag-mask variants, preflight fee/issuer/URI/offer bounds, preclaim issuer/minter/expiry gates, token-ID packing determinism and sensitivity, token-sequence derivation pre/post fixNFTokenRemint including overflow, reserve-on-new-page, and manifest guards (full SHA-256 digests printed).

Key modelled numbers: fee 50000 passes, 50001 temBAD_NFTOKEN_TRANSFER_FEE; URI 256 passes, 257 temMALFORMED; self-mint first tokenSeq = account sequence - 1 (99 at sequence 100), authorized-minter or ticket first tokenSeq = 100; tenth token at first=99 is 108.

## Findings
1. **HIGH** [source-derived] Authorized-minter delegation is all-or-nothing: sfNFTokenMinter can mint under the issuer's identity with any taxon/fee/URI the preflight allows; there is no per-taxon or count cap in this path. Remediation: issuers treat minter designation as full issuance authority and monitor minted count.
2. **MEDIUM** [source-derived] Pre-fixRemoveNFTokenAutoTrustLine, tfTrustLine minting enabled the auto-trustline reserve attack on issuers (source comment L58-L68); the flag mask only closes it once the amendment is enabled. Remediation: confirm amendment status before relying on mask behaviour.
3. **MEDIUM** [modelled] TransferFee is capped at 50000 (50% in fee units) and requires tfTransferable, but a non-transferable token with zero fee is allowed and can never move. Remediation: wallets warn on minting non-transferable tokens.
4. **LOW** [source-derived] Bounds fail closed: URI length, issuer/minter checks, offer expiry, sequence overflow and new-page reserve all reject. Remediation: none.
5. **INFO** [unsupported] Live amendment activation (featureNFTokenMintOffer, fixRemoveNFTokenAutoTrustLine, featureDynamicNFT, fixNFTokenRemint), cipheredTaxon distribution, and page-insertion costs are not measured here.

## Claim-to-evidence index
- Constants: [source-derived] Protocol.h#L86, Protocol.h#L223; cases preflight-fee-at-max, preflight-uri-256-ok.
- Amendments: [source-derived] NFTokenMint.cpp#L50-L53, L56-L81, L233-L295; cases features-offer-off-with-fields, mask-post-fix, mask-pre-fix-dynamic, seq-remint-self-first.
- Preflight bounds: [source-derived] NFTokenMint.cpp#L84-L131; cases preflight-valid, preflight-fee-over-max, preflight-fee-nontransferable, preflight-issuer-eq-account, preflight-uri-empty, preflight-uri-257, preflight-offer-no-amount.
- Preclaim gates: [source-derived] NFTokenMint.cpp#L182-L220; cases preclaim-self-mint, preclaim-authorized-minter, preclaim-no-issuer, preclaim-unauthorized-minter, preclaim-offer-expired.
- Token ID: [source-derived] NFTokenMint.cpp#L133-L179; cases token-id-length-hex, token-id-deterministic, token-id-seq-changes-id, token-id-fee-changes-id.
- Token sequence / overflow: [source-derived] NFTokenMint.cpp#L223-L295; cases seq-pre-fix-first, seq-pre-fix-overflow, seq-remint-minter-first, seq-remint-ticket-first, seq-remint-tenth, seq-remint-overflow.
- Reserve / account-deletion interaction: [source-derived] NFTokenMint.cpp#L351-L362; cases reserve-new-page-short, reserve-new-page-ok, reserve-same-page-no-check.
- Resource exhaustion: [modelled] URI capped at 256, sequence space overflow-checked; cases preflight-uri-257, seq-remint-overflow.
- Manifest guards: [modelled] cases shrunk-manifest, manifest-tamper, full digests in evidence/harness.log. Live CI tamper-abort: the `tamper-abort` job in `.github/workflows/ci.yml` tampers report.md, expects `sha256sum -c evidence/SHA256SUMS` to fail with output "ABORT before regeneration: manifest verification failed as expected", then restores and re-verifies; the `verify` job step "Verify committed manifest before regeneration" gates harness/regeneration the same way.

## Reproduction
`git clone <repo> && cd <repo> && sha256sum -c evidence/SHA256SUMS && bash run_all.sh; echo exit=$?` — see `evidence/transcript.txt`. CI verifies the committed manifest before regeneration and runs a live tamper-abort job. Exit 0, `harness=PASS`.
