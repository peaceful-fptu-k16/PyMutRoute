# PyMutRoute Conference Submission Packages (`paper/submissions/`)

> **⚠️ NO SIMULTANEOUS SUBMISSION POLICY (ACADEMIC ETHICS):**  
> **NEVER** submit the main empirical research paper concurrently to multiple peer-reviewed venues (**ISSTA 2027**, **EASE 2027**, **ASE 2027**, and **QRS 2027**). Under ACM and IEEE policies, dual/simultaneous submission of the same core research manuscript results in desk rejection and potential sanctions. Submit **sequentially** (wait for an official decision before submitting a revised version to the next venue).  
> **FSE 2027 — Tool Demonstrations (`fse2027_tool/`)** is a distinct artifact/tooling demonstration paper showcasing `pymutroute v0.1.0` interfaces and walkthrough; ensure the companion research paper status is transparently disclosed in the footnote/cover note per FSE CFP rules.

---

## 1. Venue Matrix (Chronological Deadlines as of 2026-12-09)

| Venue | Track / Rank | Portal | Deadlines (Verify CFP) | Template | Blindness | Strict Page Limit | Package Path |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **ISSTA 2027** | Research (`CORE A`) | **HotCRP** | Abstract: **2027-01-08**<br>Full: **2027-01-12** | ACM `acmsmall` (`PACMSE`) | **Double-Blind** (`anonymous`) | **≤ 18 pp** body (excl. Data Avail. + unlimited Refs) | [`issta2027/main.tex`](./issta2027/main.tex) · [`PyMutRoute_ISSTA2027.pdf`](./issta2027/PyMutRoute_ISSTA2027.pdf) |
| **EASE 2027** | Research (`CORE A`) | **EasyChair** | Abstract: **2027-01-15**<br>Full: **2027-01-22** | ACM `sigconf` | **Double-Blind** (`anonymous`) | **≤ 10 pp** body (incl. Data Avail.) + **≤ 2 pp** Refs only | [`ease2027/main.tex`](./ease2027/main.tex) · [`PyMutRoute_EASE2027.pdf`](./ease2027/PyMutRoute_EASE2027.pdf) |
| **FSE 2027** | Tool Demo (`CORE A*`) | **HotCRP** | Full: **2027-01-26** | ACM `sigconf` | **Single-Blind** (authors shown) | **≤ 4 pp** body + **≤ 1 pp** Refs + Appendix walkthrough | [`fse2027_tool/main.tex`](./fse2027_tool/main.tex) · [`PyMutRoute_FSE2027_Tool.pdf`](./fse2027_tool/PyMutRoute_FSE2027_Tool.pdf) |
| **ASE 2027** | Research (`CORE A*`) | **HotCRP** | ~**2027-03** (est.) | IEEE `10pt,conference` | **Double-Blind** | **≤ 10 pp** body + **≤ 2 pp** (Data Avail. + Refs) | [`ase2027/main.tex`](./ase2027/main.tex) · [`PyMutRoute_ASE2027.pdf`](./ase2027/PyMutRoute_ASE2027.pdf) |
| **QRS 2027** | Regular (`IEEE`) | **START (Softconf)** | Full: **2027-04-06** | IEEE `conference` | **Single-Blind** (authors shown) | **≤ 12 pp total** (incl. Refs & Ack) | [`qrs2027/main.tex`](./qrs2027/main.tex) · [`PyMutRoute_QRS2027.pdf`](./qrs2027/PyMutRoute_QRS2027.pdf) |

> **Lưu ý cổng nộp:** Cả 5 hội nghị trên **không dùng EDAS** — ISSTA / FSE / ASE dùng **HotCRP**, EASE dùng **EasyChair**, và QRS dùng **START (Softconf)**.

*Shared compact sections used by `issta2027`, `ease2027`, `ase2027`, `qrs2027`: [`compact_sections/`](./compact_sections/) (canonical [`../main.tex`](../main.tex) and [`../sections/`](../sections/) remain untouched).*

---

## 2. Recommended Sequential Submission Roadmap

1. **First Choice (Research Paper):** Submit to **ISSTA 2027** (`2027-01-08` abstract / `2027-01-12` full) OR **EASE 2027** (`2027-01-15` abstract / `2027-01-22` full).
2. **Independent Parallel Tool Track:** Submit the standalone demo paper (`fse2027_tool/`) to **FSE 2027 — Tool Demonstrations** (`2027-01-26`) after recording the ~4.5-min screencast and publishing the GitHub repo.
3. **Fallback / Next Cycle Research Targets:** If rejected from Round 1, address reviewer feedback and submit to **ASE 2027** (~`2027-03`) and/or **QRS 2027** (`2027-04-06`).

---

## 3. Pre-Submission Checklist

- **Double-Blind Packages (`issta2027`, `ease2027`, `ase2027`):**
  - Replace `[ANONYMOUS_ARTIFACT_URL]` with an anonymized repository link (e.g., Anonymous GitHub or Figshare/Zenodo blind link) containing `REPRODUCE.md` and `results/MANIFEST.sha256` with author metadata stripped.
  - Verify zero mentions of author name, email (`binh25ms13259@fsb.edu.vn`), FPT University, or acknowledgment in PDF text and PDF metadata.
  - For **`issta2027`**, uncomment `\acmJournal{PACMSE}` in [`issta2027/main.tex`](./issta2027/main.tex) when compiling on Overleaf / TeX Live 2024+ (commented locally for Tectonic compatibility).
- **Single-Blind Packages (`fse2027_tool`, `qrs2027`):**
  - Replace `[REPO_URL_PLACEHOLDER]` and `[REPO_OWNER]` with the public GitHub repository URL.
  - For **`fse2027_tool`**, record the demo screencast (~4.5 min matching Appendix A.3) and replace `[VIDEO_URL_PLACEHOLDER]`.
- **Official CFP Recheck:** Confirm exact page limits, abstract registration timestamps (AoE), and ACM/IEEE template versions on each conference's live CFP page prior to submission.
- **Verified Compiled Builds (`2026-12-09`):** [`PyMutRoute_ISSTA2027.pdf`](./issta2027/PyMutRoute_ISSTA2027.pdf) (14 pp total; ~11.8 pp body ≤ 18), [`PyMutRoute_FSE2027_Tool.pdf`](./fse2027_tool/PyMutRoute_FSE2027_Tool.pdf) (3 pp total: ~1.65 pp body ≤ 4, ~0.35 pp Refs ≤ 1, 1 p Appendix), [`PyMutRoute_EASE2027.pdf`](./ease2027/PyMutRoute_EASE2027.pdf) (9 pp total: ~7.9 pp body+Data Avail ≤ 10, ~1.5 pp Refs ≤ 2), [`PyMutRoute_ASE2027.pdf`](./ase2027/PyMutRoute_ASE2027.pdf) (9 pp total: ~7.6 pp body ≤ 10, ~1.4 pp Data Avail+Refs ≤ 2), [`PyMutRoute_QRS2027.pdf`](./qrs2027/PyMutRoute_QRS2027.pdf) (9 pp total ≤ 12).

---

## 4. Recompiling Locally via Tectonic Docker

From repository root (`$(pwd)` on Linux/macOS, `${PWD}` on PowerShell):

```bash
for v in issta2027 fse2027_tool ease2027 ase2027 qrs2027; do
  docker run --rm -v "$(pwd):/work" -w "/work/paper/submissions/$v" dxjoke/tectonic-docker tectonic -X compile main.tex
done
```

```powershell
foreach ($v in @("issta2027","fse2027_tool","ease2027","ase2027","qrs2027")) {
  docker run --rm -v "${PWD}:/work" -w "/work/paper/submissions/$v" dxjoke/tectonic-docker tectonic -X compile main.tex
}
```
