# Recording 10 — CCHI Claims Audit Training Session
## نص تدريب مراجعة مطالبات CCHI — الجلسة العاشرة

> **Note:** The original audio transcript (`Recording 10 transcript.txt`) contains significant
> ASR (speech recognition) noise due to overlapping Arabic/English speech, dialects, and
> background talking. This clean summary was compiled by aligning the **audio themes and keywords**
> with the actual implemented rules in the codebase. Use this as the authoritative reference.

---

## Topic 1: Accommodation Billing Rules (الإقامة والتنويم)

### 30-Day Maximum Rule
- Standard accommodation billing: **maximum 30 days** per single admission
- Days beyond 30 require a separate **extension approval** on the system
- Without extension approval: excess days are **rejected** (`RJ-EXT-01`)
- Exception: if patient has a documented continuous acute/sub-acute condition AND extension was approved prior to day 31, full days are billable

### Acute / ICU Day Classification (F.2 vs F.4)
- **F.2** classification: Patient on mechanical ventilation (ventilator), intubated
- **F.4** classification: Patient intubated + in intensive care unit
- Classification affects day billing rate and approval level required
- From day 31 onward for ICU patients: requires active insurance extension on system

### Services EXCLUDED from Daily Accommodation Rate
These are **always separately billed** — never bundled into the room rate:

| Service | Details |
|---------|---------|
| CT Scan | Full radiology billing |
| MRI | Full radiology billing |
| X-Ray | Including contrast (barium) X-ray |
| Laboratory tests | Blood work, cross-match pre-surgery |
| Specialist consultations | Any consulting physician |
| ER Room | Emergency room facility charge |
| Ambulance | Transport billing |
| Isolation room | Special room surcharge (see below) |
| High-cost medications | Any single dose > 350 SAR |
| ICU without approval | Requires explicit ICU authorization |

#### Isolation Room Note
- During COVID era and standard isolation: isolation room is **excluded from accommodation**
- Use ICU code **K1004** when isolation requires ICU-level care
- Standard isolation (e.g., infection control, non-ICU): document under isolation service code separately
- Billing: "isolated room fee" ≠ accommodation room rate

---

## Topic 2: Medication Exclusions (استثناءات الأدوية)

### > 350 SAR Rule (Three-Layer Application)
**Layer 1 — Per Single Dose/Ampoule/Vial:**
- If the unit price of a single ampoule/vial is **> 350 SAR** → automatically excluded from accommodation
- Billed separately as a pharmacy/medication line item

**Layer 2 — Accumulated Daily Dose:**
- If a patient receives multiple doses per day and combined > 350 SAR, some exceptions may apply
- Default: the per-unit rule (layer 1) takes priority

**Layer 3 — Special Exemption List:**
- Some medications are explicitly exempt from the 350 SAR rule (regulated list)
- These remain in accommodation even if > 350 SAR
- Auditor must check against the exemption drug list

> **Rule in code:** `MEDICATION_EXCLUSION_THRESHOLD = 350.0` in `auditor_agent.py`
> **Rejection Code:** `RJ-MED-01`

---

## Topic 3: Package vs Price List Logic (الباقة مقابل قائمة الأسعار)

### Search Order (MANDATORY)
1. **Search in Package first** (Package A, then Package B if applicable)
2. **If found in package** → use package pricing (100% paid)
3. **If NOT in package** → search Price List
4. **If found in Price List only** → hospital receives **80%** of price list value

```
For any service:
  IF service in Package:
      pay = package_price × 100%
  ELIF service in Price List:
      pay = price_list_price × 80%
  ELSE:
      reject (service not covered)
```

### Hospital Has Multiple Packages
- If hospital has Package A and Package B:
  - Search A first, then B
  - Whichever package it's found in — use that package's price

### When Service is in Both Package and Price List
- Package **always takes priority** — the price list is irrelevant if found in package

### OR Code and Operating Room
- OR code (operating room + anesthesia) is **always separate** from procedure code
- OR code billing is derived from the **price list value of the procedure**, not the package
- Even if procedure is in package: OR code = ~25% of price list procedure value

> **Rejection Code:** `RJ-PKG-01`

---

## Topic 4: OR Code Selection (كود غرفة العمليات)

### 4 Standard OR Codes

| Code | Type | Procedure Cost Range |
|------|------|---------------------|
| **OR 1001** | Minor procedure | 0 – 1,000 SAR |
| **OR 1002** | Small surgery | 1,000 – 3,000 SAR |
| **OR 1003** | Medium surgery | 3,000 – 7,000 SAR |
| **OR 1004** | Major surgery | > 7,000 SAR |

### Selection Rule
- OR code should be **approximately 25%** of the procedure cost in the price list
- Example: If appendectomy costs 7,000 SAR in price list → OR code should be ~25% = 1,750 SAR → select OR 1003
- Hospital submits OR code — auditor validates the selected code is appropriate for the billed procedure cost

### OR Code includes:
- Operating room rental
- Anesthesia
- Nursing in OR
- Does NOT include: surgeon fee, procedure fee, medications

> **Rejection Code:** `RJ-OR-01`

---

## Topic 5: Multiple Procedures in Same Session (تعدد العمليات)

### Discount Schedule

| Procedure # | Hospital Receives | Discount Applied |
|-------------|-----------------|-----------------|
| 1st (highest cost) | **100%** | None |
| 2nd | **50%** | 50% discount |
| 3rd, 4th, 5th... | **25%** | 75% discount |

### OR Code for Multiple Procedures
- **One OR code only** per operating room session
- OR code is charged for the **most expensive procedure only**
- Example: 3 procedures → 1 OR code (for procedure #1)

### Pricing Logic for Multiple Procedures
**Scenario A: All in Package**
- Apply discount schedule above to package prices

**Scenario B: All in Price List**
- Apply 80% price list rule first, then discount schedule on top

**Scenario C: Mixed (some package, some price list)**
- Procedure 1 (most expensive, in package): 100% of package price
- Procedure 2 (in price list): 80% of price list × 50% discount
- Procedure 3 (in price list): 80% of price list × 25% discount

### Days in Package — Important
- If surgery was performed and patient stayed 2 days (included in package):
  - Those 2 days are already included in the package price
  - Do NOT bill accommodation separately for those days
  - Remaining days beyond package: bill at normal accommodation rate

> **Rejection Code:** `RJ-MP-01`

---

## Topic 6: ICU / ER Approval Validation

### ICU Services
- ICU services require **explicit ICU approval** on the NPHIES/insurance system
- If patient is in ICU but only accommodation was approved:
  - Reject all ICU-specific charges (`RJ-ICU-01`)
  - Approve accommodation charges only

### ER to Admission Transfer
**Case 1 — Approved for Admission:**
- Patient comes to ER → system shows admission (inpatient) approval
- Approve: both ER services AND inpatient accommodation from transfer date

**Case 2 — Approved for ER Only:**
- Patient comes to ER → system shows only ER approval
- Hospital bills inpatient accommodation → **Reject** accommodation (`RJ-ICU-02`)
- Approve: ER services only

**Case 3 — No Admission but Hospital Billed Inpatient:**
- Patient came to ER and went home
- Hospital claims full inpatient admission
- Check: First prior authorization issued to this patient at this facility in this period
- Check: Medical record documents discharge after ER
- Reject inpatient charges, approve ER only

### High-Break / Pre-existing Episodes
- Check system for earliest approval date for this visit
- Verify medical record shows continuity (not two separate episodes claimed as one)

> **Rejection Codes:** `RJ-ICU-01`, `RJ-ICU-02`

---

## Topic 7: CT/MRI Within ER Visit

### Rule
When CT/MRI is performed within an ER visit:
- **Approve:** CT/MRI imaging services
- **Reject:** ER consultation fees, ER injections, ER room charge (`RJ-ER-01`)

### Rationale
- If patient went to ER only for imaging → the claim is fundamentally a radiology claim
- The ER consultation is not medically necessary if CT/MRI resolves the case
- Labs and blood tests within ER: generally covered (not excluded like consultation)

> **Rejection Code:** `RJ-ER-01`

---

## Topic 8: NPHIES Excel Data Preparation (تحضير بيانات الأكسل)

### Excel Structure from NPHIES
First 5 digits of Organization Number: starts with `11500` (example)

**Key columns in NPHIES extract (Arabic/English bilingual):**

| Column | Arabic |
|--------|--------|
| Procedure Number | رقم الإجراء |
| Provider Name | اسم مقدم الخدمة |
| Organization Number | رقم المنشأة |
| Encounter Period Start | فترة اللقاء من |
| Encounter Period End | فترة اللقاء إلى |
| Item Type | نوع البند |
| Item Code | كود البند |
| Item Description | وصف البند |
| Quantity | الكمية |
| Unit Price | سعر الوحدة |
| Total Amount | المبلغ الإجمالي |
| Provider Item Code | كود البند لمقدم الخدمة |
| Diagnosis Code | كود التشخيص |
| Service Category | فئة الخدمة |

### Data Formatting Rules (Recording 10)

**Date Format:**
- Always use **slash format**: `DD/MM/YYYY`
- NOT dash format: `DD-MM-YYYY`
- Excel: Use "Text to Columns" → Fixed Width → extract date and time separately

**Text Columns (Leading Zeros):**
- Procedure Number, Item Code, Organization Number must be formatted as **TEXT**
- Use **Paste Special → Values** only when copying — never paste-with-format
- Leading zeros (`0001234`) are preserved only when column is Text type

**Numeric Columns:**
- Unit Price, Total Amount: numeric, no text in these cells
- Remove commas, currency symbols before importing

**Provider Item Code vs Item Code:**
- Provider code (hospital's internal code) must NOT be placed in the Item Code column
- Item Code = standardized NPHIES/CCHI code
- Provider Item Code = separate column for hospital's own reference

### Encounter Period — Time Extraction
- NPHIES data includes both date AND time in the encounter field
- Use Excel: Data → Text to Columns to separate date from time
- Date column: format as text, use fixed width
- Auditors need only the date — separate the time and place in a helper column

### Claim ID / Procedure Number
- Use Excel Claim ID (first digits match NPHIES system)
- Provider's internal claim number is in a separate column
- Do NOT confuse the two — use NPHIES claim ID for cross-matching

### Outpatient Service Categories
- Ambulatory (Outpatient) / Inpatient / ER / Pharmacy
- Each service has a category: `IP`, `OP`, `ER`, `Pharmacy`, `Lab`, `Radiology`
- Service Category determines which pricing rules apply

---

## Topic 9: Pre-Authorization & Medical Necessity

### Pre-Auth Requirement
- Specific high-value CPT codes require prior authorization:
  - Knee/Hip replacement (27447, 27130)
  - Endoscopy (43239, 43235)
  - MRI Brain (70553)
  - Echo (93306)
  - Spine surgery (63047)
- No PA number found → reject (`MISSING_PRE_AUTH`)

### Medical Necessity Documentation
- Medical record must document **clinical deterioration** for ICU admission
- Physician must document why patient needs inpatient (not outpatient) level
- Medical reports (lab results, radiology reports) must be **attached to claim**
- Auditor checks: Is the diagnosis documented in the medical record? Does it clinically support the billed services?

### Discharge Planning
- If medical record does not have a discharge plan → flag
- "High Break Show" (هاي بريك سو): early discharge without proper documentation
- System check: when was the original admission approval issued vs. when patient was actually discharged

---

## Key Formulas / Calculations (Manual Examples)

### OR Code selection example:
```
Procedure: Appendectomy
Price List value: 3,500 SAR
OR Code = ~25% of 3,500 = 875 SAR
→ Select OR 1002 (1,000–3,000 range covers anesthesia cost)
```

### Multiple procedure discount example:
```
Patient: 3 procedures in same OR session
Procedure 1: 7,500 SAR (price list) → Hospital gets 80% × 100% = 6,000 SAR
Procedure 2: 5,000 SAR (price list) → Hospital gets 80% × 50% = 2,000 SAR
Procedure 3: 3,000 SAR (price list) → Hospital gets 80% × 25% = 600 SAR
OR Code: 1 code for Procedure 1 only (~25% of 7,500 = ~1,875 SAR → OR 1004)
```

### Accommodation day example:
```
Patient admitted Day 1 (Jan 15) → Discharged Day 16 (Jan 30)
LOS = 16 days
Is 16 > 30? No → No flag
Hospital billed: 16 days accommodation → Approved (if no ICU/exclusion issues)
```

---

## Summary of Rejection Code Applications

| Scenario | Code |
|----------|------|
| CT/MRI in ER with consultation billed | `RJ-ER-01` |
| ICU charged with no ICU approval | `RJ-ICU-01` |
| Inpatient billed when only ER approved | `RJ-ICU-02` |
| Medication > 350 SAR in accommodation | `RJ-MED-01` |
| Service billed as package but not in package | `RJ-PKG-01` |
| Wrong OR code for procedure cost | `RJ-OR-01` |
| Multiple procedure discount missing | `RJ-MP-01` |
| > 30 days accommodation, no extension | `RJ-EXT-01` |
| Diagnosis doesn't support admission level | `RJ-MN-02` |
| Cosmetic / non-covered service | `RJ-MN-03` |
| ICU without clinical deterioration documented | `RJ-MN-04` |
| High-value claim needing secondary review | `RJ-MN-05` |
