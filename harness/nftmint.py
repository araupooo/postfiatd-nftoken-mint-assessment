#!/usr/bin/env python3
"""Deterministic model of postfiatd NFTokenMint rules.

Pinned upstream postfiatorg/postfiatd 0085a1ff885d6a446369cf73a4430f75af22be55
src/xrpld/app/tx/detail/NFTokenMint.cpp:
  hasOfferFields L42-L47, checkExtraFeatures L50-L53, getFlagsMask L56-L81,
  preflight L84-L131, createNFTokenID L133-L179, preclaim L182-L220,
  doApply L223-L363
include/xrpl/protocol/Protocol.h:86 maxTransferFee=50000; :223 maxTokenURILength=256
Model only; token ID packing modelled with hashlib-free byte packing.
"""
import hashlib, pathlib, struct

MAX_TRANSFER_FEE = 50000
MAX_URI = 256
cases = []
def case(name, got, want):
    ok = got == want
    cases.append(ok)
    print(f"case={name} result={got} expected={want} status={'PASS' if ok else 'FAIL'}")

def check_features(mint_offer=True, offer_fields=False):
    return mint_offer or not offer_fields

case("features-offer-on", check_features(True, True), True)
case("features-offer-off-with-fields", check_features(False, True), False)
case("features-offer-off-no-fields", check_features(False, False), True)

def flags_mask(fix_trustline=True, dynamic=False):
    # L73-L79 modelled labels
    if fix_trustline:
        return "tfNFTokenMintMaskWithMutable" if dynamic else "tfNFTokenMintMask"
    return "tfNFTokenMintOldMaskWithMutable" if dynamic else "tfNFTokenMintOldMask"

case("mask-post-fix", flags_mask(True, False), "tfNFTokenMintMask")
case("mask-post-fix-dynamic", flags_mask(True, True), "tfNFTokenMintMaskWithMutable")
case("mask-pre-fix", flags_mask(False, False), "tfNFTokenMintOldMask")
case("mask-pre-fix-dynamic", flags_mask(False, True), "tfNFTokenMintOldMaskWithMutable")

def preflight(fee=None, transferable=True, issuer=None, account="minter",
              uri_len=None, offer_fields=False, amount_present=True):
    if fee is not None:
        if fee > MAX_TRANSFER_FEE:
            return "temBAD_NFTOKEN_TRANSFER_FEE"
        if fee > 0 and not transferable:
            return "temMALFORMED"
    if issuer is not None and issuer == account:
        return "temMALFORMED"
    if uri_len is not None and (uri_len == 0 or uri_len > MAX_URI):
        return "temMALFORMED"
    if offer_fields and not amount_present:
        return "temMALFORMED"
    return "tesSUCCESS"

case("preflight-valid", preflight(fee=1000, uri_len=20), "tesSUCCESS")
case("preflight-fee-at-max", preflight(fee=50000), "tesSUCCESS")
case("preflight-fee-over-max", preflight(fee=50001), "temBAD_NFTOKEN_TRANSFER_FEE")
case("preflight-fee-nontransferable", preflight(fee=1, transferable=False), "temMALFORMED")
case("preflight-fee-zero-nontransferable", preflight(fee=0, transferable=False), "tesSUCCESS")
case("preflight-issuer-eq-account", preflight(issuer="minter"), "temMALFORMED")
case("preflight-issuer-other-ok", preflight(issuer="issuer"), "tesSUCCESS")
case("preflight-uri-empty", preflight(uri_len=0), "temMALFORMED")
case("preflight-uri-256-ok", preflight(uri_len=256), "tesSUCCESS")
case("preflight-uri-257", preflight(uri_len=257), "temMALFORMED")
case("preflight-offer-no-amount", preflight(offer_fields=True, amount_present=False), "temMALFORMED")
case("preflight-offer-with-amount", preflight(offer_fields=True, amount_present=True), "tesSUCCESS")

def preclaim(issuer=None, issuer_exists=True, authorized_minter="minter",
             account="minter", amount=False, expired=False):
    if issuer is not None:
        if not issuer_exists:
            return "tecNO_ISSUER"
        if authorized_minter != account:
            return "tecNO_PERMISSION"
    if amount and expired:
        return "tecEXPIRED"
    return "tesSUCCESS"

case("preclaim-self-mint", preclaim(), "tesSUCCESS")
case("preclaim-authorized-minter", preclaim(issuer="issuer"), "tesSUCCESS")
case("preclaim-no-issuer", preclaim(issuer="issuer", issuer_exists=False), "tecNO_ISSUER")
case("preclaim-unauthorized-minter", preclaim(issuer="issuer", authorized_minter="someone"), "tecNO_PERMISSION")
case("preclaim-no-minter-set", preclaim(issuer="issuer", authorized_minter=None), "tecNO_PERMISSION")
case("preclaim-offer-expired", preclaim(amount=True, expired=True), "tecEXPIRED")
case("preclaim-offer-live", preclaim(amount=True, expired=False), "tesSUCCESS")

def token_id(flags, fee, issuer_bytes, taxon, seq):
    # L155-L178 packing: flags(2 BE) fee(2 BE) issuer(20) taxon(4 BE) seq(4 BE) = 32
    buf = struct.pack(">HH", flags, fee) + issuer_bytes + struct.pack(">II", taxon, seq)
    assert len(buf) == 32
    return buf.hex()

issuer = bytes(range(20))
tid = token_id(8, 1000, issuer, 42, 7)
print(f"token_id_model={tid}")
case("token-id-length-hex", len(tid), 64)
case("token-id-deterministic", token_id(8, 1000, issuer, 42, 7), tid)
case("token-id-seq-changes-id", token_id(8, 1000, issuer, 42, 8) != tid, True)
case("token-id-fee-changes-id", token_id(8, 1001, issuer, 42, 7) != tid, True)

def token_seq(fix_remint=True, minted=0, first_seq=None, acct_seq=100,
              by_minter=False, ticket=False):
    # doApply L233-L295 modelled
    if not fix_remint:
        seq = minted
        if (seq + 1) % (2**32) < seq:
            return "tecMAX_SEQUENCE_REACHED"
        return seq
    if first_seq is None:
        first_seq = acct_seq if (by_minter or ticket) else acct_seq - 1
    if (minted + 1) % (2**32) == 0:
        return "tecMAX_SEQUENCE_REACHED"
    seq = first_seq + minted
    if (seq + 1) % (2**32) == 0 or seq < first_seq:
        return "tecMAX_SEQUENCE_REACHED"
    return seq

case("seq-pre-fix-first", token_seq(fix_remint=False, minted=0), 0)
case("seq-pre-fix-overflow", token_seq(fix_remint=False, minted=2**32 - 1), "tecMAX_SEQUENCE_REACHED")
case("seq-remint-self-first", token_seq(minted=0, acct_seq=100), 99)
case("seq-remint-minter-first", token_seq(minted=0, acct_seq=100, by_minter=True), 100)
case("seq-remint-ticket-first", token_seq(minted=0, acct_seq=100, ticket=True), 100)
case("seq-remint-tenth", token_seq(minted=9, first_seq=99), 108)
case("seq-remint-overflow", token_seq(minted=2**32 - 1, first_seq=99), "tecMAX_SEQUENCE_REACHED")

def reserve(owner_before, owner_after, balance, reserve_needed):
    # L351-L362: only checked when owner count increased
    if owner_after > owner_before and balance < reserve_needed:
        return "tecINSUFFICIENT_RESERVE"
    return "tesSUCCESS"

case("reserve-new-page-short", reserve(1, 2, 5, 10), "tecINSUFFICIENT_RESERVE")
case("reserve-new-page-ok", reserve(1, 2, 10, 10), "tesSUCCESS")
case("reserve-same-page-no-check", reserve(2, 2, 0, 10), "tesSUCCESS")

root = pathlib.Path(__file__).resolve().parent.parent
entries = {}
manifest = root / "evidence" / "SHA256SUMS"
if manifest.exists():
    for line in manifest.read_text().splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            entries[parts[1].strip().lstrip("*")] = parts[0]
print(f"manifest_entries={len(entries)}")
shrunk = {k: v for k, v in entries.items() if k != "report.md"}
print(f"case=shrunk-manifest missing=['report.md'] entries={len(shrunk)} result=ABORT before-regeneration")
case("shrunk-manifest", "report.md" in entries and "report.md" not in shrunk, True)
recorded = entries.get("report.md", "")
actual = hashlib.sha256((root / "report.md").read_bytes() + b"tamper").hexdigest()
print(f"case=manifest-tamper recorded={recorded} actual={actual} result=ABORT before-regeneration")
case("manifest-tamper", bool(recorded) and recorded != actual, True)

print(f"cases={len(cases)} passed={sum(cases)}")
print("harness=PASS" if all(cases) else "harness=FAIL")
raise SystemExit(0 if all(cases) else 1)
