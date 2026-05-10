import ExcelJS from "exceljs";
import { ColumnMapper } from "./column-map";
import { ClaimRow, ParsedExcel } from "../types";

function fmtDate(v: unknown): string {
  if (v === null || v === undefined) return "";
  if (v instanceof Date) {
    const d = v.getDate().toString().padStart(2, "0");
    const m = (v.getMonth() + 1).toString().padStart(2, "0");
    const y = v.getFullYear();
    return `${d}/${m}/${y}`;
  }
  const s = String(v).trim();
  const parsed = new Date(s);
  if (!isNaN(parsed.getTime())) {
    const d = parsed.getDate().toString().padStart(2, "0");
    const m = (parsed.getMonth() + 1).toString().padStart(2, "0");
    const y = parsed.getFullYear();
    return `${d}/${m}/${y}`;
  }
  return s;
}

export async function parseExcel(filePath: string): Promise<ParsedExcel> {
  const workbook = new ExcelJS.Workbook();
  await workbook.xlsx.readFile(filePath);

  const worksheet = workbook.worksheets[0];
  if (!worksheet) throw new Error("No worksheet found in Excel file");

  const mapper = new ColumnMapper();

  const headerRow: (string | null)[] = [];
  worksheet.getRow(1).eachCell((cell, colNumber) => {
    while (headerRow.length < colNumber) headerRow.push(null);
    headerRow[colNumber - 1] = String(cell.value ?? "");
  });

  const columns = mapper.detect(headerRow);
  // Column mapper returns 0-indexed positions; ExcelJS uses 1-indexed
  const col = (name: string): number | undefined => {
    const idx = mapper.get(name);
    return idx !== undefined ? idx + 1 : undefined;
  };

function extractCellValue(v: unknown): string {
  if (v === null || v === undefined) return "";

  // RichText object (ExcelJS)
  if (typeof v === "object" && "richText" in (v as any)) {
    return (v as any).richText.map((r: any) => r.text || "").join("").trim();
  }

  // Formula result
  if (typeof v === "object" && "result" in (v as any)) {
    return extractCellValue((v as any).result);
  }

  // Hyperlink
  if (typeof v === "object" && "text" in (v as any)) {
    return String((v as any).text || "").trim();
  }

  // Date object
  if (v instanceof Date) return fmtDate(v);

  // Plain value
  return String(v).trim();
}

function getValue(
  values: Record<number, unknown>,
  c: number | undefined,
): string {
  if (c === undefined) return "";
  return extractCellValue(values[c]);
}

  const rows: ClaimRow[] = [];
  const uniqueBundles = new Map<string, ClaimRow[]>();
  const uniqueIqamas = new Map<string, ClaimRow[]>();

  let rowCount = 0;
  worksheet.eachRow({ includeEmpty: false }, (row, rowNumber) => {
    if (rowNumber === 1) return;
    rowCount++;

    const values = row.values as Record<number, unknown>;

    const natId = getValue(values, col("NATIONALITY_ID"));
    if (!natId) return;

    const guid = getValue(values, col("GUID"));
    const claimRow: ClaimRow = {
      rowNumber,
      bundleId: getValue(values, col("BUNDLE_ID")),
      nationalId: natId,
      provider: getValue(values, col("PROVIDER")),
      serviceCategory: getValue(values, col("SERVICE_CATEGORY")),
      itemCode: getValue(values, col("ITEM_CODE")),
      itemDescription: getValue(values, col("ITEM_DESC")),
      qtyClaimed: getValue(values, col("QTY_CLAIMED")),
      qtyApproved: getValue(values, col("QTY_APPROVED")),
      netApproved: getValue(values, col("NET_APPROVED")),
      icd10Code: getValue(values, col("ICD10")),
      admissionDate: getValue(values, col("ADM_DATE")),
      actualAdmDate: getValue(values, col("ACTUAL_ADM_DATE")),
      dischargeDate: getValue(values, col("DISCH_DATE")),
      reasonCode: getValue(values, col("REASON_CODE")),
      reasonDesc: getValue(values, col("REASON_DESC")),
      doctorRemark: getValue(values, col("DOCTOR_REMARK")),
      guid,
    };

    rows.push(claimRow);

    const bundleKey = guid || claimRow.bundleId || `nat:${claimRow.nationalId}`;
    if (!uniqueBundles.has(bundleKey)) uniqueBundles.set(bundleKey, []);
    uniqueBundles.get(bundleKey)!.push(claimRow);

    if (!uniqueIqamas.has(natId)) uniqueIqamas.set(natId, []);
    uniqueIqamas.get(natId)!.push(claimRow);
  });

  if (rows.length === 0) throw new Error("No claim rows found in Excel file");

  return {
    rows,
    uniqueBundles,
    uniqueIqamas,
    totalRows: rowCount,
    columnNames: columns,
  };
}
