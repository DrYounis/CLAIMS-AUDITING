import ExcelJS from "exceljs";
import path from "path";
import { consoleLogger } from "../logger";

export interface AuditCellUpdate {
  /** Excel row number (1-based, header=1, data starts at 2) */
  excelRow: number;
  /** Column letter or 1-based index */
  column: string | number;
  /** Value to write */
  value: string | number | null;
}

export interface OutputWriterOptions {
  sourcePath: string;
  outputDir: string;
  /** New column to insert (e.g. "Visa Creation") — inserted after the specified column */
  insertColumn?: { afterColumn: number; header: string };
}

/**
 * Writes audit results back to an Excel file, preserving the original workbook.
 */
export async function writeAuditedExcel(
  updates: AuditCellUpdate[],
  options: OutputWriterOptions,
): Promise<string> {
  const wb = new ExcelJS.Workbook();
  await wb.xlsx.readFile(options.sourcePath);
  const ws = wb.worksheets[0];

  // Handle column insertion for visa
  let columnShift = 0;
  if (options.insertColumn) {
    const afterIdx = options.insertColumn.afterColumn;
    const newColIdx = afterIdx + 1;

    // Insert a new column by shifting all columns >= newColIdx to the right
    // ExcelJS doesn't have native insert column, so we shift cell values manually
    for (let r = 1; r <= ws.rowCount; r++) {
      const row = ws.getRow(r);
      // Work backwards to avoid overwriting
      for (let c = ws.columnCount; c >= newColIdx; c--) {
        const srcCell = row.getCell(c);
        const dstCell = row.getCell(c + 1);
        dstCell.value = srcCell.value;
        // Copy style
        dstCell.style = { ...srcCell.style };
        dstCell.font = { ...srcCell.font };
        dstCell.alignment = { ...srcCell.alignment };
        dstCell.fill = { ...srcCell.fill } as any;
        dstCell.border = { ...srcCell.border } as any;
        dstCell.numFmt = srcCell.numFmt;
      }
      // Clear the new column's default cell
      const newCell = row.getCell(newColIdx);
      newCell.value = null;
    }

    // Set header for new column
    const headerCell = ws.getRow(1).getCell(newColIdx);
    headerCell.value = options.insertColumn.header;
    headerCell.font = { bold: true };
    headerCell.fill = {
      type: "pattern",
      pattern: "solid",
      fgColor: { argb: "FFFFFF00" },
    } as any;
    columnShift = 1;
  }

  // Apply audit updates
  for (const update of updates) {
    const row = ws.getRow(update.excelRow);
    let colIdx: number;

    if (typeof update.column === "number") {
      colIdx = update.column;
    } else {
      colIdx = colLetterToIndex(update.column);
    }

    // If we inserted a column, shift columns >= insert point
    if (columnShift > 0 && colIdx >= options.insertColumn!.afterColumn + 1) {
      colIdx += 1;
    }

    const cell = row.getCell(colIdx);
    cell.value = update.value;
  }

  // Save
  const baseName = path.basename(options.sourcePath, path.extname(options.sourcePath));
  const timestamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const outPath = path.join(options.outputDir, `AUDITED_${baseName}_${timestamp}.xlsx`);
  await wb.xlsx.writeFile(outPath);
  consoleLogger.info(`Audited Excel saved: ${outPath}`);

  return outPath;
}

function colLetterToIndex(letter: string): number {
  let col = 0;
  for (let i = 0; i < letter.length; i++) {
    col = col * 26 + (letter.toUpperCase().charCodeAt(i) - 64);
  }
  return col;
}
