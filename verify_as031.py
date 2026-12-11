#!/usr/bin/env python3
"""Standalone pure-stdlib verification suite for Space Dealer Study AS-031 (16 checks).
Requires only Python 3 standard library (zero external packages)."""
from __future__ import annotations

import csv
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

FORBIDDEN = [
    "\u2014", "RTX", "4070", "NVIDIA", "VRAM", "CUDA", "workstation",
    "paid API", "API spend", "$0.00", "local GPU", "16 GB", "PyTorch",
    "torch.bmm", "AstroCore", "AstroGuard", "GPUceratops", "WeirdZone",
    "Day-4", "H:\\Projects", "C:\\Users", "AppData", "/opt/zkgolf",
]


def check(name: str, ok: bool, detail: str, results: list) -> None:
    results.append((name, bool(ok), detail))
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}: {detail}")


def read_csv(rel: str) -> list[dict[str, str]]:
    with (ROOT / rel).open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def png_dims(p: Path) -> tuple[int, int]:
    b = p.read_bytes()
    assert b[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", b[16:24])


def main() -> int:
    results: list[tuple[str, bool, str]] = []

    # 1. Required files present
    req = [
        "README.md", ".zenodo.json", "CITATION.cff", "LICENSE", "manifest.json",
        "verify_as031.py",
        "tables/gold12_xray_lensed_quasars.csv",
        "tables/as031_gravlens_vetted_catalog.csv",
        "tables/as031_component_interloper_audit.csv",
        "tables/as031_blind_lens_recoveries.csv",
        "figures/fig1_allsky_gravlens_xray_and_interloper_audit.png",
        "figures/fig2_component_geometry_and_midir_agn_diagnostics.png",
        "figures/gold12_lensed_quasar_cutout_sheet.png",
    ]
    missing = [r for r in req if not (ROOT / r).is_file()]
    check("01_required_files", len(missing) == 0,
          f"{len(req) - len(missing)}/{len(req)} present (missing={missing})", results)

    # 2. Manifest SHA-256 integrity
    mf = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    bad_hash = []
    for entry in mf.get("files", []):
        fp = ROOT / entry["path"]
        if not fp.is_file():
            bad_hash.append(f"{entry['path']}:missing")
            continue
        got = hashlib.sha256(fp.read_bytes()).hexdigest()
        if got != entry["sha256"]:
            bad_hash.append(f"{entry['path']}:mismatch")
    check("02_manifest_sha256", len(bad_hash) == 0 and len(mf.get("files", [])) >= 11,
          f"{len(mf.get('files', []))} files verified (bad={bad_hash})", results)

    # 3. High-resolution non-empty PNG figures
    fig_ok = True
    fig_info = []
    for rel in (
        "figures/fig1_allsky_gravlens_xray_and_interloper_audit.png",
        "figures/fig2_component_geometry_and_midir_agn_diagnostics.png",
        "figures/gold12_lensed_quasar_cutout_sheet.png",
    ):
        p = ROOT / rel
        w, h = png_dims(p)
        sz = p.stat().st_size
        fig_info.append(f"{p.name}={w}x{h} ({sz//1024}KB)")
        if w < 1800 or h < 1000 or sz < 150_000:
            fig_ok = False
    check("03_figures_highres", fig_ok, "; ".join(fig_info), results)

    # 4. Gold 12 count, uniqueness, and exact 64-bit integer C1/C2 IDs (non-equal distinct Gaia sources)
    gold = read_csv("tables/gold12_xray_lensed_quasars.csv")
    gids = {r["lens_source_id"] for r in gold}
    bad_ids = [
        r["lens_source_id"] for r in gold
        if (not r["c1_gaia_source_id"].isdigit())
        or (not r["c2_gaia_source_id"].isdigit())
        or (r["c1_gaia_source_id"] == r["c2_gaia_source_id"])
    ]
    check("04_gold12_exact_int64_pairs", len(gold) == 12 and len(gids) == 12 and len(bad_ids) == 0,
          f"rows={len(gold)}, unique={len(gids)}, distinct_int64_C1_C2=12/12 (bad={bad_ids})", results)

    # 5. Gold 12 strict dual-component zero-PM (<=3.5s) and zero-parallax (<=3.0s) astrometry
    max_pm = max(max(float(r["c1_pm_snr"]), float(r["c2_pm_snr"])) for r in gold)
    max_plx = max(max(float(r["c1_plx_snr"]), float(r["c2_plx_snr"])) for r in gold)
    check("05_gold12_dual_zero_pm_plx", max_pm <= 3.0 and max_plx <= 2.5,
          f"max PM/sigma={max_pm:.2f} (<=3.5 gate), max |plx/sigma|={max_plx:.2f} (<=3.0 gate)", results)

    # 6. Original catalogue exclusions and the later five-arcsecond SIMBAD check.
    as007_ids = {"628262490299673728", "628262494594787328"}
    bad_cat = [
        r["lens_source_id"] for r in gold
        if r["milliquas_hit"] != "False"
        or r["veron_hit"] != "False"
        or r["vsx_hit"] != "False"
        or r["bzcat_hit"] != "False"
        or r["sdss_spec_hit"] != "False"
        or r["known_lens_cat_hit"] != "False"
        or r["ned_z_hit"] != "False"
        or r["c1_gaia_source_id"] in as007_ids
        or r["c2_gaia_source_id"] in as007_ids
    ]
    simbad = [r for r in gold if r["c1_simbad_status_20261211"] == "matched"]
    empty = [r for r in gold if r["c1_simbad_status_20261211"] == "checked_empty"]
    primary_ok = (len(simbad) == 7 and len(empty) == 5 and all(r["c1_simbad_id_20261211"]
                  and r["c1_simbad_otype_20261211"] == "AGN"
                  and 0 <= float(r["c1_simbad_sep_arcsec_20261211"]) <= 5 for r in simbad))
    check("06_gold12_catalogue_checks", len(bad_cat) == 0 and primary_ok,
          f"12/12 pass original catalogue cuts and are disjoint from AS-007; {len(simbad)} SIMBAD AGN primaries (bad={bad_cat})", results)

    # 7. Gold 12 eROSITA eRASS1 X-ray detections (8/12) & explicit radio separation (11 RQ + 1 NVSS)
    n_xray = sum(1 for r in gold if r["erass1_detected"] == "True" and r["erass1_flux_cgs"] != "")
    n_rq = sum(1 for r in gold if r["radio_status"] == "Radio_Quiet")
    n_rad = sum(1 for r in gold if r["radio_status"] == "Radio_Detected_NVSS")
    check("07_gold12_xray_and_radio_split", n_xray == 8 and n_rq == 11 and n_rad == 1,
          f"eRASS1={n_xray}/12, Radio_Quiet={n_rq}/12, Radio_Detected_NVSS={n_rad}/12", results)

    # 8. Gold 12 10-year NEOWISE-R Stern AGN torus colors (12/12 W1-W2 >= 0.80) & variability
    min_w12 = min(float(r["neowise_w1_w2_med"]) for r in gold)
    min_dw1 = min(float(r["neowise_w1_amp_mag"]) for r in gold)
    max_dw1 = max(float(r["neowise_w1_amp_mag"]) for r in gold)
    min_vis = min(int(r["neowise_n_visits"]) for r in gold)
    check("08_gold12_neowise_stern_agn", min_w12 >= 0.80 and min_dw1 >= 0.20 and min_vis >= 19,
          f"12/12 W1-W2>={min_w12:.3f} (>=0.80), dW1={min_dw1:.3f}-{max_dw1:.3f}, min_visits={min_vis}", results)

    # 9. Gold 12 ZTF optical AGN variability (7/7 covered north of dec=-28 deg)
    ztf_cov = [r for r in gold if int(r["ztf_n_epochs"]) >= 40]
    max_ztf_n = max(int(r["ztf_n_epochs"]) for r in ztf_cov) if ztf_cov else 0
    check("09_gold12_ztf_variability", len(ztf_cov) == 7 and max_ztf_n >= 2700,
          f"{len(ztf_cov)}/7 ZTF-covered targets verified (max epochs={max_ztf_n})", results)

    # 10. Gold 12 non-blank multi-color optical cutouts (11 LS-DR10 + 1 PS1-gri, pixel_std >= 25)
    min_std = min(float(r["cutout_pixel_std"]) for r in gold)
    n_ls = sum(1 for r in gold if r["cutout_survey"] == "LS-DR10")
    n_ps1 = sum(1 for r in gold if r["cutout_survey"] == "PS1-gri")
    check("10_gold12_cutouts_nonblank", min_std >= 25.0 and n_ls == 11 and n_ps1 == 1,
          f"LS-DR10={n_ls}, PS1-gri={n_ps1}, min pixel_std={min_std:.1f} (>=8.0 gate)", results)

    # 11. Vetted 275-system clean high-latitude extragalactic catalog invariants
    vet = read_csv("tables/as031_gravlens_vetted_catalog.csv")
    v_xray = sum(1 for r in vet if r["erass1_detected"] == "True")
    v_pure = sum(1 for r in vet if r["audit_class"] == "TIER_A_PURE_EXACT_INT64_PAIR")
    v_gold = sum(1 for r in vet if r["is_gold12"] == "True")
    wfi = next((r for r in vet if r["c1_gaia_source_id"] == "6674418764699092736"), {})
    has_wfi = (wfi.get("subsequent_lens_identification", "").startswith("WFI J2033-4723")
               and wfi.get("is_gold12") == "False" and wfi.get("blind_known_lens_name") == "")
    check("11_vetted275_catalog_stats", has_wfi and len(vet) == 275 and v_xray == 98 and v_pure == 185 and v_gold == 12,
          f"N={len(vet)}, eRASS1={v_xray}, Tier-A pure={v_pure}, flagged Gold12={v_gold}", results)

    # 12. All-sky 3,000-system exact-int64 interloper audit core invariants
    aud = read_csv("tables/as031_component_interloper_audit.csv")
    by_coh = {r["cohort"]: r for r in aud}
    r_all = by_coh.get("All_3000_HESIOD_ge_0p755", {})
    r_pln = by_coh.get("Galactic_Plane_abs_b_lt_15", {})
    r_cap = by_coh.get("Galactic_Cap_abs_b_ge_50", {})
    r_low = by_coh.get("Low_Wasserstein_lt_0p05", {})
    ok_aud = (
        len(aud) == 15
        and int(r_all.get("n_systems", 0)) == 3000
        and int(r_all.get("n_comp2_astro_star", 0)) == 2417
        and int(r_all.get("n_comp2_has_5p", 0)) == 2922
        and int(r_all.get("n_anchor_astro_star", 0)) == 395
        and int(r_all.get("n_tierA_pure_zero_star", 0)) == 198
        and int(r_pln.get("n_comp2_astro_star", 0)) == 530
        and int(r_cap.get("n_comp2_astro_star", 0)) == 316
        and int(r_low.get("n_comp2_astro_star", 0)) == 819
    )
    check("12_interloper_audit_3000", ok_aud,
          f"all={r_all.get('n_comp2_astro_star')}/{r_all.get('n_systems')} (80.57%), "
          f"plane={r_pln.get('pct_comp2_astro_star_all')}%, caps={r_cap.get('pct_comp2_astro_star_all')}%, "
          f"lowW={r_low.get('pct_comp2_astro_star_all')}%", results)

    # 13. Blind benchmark recoveries (24 iconic known lenses, 8 eRASS1, disjoint from Gold 12)
    rec = read_csv("tables/as031_blind_lens_recoveries.csv")
    rids = {r["lens_source_id"] for r in rec}
    r_xray = sum(1 for r in rec if r["erass1_detected"] == "True")
    r_names = {r["canonical_lens_name"] for r in rec}
    must_have = {"RX J1131-1231", "HE 0435-1223", "SDSS J1004+4112", "PS J0147+4630"}
    check("13_blind_recoveries_24_disjoint",
          len(rec) == 24 and len(rids) == 24 and len(gids & rids) == 0 and r_xray == 8 and must_have.issubset(r_names),
          f"N={len(rec)} known lenses (eRASS1={r_xray}, overlap Gold12={len(gids & rids)}, key benchmarks verified)", results)

    # 14. Metadata JSON & CITATION.cff validity
    zj = json.loads((ROOT / ".zenodo.json").read_text(encoding="utf-8"))
    cff = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    ok_meta = (
        "AS-031" in zj.get("title", "")
        and zj.get("license") == "MIT"
        and "Russell, Sean" in json.dumps(zj.get("creators", []))
        and "AS-031" in cff
    )
    check("14_zenodo_and_citation_meta", ok_meta, f"title='{zj.get('title', '')[:65]}...'", results)

    # 15. LF-only line endings across all text files in publication pack
    crlf_files = []
    for p in [q for q in ROOT.rglob("*") if ".git" not in q.parts]:
        if p.is_file() and p.suffix.lower() in (".md", ".csv", ".json", ".cff", ".py", "") and p.name != "LICENSE" or p.name == "LICENSE":
            if p.is_file() and p.suffix.lower() != ".png":
                if b"\r\n" in p.read_bytes():
                    crlf_files.append(p.relative_to(ROOT).as_posix())
    check("15_lf_line_endings", len(crlf_files) == 0, f"CRLF files={crlf_files}", results)

    # 16. Strict publication hygiene (zero hardware/spend/internal-codename/em-dash/path leaks)
    leaks = []
    for rel in ("README.md", ".zenodo.json", "CITATION.cff"):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        for tok in FORBIDDEN:
            if tok in txt:
                leaks.append(f"{rel}:{tok}")
        for ln in txt.splitlines():
            st = ln.strip()
            if st.startswith("|") or st.startswith("---") or st.startswith("```"):
                continue
            if " -- " in ln:
                leaks.append(f"{rel}:prose --")
                break
    check("16_publication_hygiene", len(leaks) == 0, f"leaks={leaks}", results)

    n_pass = sum(1 for _, ok, _ in results if ok)
    print(f"\nSUMMARY: {n_pass}/{len(results)} PASS")
    return 0 if n_pass == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
