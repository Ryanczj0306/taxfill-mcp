"""list_forms / get_form_map tests (dev plan section 8). Offline; reads formpacks/."""

import pytest

from repins import repinned_keys
from taxfill_core.discovery import FormMap, FormSummary, get_form_map, list_forms

# The TY2026 packs authored drafts-first on an irs-dft early release (JT3a-JT5f, JR4b, JP5c). Each stays a draft until
# its final posts and scripts/repin_final.py moves it, with a row in formpacks/federal/repins.yaml: a re-pin edits
# neither this roster nor the test below.
AUTHORED_ON_DRAFTS_2026 = {
    "f1040", "sched_1a", "sched_2", "f8959", "f8889", "sched_1", "sched_3", "f8606", "sched_b", "sched_d", "f8949",
    "sched_se", "f4868", "f8960", "sched_8812", "f2555", "f8863", "f1040nr", "sched_a_nr", "f8843",
    "sched_a", "sched_c", "sched_e", "f8962", "f2441", "f1116", "f8938",
    "f1040x", "sched_3a", "f5329", "f2210", "f8995"}
# The TY2026 packs that never were drafts: a continuous-use revision or the form's own final (JT3d, JT5a).
NEVER_DRAFTS_2026 = {"f8833", "f1040es", "f843", "fw7", "f8316", "sched_oi", "sched_nec"}


def test_list_all_packs():
    allf = list_forms()
    assert all(isinstance(s, FormSummary) for s in allf)
    assert all(s.source_url.startswith("https://") for s in allf)
    # 26 federal (the M2 set) + Schedule SE + Schedule D/E + Form 8863/2555 (2023)
    # = 31, + Form 4868 (2023) = 32, + Form 1040-ES (2023) = 33, + Form 1040-X
    # (2023; Rev. 2-2024 then, Rev. 12-2025 since JK27) = 34, + Form W-7 (2023,
    # Rev. 12-2024) = 35, + Forms
    # 8959/8960/8962 (2023, Phase F) = 38, + Schedule 8812 / Schedule A (1040-NR)
    # / Schedule NEC (2023, Tier 2) = 41, + Forms 2441/843/8316 (Phase G) = 44,
    # + the TY2025 set (f1040, scheds 1/1a/2/3/A/B/C, 8843, f1040nr,
    # scheds OI/NEC/A-NR — the OBBBA year, incl. the new Schedule 1-A) = 57,
    # + f1040nr/sched_oi 2024 (the ported pair, 2026-08-10) = 59,
    # + the 2024/2025 backfill of the 2023 set (2026-08 batch: 18 forms x 2024
    # incl. sched_a_nr/sched_nec, 16 forms x 2025) = 93,
    # + f8606 x 2023/2024/2025 (Phase I1, 2026-08-26 — the form that carries IRA
    # basis across years, landed with the ira_pro_rata/roth_conversion ops) = 96,
    # + f8889 x 2023/2024/2025 (Phase I2, 2026-08-26 — HSAs, landed with the
    # hsa_deduction op and the 1099-SA/5498-SA DocSpecs) = 99,
    # + f8949 x 2023/2024/2025 (Phase I3, 2026-08-26 — Schedule D's DETAIL form,
    # without which a filer with stock sales could not assemble a return) = 102,
    # + the Phase I4 visa-status set x 2023/2024/2025 (2026-08-27): f8833 (the
    # section 6114 treaty disclosure calc.treaty_benefit could not help a filer
    # file), f1116 (foreign tax credit) and f8938 (specified foreign financial
    # assets) = 111. FinCEN 114 ships alongside as a hand_fill worksheet, so it
    # adds 3 handfill.yaml and ZERO pack.yaml — that asymmetry is the point of the
    # worksheet form (FBAR is e-filed to FinCEN, not attached to the return),
    # plus the state packs, pinned separately below.
    # + the Phase J JT3a TY2026 DRAFT packs (2026-09-27: f1040 and sched_1a, mapped
    # drafts-first from irs-dft and filled only in rehearsal mode) = 113, + JT3b's
    # sched_2, f8959 and f8889 drafts = 116, + JT3c's sched_1, sched_3 and f8606 = 119, + JT3d's
    # sched_b / sched_d / f8949 drafts and the two 2026 FINALS (f8833, the continuous Rev. 12-2022;
    # f1040es, on its own final revision) = 124, + JT5a's sched_se / f4868 / f8960 drafts and three more 2026
    # FINALS (f843, fw7 and f8316, byte-identical to their 2025 pins; FinCEN 114 ships as a 2026 handfill.yaml,
    # so it adds no pack.yaml) = 130, + JT5b's sched_8812 / f2555 / f8863 drafts = 133,
    # + JT5c's f1040nr / sched_a_nr / f8843 drafts = 136, + JT5d's sched_a / sched_c / sched_e drafts = 139,
    # + JT5e's f8962 / f2441 / f1116 / f8938 drafts = 143, + JT5f's f1040x (Rev. 12-2026) and the NEW
    # sched_3a drafts = 145, + JR4a's 2025 f5329 (a NEW form key) = 146, + JR4b's 2023 / 2024 ports and
    # the 2026 f5329 draft = 149, + JP5c's NEW f2210 (2025 final and the 2026 draft) = 151, + JW2d's NEW f8995
    # (2025), plus the 2026 OI, NEC and Form 8995 ports = 155.
    assert len([s for s in allf if s.jurisdiction == "federal"]) == 155
    ty2026 = {s.form_key: s for s in allf if s.tax_year == 2026 and s.jurisdiction == "federal"}
    drafts = {k for k, s in ty2026.items() if s.source_status == "draft"}
    finals = {k for k, s in ty2026.items() if s.source_status == "final"}
    # JT6: a draft moves to final only through a re-pin, and every re-pin is a ledger row. So the drafts are the
    # drafts-first roster less the ledger's packs, and the finals are the seven that never were drafts plus them
    # (2026-11-12: sched_c, sched_se, f2555, f8843, sched_8812 and f8606 are re-pinned).
    repinned = set(repinned_keys(2026))
    assert repinned <= AUTHORED_ON_DRAFTS_2026 and len(repinned) >= 6
    assert drafts == AUTHORED_ON_DRAFTS_2026 - repinned
    assert finals == NEVER_DRAFTS_2026 | repinned
    # The status agrees with the URL: a draft is the irs-dft early release, a re-pinned final the irs-prior revision.
    for key in drafts:
        assert "/pub/irs-dft/" in ty2026[key].source_url and ty2026[key].source_url.endswith("--dft.pdf"), key
    for key, stem in repinned_keys(2026).items():
        assert ty2026[key].source_url == f"https://www.irs.gov/pub/irs-prior/{stem}--2026.pdf", key
    assert not any("/pub/irs-dft/" in ty2026[key].source_url for key in finals)
    assert {s.source_status for s in allf if s.tax_year != 2026} == {"final"}

    # State packs. 42 for TY2023 (the C1 resident sweep: 38 states/DC with an
    # AcroForm pack — CA ships 4 — while HI/CT/NM/SC are hand-fill worksheets
    # and so carry no pack.yaml at all), + NY IT-201/IT-203 x 2024 and x 2025 and
    # PA-40 2024 (the 2026-08-10 port) = 47, + the 2026-08-21 ten-pack tranche
    # (AR1000F 2024 AND 2025, D-400 / NJ-1040 / IT 1040 / RI-1040 / TC-40 /
    # Form 760 x 2024, OR-40 and PA-40 x 2025) = 57, + the 2026-08-25 near-port
    # tranche (IL-1040 / ND-1 / OR-40 / MO-1040 x 2024) = 61, + UT TC-40 2025, AZ
    # Form 140 2024/2025, DC D-40 2024/2025, KY Form 740 2024/2025, LA IT-540 2024
    # and ID Form 40 2024 (Phase J JS3b, 2026-09-28) = 70, + GA Form 500 2025 (Phase J JS5, 2026-10-01) = 71, + MO-1040 2025 (Phase J JS5, 2026-10-01) = 72, + NC D-400 2025 (Phase J JS5, 2026-10-01) = 73, + MN M1 2025 (Phase J JS5, 2026-10-01) = 74, + OH IT 1040 2025 (Phase J JS5, 2026-10-01) = 75, + VA Form 760 2025 (Phase J JS5, 2026-10-01) = 76, + LA IT-540 2025 (Phase J JS5, 2026-10-01) = 77, + CA Form 540 2025 (Phase J JS5, 2026-10-01) = 78, + VT IN-111 2025 = 79, + CA Form 540NR 2025 = 80, + DE PIT-RES 2025 = 81, + MS Form 80-105 2025 = 82, + WI Form 1 2025 = 83, + ID Form 40 2025 = 84, + CA Schedule CA (540) 2025 = 85, + MS Form 80-105 2024 = 86, + IL-1040 2025 = 87, + NJ-1040 2025 = 88, + CA Schedule CA (540NR) 2025 = 89, + MD Form 502 2025 = 90, + ND-1 2025 = 91, + RI-1040 2025 = 92, + IA 1040 2025 = 93, + NE Form 1040N 2025 = 94, + MA Form 1 2023 (re-issue) = 94, + OK Form 511 2025 = 95, + ME Form 1040ME 2025 = 96, + IN Form IT-40 2025 = 97, + CO DR 0104PN 2023 = 98, + AL Form 40 2025 = 99, + MI-1040 2025 = 100, + KS K-40 2025 = 101, + MA Form 1 2025 = 102, + CO DR 0104 2025 = 103, + AR1000NR 2023 = 104, + MN Form M1 2024 = 105, + GA Form 500 2024 = 106, + Wisconsin Form 1 2024 = 107, + NE Form 1040N 2024 = 108, + DE PIT-RES 2024 = 109, + MD Form 502 2024 = 110, + OK Form 511 2024 = 111, + DE PIT-NON 2023 = 112, + MT Form 2 2025 = 113, + ME Form 1040ME 2024 = 114, + IA 1040 2024 = 115, + KS K-40 2024 = 116, + IN Form IT-40 2024 = 117, + AL Form 40 2024 = 118, + VT IN-111 2024 = 119, + MI-1040 2024 = 120, + CO DR 0104 2024 = 121, + CA Form 540 2024 = 122, + CA Form 540NR 2024 = 123, + CA Schedule CA (540) 2024 = 124, + CA Schedule CA (540NR) 2024 = 125, + AZ Form 140NR 2023 = 126, + AZ Form 140PY 2023 = 127, + MT Form 2 2024 = 128, + WV IT-140 2024 = 129, + AL Form 40NR 2023 = 130. So TY2023 48, TY2024 41,
    # TY2025 41 — state coverage is no longer TY2023-only, and any claim that it is
    # should be corrected wherever it survives.
    states = [s for s in allf if s.jurisdiction.startswith("states/")]
    # + AZ Form 140, NJ-1040 and VA Form 760 2026 (Phase K JS7a, 2026-12-22, the first TY2026 state packs) = 133.
    assert len(states) == 133
    assert len({s.tax_year for s in states}) == 4
    assert len([s for s in states if s.tax_year == 2023]) == 48
    assert len([s for s in states if s.tax_year == 2024]) == 41
    assert len([s for s in states if s.tax_year == 2025]) == 41
    assert {(s.jurisdiction, s.form_key) for s in states if s.tax_year == 2026} == {
        ("states/az", "az140"), ("states/nj", "nj1040"), ("states/va", "va760")}
    # Every discovered pack is one or the other, so the total is the sum. This
    # catches a pack landing under a third top-level jurisdiction unnoticed.
    assert len(allf) == 155 + 133 == 288


def test_list_filters_by_jurisdiction_and_year():
    fed_2023 = list_forms("federal", 2023)
    keys = {s.form_key for s in fed_2023}
    assert {"f1040", "f1040nr", "sched_c", "sched_oi"} <= keys
    assert all(s.tax_year == 2023 and s.jurisdiction == "federal" for s in fed_2023)
    # f8843 ships for six years; filtering by year narrows it.
    f8843_years = {s.tax_year for s in list_forms() if s.form_key == "f8843"}
    assert {2019, 2020, 2021, 2022, 2023, 2024} <= f8843_years


def test_get_form_map_returns_lines_relations_crossform():
    fm = get_form_map("f1040", 2023)
    assert isinstance(fm, FormMap)
    assert fm.form == "1040" and fm.form_key == "f1040"
    assert len(fm.lines) > 100
    assert "11 == 9 - 10" in fm.relations
    assert "8 == sched_1.10" in fm.cross_form
    assert fm.identity_fields == ["identifying_number"]
    # Each line maps a printed line id to an AcroForm field.
    by_line = {ln.line: ln for ln in fm.lines}
    assert "1z" in by_line and by_line["1z"].type == "money"


def test_get_form_map_unknown_lists_available_keys():
    with pytest.raises(FileNotFoundError) as exc:
        get_form_map("does_not_exist", 2023)
    msg = str(exc.value)
    assert "Available form keys" in msg and "f1040" in msg


def test_get_form_map_unknown_year():
    with pytest.raises(FileNotFoundError):
        get_form_map("f1040", 1999)



def test_jd2_list_forms_for_one_year_is_fast_once_warm():
    import time

    list_forms("federal", 2025)                         # the first call parses the 2025 packs once
    # The best of three warm calls: one call measured 0.34 s on a loaded CI runner (2026-11-11; 0.013 s on a
    # quiet machine), so a single wall-clock sample is noise, while a cache that stopped working would slow all three.
    timings = []
    for _ in range(3):
        started = time.perf_counter()
        forms = list_forms("federal", 2025)
        timings.append(time.perf_counter() - started)
    assert min(timings) < 0.3 and len(forms) >= 37


def test_get_form_map_lists_the_unfillable_lines():
    # P-036 (2026-11-05): Arizona's 2026-11-02 revision of the 2025 Form 140 binds four pairs of printed rows to one
    # field each; the map says so, so the agent can tell the user before filling. Every other pack lists none.
    az = get_form_map("az140", 2025, "states/az")
    assert set(az.unfillable_lines) == {"16", "27", "oa_A_married_separate", "os_A_married_separate",
                                        "oa_B_141az_k1", "os_B_141az_k1",
                                        "oa_M_disabilities_access", "os_N_americans_disabilities_access"}
    assert all(isinstance(why, str) and "hand-write" in why for why in az.unfillable_lines.values())   # line -> why
    assert not ({ln.line for ln in az.lines} & set(az.unfillable_lines))
    assert get_form_map("f1040", 2025).unfillable_lines == {}

